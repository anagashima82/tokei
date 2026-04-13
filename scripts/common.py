"""共通ユーティリティ: listing解析・セッション管理・安全チェック."""

from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

import yaml


# ---------------------------------------------------------------------------
# Listing データ構造
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Listing:
    """1サイト分の出品データ."""

    site: str
    title: str
    price: int
    category: str
    condition: str
    brand: str
    shipping_method: str
    shipping_fee: str
    shipping_region: str
    shipping_days: str
    description: str
    hashtags: tuple[str, ...] = field(default_factory=tuple)

    def to_json(self) -> dict[str, Any]:
        """JSON互換dictに変換."""
        return {
            "site": self.site,
            "title": self.title,
            "price": self.price,
            "category": self.category,
            "category_path": [c.strip() for c in self.category.split(">")],
            "condition": self.condition,
            "brand": self.brand,
            "shipping_method": self.shipping_method,
            "shipping_fee": self.shipping_fee,
            "shipping_region": self.shipping_region,
            "shipping_days": self.shipping_days,
            "description": self.description,
            "hashtags": self.hashtags,
        }


# ---------------------------------------------------------------------------
# Listing MD パーサー
# ---------------------------------------------------------------------------
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_HASHTAG_RE = re.compile(r"#\S+")


def parse_listing_md(path: Path) -> Listing:
    """listings/*.md を読み込み Listing に変換する."""
    text = path.read_text(encoding="utf-8")
    m = _FRONTMATTER_RE.match(text)
    if not m:
        raise ValueError(f"YAML frontmatter が見つかりません: {path}")

    meta = yaml.safe_load(m.group(1))
    body = text[m.end():].strip()
    hashtags = tuple(_HASHTAG_RE.findall(body))

    # 必須フィールドのバリデーション
    required = ("site", "title", "price", "category", "condition")
    for key in required:
        if not meta.get(key):
            raise ValueError(f"必須フィールドが空です: {key} in {path}")

    return Listing(
        site=meta.get("site", ""),
        title=meta.get("title", ""),
        price=int(meta.get("price", 0)),
        category=meta.get("category", ""),
        condition=meta.get("condition", ""),
        brand=meta.get("brand", ""),
        shipping_method=meta.get("shipping_method", ""),
        shipping_fee=meta.get("shipping_fee", ""),
        shipping_region=meta.get("shipping_region", ""),
        shipping_days=meta.get("shipping_days", ""),
        description=body,
        hashtags=hashtags,
    )


def save_listing_json(listing: Listing, output_path: Path) -> Path:
    """Listing を JSON ファイルとして保存する."""
    output_path.write_text(
        json.dumps(listing.to_json(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path


# ---------------------------------------------------------------------------
# セッション管理
# ---------------------------------------------------------------------------
SESSION_DIR = Path.home() / ".flea-market-sessions"
_VALID_SITES = frozenset({"rakuma", "mercari", "yahoo-fleamarket"})
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7  # 7日


def session_path(site: str) -> Path:
    """サイト別のセッションファイルパスを返す."""
    if site not in _VALID_SITES:
        raise ValueError(f"不明なサイト: {site!r}")
    return SESSION_DIR / f"{site}_state.json"


def ensure_session_dir() -> None:
    """セッションディレクトリを作成する."""
    SESSION_DIR.mkdir(parents=True, exist_ok=True)


def has_valid_session(site: str) -> bool:
    """保存済みセッションが存在し、有効期限内かチェック."""
    p = session_path(site)
    if not p.exists() or p.stat().st_size == 0:
        return False
    age = time.time() - p.stat().st_mtime
    return age < SESSION_MAX_AGE_SECONDS


# ---------------------------------------------------------------------------
# 安全チェック
# ---------------------------------------------------------------------------
DANGEROUS_BUTTONS = frozenset({
    "出品する",
    "確定する",
    "公開する",
    "出品を確定",
    "出品を公開",
})


def is_dangerous_button(text: str) -> bool:
    """クリック禁止ボタンかどうか判定."""
    return any(d in text for d in DANGEROUS_BUTTONS)


# ---------------------------------------------------------------------------
# ユーザー確認プロンプト
# ---------------------------------------------------------------------------
def confirm_with_user(message: str) -> bool:
    """ターミナルでユーザー確認を取る. dry-run時は常にFalse."""
    print(f"\n⚠️  {message}")
    print("続けますか？ (y/n): ", end="", flush=True)
    try:
        answer = input().strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes", "はい")


def print_listing_summary(listing: Listing) -> None:
    """出品データのサマリーをターミナルに表示."""
    print(f"\n{'='*60}")
    print(f"  サイト:     {listing.site}")
    print(f"  タイトル:   {listing.title}")
    print(f"  価格:       {listing.price:,}円")
    print(f"  カテゴリ:   {listing.category}")
    print(f"  商品状態:   {listing.condition}")
    print(f"  ブランド:   {listing.brand}")
    print(f"  配送方法:   {listing.shipping_method}")
    print(f"  発送元:     {listing.shipping_region}")
    print(f"  発送日数:   {listing.shipping_days}")
    print(f"  ハッシュタグ: {len(listing.hashtags)}個")
    print(f"{'='*60}")


def abort(message: str) -> NoReturn:
    """エラーメッセージを表示して終了."""
    print(f"\n❌ {message}", file=sys.stderr)
    sys.exit(1)
