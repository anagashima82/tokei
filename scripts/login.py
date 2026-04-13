#!/usr/bin/env python3
"""フリマサイトへのログイン＆セッション保存スクリプト.

ブラウザを開き、ユーザーが手動でログインするのを自動検知してセッション（Cookie）を保存する。
対話入力不要 — ログイン完了を URL 変化で検知し、自動的に次のサイトへ進む。

Usage:
    python3 scripts/login.py
    python3 scripts/login.py --sites mercari
    python3 scripts/login.py --sites rakuma,yahoo-fleamarket
"""

from __future__ import annotations

import argparse
import re

from playwright.sync_api import TimeoutError as PwTimeout
from playwright.sync_api import sync_playwright

from common import (
    _VALID_SITES,
    ensure_session_dir,
    has_valid_session,
    session_path,
)

# サイト定義: URL, ラベル, ログインページの URL パターン, ログイン後に表示される URL パターン
SITES = {
    "mercari": {
        "label": "メルカリ",
        "url": "https://jp.mercari.com/mypage",
        "login_pattern": re.compile(r"(login|signin|accounts\.mercari)", re.I),
        "home_pattern": re.compile(r"mypage|sell", re.I),
    },
    "rakuma": {
        "label": "ラクマ",
        "url": "https://fril.jp/mypage",
        "login_pattern": re.compile(r"(login|sign_in|accounts)", re.I),
        "home_pattern": re.compile(r"(mypage|fril\.jp/$)", re.I),
    },
    "yahoo-fleamarket": {
        "label": "Yahoo!フリマ",
        "url": "https://paypayfleamarket.yahoo.co.jp/user/jp",
        "login_pattern": re.compile(r"(login|auth)", re.I),
        "home_pattern": re.compile(r"(user|paypayfleamarket)", re.I),
    },
}

LOGIN_TIMEOUT_MS = 180_000  # 3分待機


def login_site(site: str) -> bool:
    """1サイトのログインを実行。成功したら True."""
    info = SITES[site]
    label = info["label"]
    sp = session_path(site)

    print(f"\n{'─'*50}")
    print(f"  🌐 {label} にログインします")
    print(f"{'─'*50}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        page.goto(info["url"], wait_until="networkidle")
        page.wait_for_timeout(2000)

        current_url = page.url

        # すでにログイン済みかチェック
        if not info["login_pattern"].search(current_url):
            print(f"  ✅ {label}: すでにログイン済みです")
            ensure_session_dir()
            context.storage_state(path=str(sp))
            print(f"  💾 セッション保存: {sp}")
            context.close()
            browser.close()
            return True

        # ログイン待機: URL がログインページから離れるのを検知
        print(f"  👆 ブラウザで {label} にログインしてください（3分以内）")
        print(f"     ログイン完了を自動検知します...")

        try:
            page.wait_for_url(
                lambda url: not info["login_pattern"].search(url),
                timeout=LOGIN_TIMEOUT_MS,
            )
            page.wait_for_timeout(2000)  # Cookie 確定を待つ
        except PwTimeout:
            print(f"  ⚠️  {label}: タイムアウト（3分経過）。スキップします。")
            context.close()
            browser.close()
            return False

        # セッション保存
        ensure_session_dir()
        context.storage_state(path=str(sp))
        print(f"  💾 セッション保存: {sp}")
        print(f"  ✅ {label} ログイン完了")

        context.close()
        browser.close()

    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="フリマサイトへのログイン＆セッション保存")
    parser.add_argument(
        "--sites",
        default=",".join(sorted(_VALID_SITES)),
        help="対象サイト（カンマ区切り）。デフォルト: 全サイト",
    )
    args = parser.parse_args()

    sites = [s.strip() for s in args.sites.split(",")]
    valid_sites = [s for s in sites if s in _VALID_SITES]

    print(f"\n🔑 フリマサイトログイン（{len(valid_sites)}サイト）")
    print(f"   セッション保存先: ~/.flea-market-sessions/\n")

    for site in valid_sites:
        label = SITES[site]["label"]
        status = "ログイン済み" if has_valid_session(site) else "未ログイン"
        mark = "✅" if has_valid_session(site) else "❌"
        print(f"  {mark} {label}: {status}")
    print()

    results: dict[str, bool] = {}
    for site in valid_sites:
        if has_valid_session(site):
            label = SITES[site]["label"]
            print(f"  ⏭️  {label}: 有効なセッションあり。スキップ。")
            results[site] = True
            continue
        results[site] = login_site(site)

    # 最終状態
    print(f"\n{'='*50}")
    print("  セッション状態")
    print(f"{'='*50}")
    for site in valid_sites:
        label = SITES[site]["label"]
        mark = "✅" if results.get(site) else "❌"
        print(f"  {mark} {label}")
    print()


if __name__ == "__main__":
    main()
