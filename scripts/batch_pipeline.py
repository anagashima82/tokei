#!/usr/bin/env python3
"""複数商品の一括出品パイプライン.

商品フォルダ群を受け取り、出品情報生成（Claude Code並列Agent）→
Playwright自動入力（サイト単位で直列）を一括実行する。

Usage:
    # 出品情報の生成のみ（ブラウザ操作なし）
    python3 scripts/batch_pipeline.py --generate-only <フォルダ1> <フォルダ2> ...

    # 生成済みlistingsのブラウザ入力（dry-run）
    python3 scripts/batch_pipeline.py --fill-only --dry-run <フォルダ1> <フォルダ2> ...

    # 生成済みlistingsのブラウザ入力（実行）
    python3 scripts/batch_pipeline.py --fill-only <フォルダ1> <フォルダ2> ...

    # プロジェクト内の全商品フォルダを自動検出
    python3 scripts/batch_pipeline.py --auto-detect --generate-only

    # サイト指定（特定サイトのみ）
    python3 scripts/batch_pipeline.py --fill-only --sites mercari,rakuma <フォルダ1>
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from common import (
    Listing,
    abort,
    confirm_with_user,
    parse_listing_md,
    print_listing_summary,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent

SITE_SCRIPTS = {
    "rakuma": SCRIPTS_DIR / "fill_rakuma.py",
    "mercari": SCRIPTS_DIR / "fill_mercari.py",
    "yahoo": SCRIPTS_DIR / "fill_yahoo.py",
}

SITE_FILES = {
    "rakuma": "rakuma.md",
    "mercari": "mercari.md",
    "yahoo": "yahoo.md",
}

# 商品フォルダとして無視するディレクトリ名
IGNORE_DIRS = frozenset({
    ".claude",
    ".git",
    "scripts",
    "skills",
    "config",
    "templates",
    "node_modules",
    "__pycache__",
})

IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MEMO_EXTS = frozenset({".txt", ".md"})
LISTINGS_SUBDIR = "listings"


@dataclass(frozen=True)
class ProductFolder:
    """商品フォルダの情報."""

    path: Path
    name: str
    has_memo: bool
    has_images: bool
    has_listings: bool
    listing_sites: tuple[str, ...]


def detect_product_folders(root: Path) -> list[ProductFolder]:
    """プロジェクトルート直下の商品フォルダを自動検出."""
    folders = []
    for item in sorted(root.iterdir()):
        if not item.is_dir():
            continue
        if item.name.startswith(".") or item.name in IGNORE_DIRS:
            continue

        # 画像の有無チェック（大文字小文字問わず）
        images = [p for p in item.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
        has_images = len(images) > 0

        # メモの有無チェック（listings/ 内のmdは除外）
        memos = [
            p for p in item.iterdir()
            if p.is_file() and p.suffix.lower() in MEMO_EXTS and p.parent.name != LISTINGS_SUBDIR
        ]
        has_memo = len(memos) > 0

        # listings/ の有無チェック
        listings_dir = item / LISTINGS_SUBDIR
        listing_sites = []
        if listings_dir.exists():
            for site_key, filename in SITE_FILES.items():
                if (listings_dir / filename).exists():
                    listing_sites.append(site_key)

        if has_images or has_memo:
            folders.append(ProductFolder(
                path=item,
                name=item.name,
                has_memo=has_memo,
                has_images=has_images,
                has_listings=len(listing_sites) > 0,
                listing_sites=tuple(listing_sites),
            ))

    return folders


def print_product_table(folders: list[ProductFolder]) -> None:
    """商品フォルダ一覧をテーブル表示."""
    print(f"\n{'='*80}")
    print(f"  検出された商品フォルダ: {len(folders)}件")
    print(f"{'='*80}")
    for i, f in enumerate(folders, 1):
        status = "✅ listings済" if f.has_listings else "📝 未生成"
        sites = ", ".join(f.listing_sites) if f.listing_sites else "-"
        print(f"  {i}. {status}  {f.name[:50]}")
        print(f"     メモ: {'あり' if f.has_memo else 'なし'}  "
              f"画像: {'あり' if f.has_images else 'なし'}  "
              f"生成済みサイト: {sites}")
    print()


def fill_site(
    site: str,
    listing_path: Path,
    *,
    dry_run: bool = False,
) -> bool:
    """1サイト分のPlaywrightスクリプトを実行."""
    script = SITE_SCRIPTS.get(site)
    if script is None:
        print(f"⚠️  未対応サイト: {site}")
        return False

    if not listing_path.exists():
        print(f"⚠️  ファイルが見つかりません: {listing_path}")
        return False

    cmd = [sys.executable, str(script), "--input", str(listing_path)]
    if dry_run:
        cmd.append("--dry-run")

    print(f"\n{'─'*40}")
    print(f"▶ {site} 実行中: {listing_path.name}")
    print(f"{'─'*40}")

    result = subprocess.run(cmd, cwd=str(SCRIPTS_DIR))
    return result.returncode == 0


def run_fill_pipeline(
    folders: list[ProductFolder],
    sites: list[str],
    *,
    dry_run: bool = False,
) -> None:
    """ブラウザ入力パイプライン.

    サイト単位で直列実行（同一ブラウザコンテキスト内でセッション再利用）。
    商品間はサイトごとに処理。
    """
    total = len(folders) * len(sites)
    done = 0
    failed: list[str] = []

    for site in sites:
        print(f"\n{'='*60}")
        print(f"  サイト: {site}  ({len(folders)}商品)")
        print(f"{'='*60}")

        for folder in folders:
            listing_path = folder.path / LISTINGS_SUBDIR / SITE_FILES[site]
            if not listing_path.exists():
                print(f"⚠️  スキップ（listings未生成）: {folder.name} / {site}")
                failed.append(f"{folder.name}/{site}")
                done += 1
                continue

            # dry-runでなければサマリー表示
            if not dry_run:
                try:
                    listing = parse_listing_md(listing_path)
                    print_listing_summary(listing)
                except ValueError as e:
                    print(f"⚠️  パースエラー: {e}")
                    failed.append(f"{folder.name}/{site}")
                    done += 1
                    continue

            success = fill_site(site, listing_path, dry_run=dry_run)
            done += 1

            if not success:
                failed.append(f"{folder.name}/{site}")

            print(f"\n📊 進捗: {done}/{total}")

    # 結果サマリー
    print(f"\n{'='*60}")
    print(f"  一括処理完了")
    print(f"  成功: {total - len(failed)}/{total}")
    if failed:
        print(f"  失敗: {len(failed)}件")
        for f in failed:
            print(f"    ❌ {f}")
    print(f"{'='*60}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="複数商品の一括出品パイプライン",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "folders",
        nargs="*",
        help="商品フォルダのパス（複数指定可）",
    )
    parser.add_argument(
        "--auto-detect",
        action="store_true",
        help="プロジェクトルート直下の商品フォルダを自動検出",
    )
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="出品情報の生成のみ（ブラウザ操作なし）。Claude Codeのスキルで実行",
    )
    parser.add_argument(
        "--fill-only",
        action="store_true",
        help="生成済みlistingsのブラウザ入力のみ",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="入力内容の確認のみ（ブラウザ操作なし）",
    )
    parser.add_argument(
        "--sites",
        default="rakuma,mercari,yahoo",
        help="対象サイト（カンマ区切り）。デフォルト: rakuma,mercari,yahoo",
    )
    args = parser.parse_args()

    sites = [s.strip() for s in args.sites.split(",")]

    # フォルダ解決
    if args.auto_detect:
        folders = detect_product_folders(PROJECT_ROOT)
        if not folders:
            abort("商品フォルダが見つかりませんでした。")
        print_product_table(folders)
    elif args.folders:
        folders = []
        for f in args.folders:
            p = Path(f).resolve()
            if not p.exists():
                print(f"⚠️  フォルダが見つかりません: {f}")
                continue
            pf = ProductFolder(
                path=p,
                name=p.name,
                has_memo=True,
                has_images=True,
                has_listings=(p / LISTINGS_SUBDIR).exists(),
                listing_sites=tuple(
                    s for s in SITE_FILES
                    if (p / LISTINGS_SUBDIR / SITE_FILES[s]).exists()
                ),
            )
            folders.append(pf)
        if not folders:
            abort("有効な商品フォルダがありません。")
    else:
        parser.print_help()
        sys.exit(1)

    # generate-only モード
    if args.generate_only:
        print("\n📝 出品情報の生成はClaude Codeのスキルで実行してください:")
        print("   「以下のフォルダの出品情報を作って」と指示し、フォルダパスを渡します。\n")
        for f in folders:
            marker = "✅" if f.has_listings else "📝"
            print(f"   {marker} {f.path}")
        print(f"\n   Claude Codeが並列Agentで3サイト分を同時生成します。")
        return

    # fill-only モード
    if args.fill_only:
        # listings が無いフォルダを警告
        no_listings = [f for f in folders if not f.has_listings]
        if no_listings:
            print(f"\n⚠️  以下の{len(no_listings)}フォルダはlistingsが未生成です:")
            for f in no_listings:
                print(f"    {f.name}")
            print("   先に出品情報を生成してください。\n")

        ready = [f for f in folders if f.has_listings]
        if not ready:
            abort("ブラウザ入力可能な商品がありません。先に出品情報を生成してください。")

        print(f"\n📋 ブラウザ入力対象: {len(ready)}商品 × {len(sites)}サイト")
        run_fill_pipeline(ready, sites, dry_run=args.dry_run)
        return

    # デフォルト: 情報表示のみ
    print_product_table(folders)
    print("使い方:")
    print("  --generate-only  出品情報を生成（Claude Code経由）")
    print("  --fill-only      生成済み情報でブラウザ入力")
    print("  --dry-run        ブラウザ操作なしで確認のみ")


if __name__ == "__main__":
    main()
