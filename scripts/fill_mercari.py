#!/usr/bin/env python3
"""メルカリ出品画面への自動入力スクリプト（下書き保存まで）.

Usage:
    python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.md"
    python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.md" --dry-run
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from common import (
    Listing,
    abort,
    ensure_session_dir,
    has_valid_session,
    is_dangerous_button,
    parse_listing_md,
    print_listing_summary,
    save_listing_json,
    session_path,
)

SITE = "mercari"
BASE_URL = "https://jp.mercari.com/sell/create"

# 都道府県 → select value マッピング（番号順）
PREF_VALUES = {
    "北海道": "1", "青森県": "2", "岩手県": "3", "宮城県": "4",
    "秋田県": "5", "山形県": "6", "福島県": "7", "茨城県": "8",
    "栃木県": "9", "群馬県": "10", "埼玉県": "11", "千葉県": "12",
    "東京都": "13", "神奈川県": "14", "新潟県": "15", "富山県": "16",
    "石川県": "17", "福井県": "18", "山梨県": "19", "長野県": "20",
    "岐阜県": "21", "静岡県": "22", "愛知県": "23", "三重県": "24",
    "滋賀県": "25", "京都府": "26", "大阪府": "27", "兵庫県": "28",
    "奈良県": "29", "和歌山県": "30", "鳥取県": "31", "島根県": "32",
    "岡山県": "33", "広島県": "34", "山口県": "35", "徳島県": "36",
    "香川県": "37", "愛媛県": "38", "高知県": "39", "福岡県": "40",
    "佐賀県": "41", "長崎県": "42", "熊本県": "43", "大分県": "44",
    "宮崎県": "45", "鹿児島県": "46", "沖縄県": "47",
}

# 発送日数 → select value
DURATION_VALUES = {
    "1〜2日で発送": "1",
    "1~2日で発送": "1",
    "2〜3日で発送": "2",
    "2~3日で発送": "2",
    "4〜7日で発送": "3",
    "4~7日で発送": "3",
}

# 商品の状態 → 選択用テキスト
CONDITION_LABELS = {
    "新品、未使用": "新品、未使用",
    "未使用に近い": "未使用に近い",
    "目立った傷や汚れなし": "目立った傷や汚れなし",
    "やや傷や汚れあり": "やや傷や汚れあり",
    "傷や汚れあり": "傷や汚れあり",
    "全体的に状態が悪い": "全体的に状態が悪い",
}


def _navigate_and_select(page: Page, link_href: str, label: str, text: str) -> bool:
    """リンク遷移型の選択UIを操作。選択後に /sell/create に戻るのを待つ."""
    try:
        link = page.locator(f'a[href="{link_href}"]')
        if link.count() == 0:
            print(f"  ⚠️  {label}: リンクが見つかりません")
            return False
        link.first.click()
        page.wait_for_url(f"**{link_href}**", timeout=5000)
        page.wait_for_timeout(1000)
        option = page.get_by_text(text, exact=False)
        if option.count() > 0:
            option.first.click()
            # 選択後に create ページに戻るのを待つ
            page.wait_for_url("**/sell/create**", timeout=10000)
            page.wait_for_timeout(1000)
            return True
        print(f"  ⚠️  {label}: '{text}' が見つかりません")
        page.go_back()
        page.wait_for_timeout(1000)
        return False
    except PlaywrightError as e:
        print(f"  ⚠️  {label}: エラー（手動設定してください）: {e}")
        # create ページにいなければ戻る
        if "/sell/create" not in page.url:
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_timeout(2000)
        return False


def upload_images(page: Page, product_dir: Path) -> None:
    """商品フォルダから画像を取得してアップロードする（最大10枚）."""
    images = sorted(product_dir.glob("*.JPG")) + sorted(product_dir.glob("*.jpg"))
    images += sorted(product_dir.glob("*.jpeg")) + sorted(product_dir.glob("*.png"))

    # 末尾スペースのフォルダも探す
    if not images:
        alt_dir = Path(str(product_dir) + " ")
        if alt_dir.exists():
            images = sorted(alt_dir.glob("*.JPG")) + sorted(alt_dir.glob("*.jpg"))
            images += sorted(alt_dir.glob("*.jpeg")) + sorted(alt_dir.glob("*.png"))

    image_paths = [str(img.resolve()) for img in images[:10]]

    if not image_paths:
        print("  ⚠️  画像ファイルが見つかりません")
        return

    print(f"  📸 画像を{len(image_paths)}枚アップロード中...")
    try:
        page.wait_for_selector('input[type="file"]', state="attached", timeout=5000)
    except Exception:
        print("  ⚠️  ファイル入力要素が見つかりません")
        return

    file_input = page.locator('input[type="file"]').first
    file_input.set_input_files(image_paths)
    wait_ms = max(10000, len(image_paths) * 2000)
    page.wait_for_timeout(wait_ms)

    # 「出品画像」ダイアログを × ボタンで閉じる
    # ※「次へ」を押すとAI出品サポートが起動して画像がクリアされるので押さない
    close_btn = page.locator('button[aria-label="close"]')
    if close_btn.count() > 0 and close_btn.first.is_visible():
        close_btn.first.click(force=True)
        page.wait_for_timeout(1500)

    print(f"  ✅ 画像{len(image_paths)}枚アップロード完了")


def fill_form(page: Page, listing: Listing, product_dir: Path | None = None) -> None:
    """メルカリ出品フォームの全フィールドを入力する.

    メルカリはカテゴリ・状態・配送方法がページ遷移型のため、
    先にナビゲーション系 → 次にテキスト/select系の順で入力する。
    """
    # === Phase A: ナビゲーション系（ページ遷移＆復帰） ===

    # --- A1. カテゴリー ---
    print("  📁 カテゴリーを選択...")
    category_parts = [c.strip() for c in listing.category.split(">")]
    try:
        cat_link = page.locator('a[href="/sell/categories"]')
        if cat_link.count() > 0:
            cat_link.first.click()
            page.wait_for_url("**/sell/categories**", timeout=5000)
            page.wait_for_timeout(1000)
            for part in category_parts:
                option = page.get_by_text(part, exact=False)
                if option.count() > 0:
                    option.first.click()
                    page.wait_for_timeout(1000)
            # 最下層を選択したら自動で /sell/create に戻るのを待つ
            page.wait_for_url("**/sell/create**", timeout=10000)
            page.wait_for_timeout(1500)
    except PlaywrightError as e:
        print(f"  ⚠️  カテゴリ選択でエラー（手動設定してください）: {e}")
        if "/sell/create" not in page.url:
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_timeout(2000)

    # --- A2. 商品の状態 ---
    print("  📋 商品の状態を選択...")
    cond_text = CONDITION_LABELS.get(listing.condition, listing.condition)
    _navigate_and_select(page, "/sell/conditions", "商品の状態", cond_text)

    # --- A3. 配送の方法 ---
    print("  🚚 配送の方法を選択...")
    _navigate_and_select(page, "/sell/shipping_methods", "配送の方法", listing.shipping_method)

    # === Phase B: テキスト入力・select（ページ遷移なし） ===

    # --- B1. 商品名（40文字制限） ---
    print("  📝 商品名を入力...")
    name_input = page.locator('input[name="name"]')
    name_input.fill(listing.title[:40])
    page.wait_for_timeout(500)

    # --- B1.5. ブランド（検索型、該当なしは空欄OK） ---
    print("  🏷️  ブランドを入力...")
    brand_input = page.locator(
        'input[placeholder*="ブランド"], input[name*="brand"]'
    )
    if brand_input.count() > 0 and listing.brand:
        try:
            brand_input.first.fill(listing.brand)
            page.wait_for_timeout(500)
            # サジェストが出たらクリック
            suggestion = page.get_by_text(listing.brand, exact=False)
            if suggestion.count() > 0:
                suggestion.first.click()
                page.wait_for_timeout(300)
        except PlaywrightError:
            # ブランド入力に失敗しても続行（該当なしの場合）
            pass
    page.wait_for_timeout(500)

    # --- B2. 商品の説明 ---
    print("  📝 商品説明を入力...")
    desc_input = page.locator('textarea[name="description"]')
    desc_input.fill(listing.description)
    page.wait_for_timeout(500)

    # --- B3. 配送料の負担（select） ---
    print("  📦 配送料の負担を設定...")
    page.select_option('select[name="shippingPayer"]', value="2")  # 送料込み
    page.wait_for_timeout(500)

    # --- B4. 発送元の地域（select） ---
    print("  📍 発送元の地域を設定...")
    pref_val = PREF_VALUES.get(listing.shipping_region, "")
    if pref_val:
        page.select_option('select[name="shippingFromArea"]', value=pref_val)
    page.wait_for_timeout(500)

    # --- B5. 発送までの日数（select） ---
    print("  ⏰ 発送までの日数を設定...")
    dur_val = DURATION_VALUES.get(listing.shipping_days, "1")
    page.select_option('select[name="shippingDuration"]', value=dur_val)
    page.wait_for_timeout(500)

    # --- B6. 販売価格 ---
    print("  💰 販売価格を入力...")
    price_input = page.locator('input[name="price"]')
    price_input.fill(str(listing.price))
    page.wait_for_timeout(500)

    # --- 画像アップロード（最後に実行。AI出品サポートの起動を避けるため） ---
    if product_dir:
        upload_images(page, product_dir)

    print("  ✅ 全フィールド入力完了")


def click_draft_save(page: Page) -> None:
    """下書き保存ボタンをクリック。出品ボタンは絶対に押さない."""
    # まず残っているダイアログを全て閉じる
    for _ in range(3):
        close_btn = page.locator('button[aria-label="close"]')
        if close_btn.count() > 0 and close_btn.first.is_visible():
            close_btn.first.click(force=True)
            page.wait_for_timeout(500)
            continue
        break

    # メルカリは「下書きに保存する」ボタンが明確に存在
    draft_btn = page.locator('button[data-testid="save-draft"]')
    if draft_btn.count() > 0:
        draft_btn.first.scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        try:
            draft_btn.first.click(timeout=5000)
        except Exception:
            # フォールバック: JSでクリック
            draft_btn.first.dispatch_event("click")
        return

    # フォールバック: 全ボタンを走査
    buttons = page.locator("button, input[type='submit']")
    for i in range(buttons.count()):
        btn = buttons.nth(i)
        try:
            text = btn.inner_text()
        except PlaywrightError:
            continue
        if is_dangerous_button(text):
            continue
        if "下書き" in text:
            btn.click()
            return

    print("⚠️  下書き保存ボタンが見つかりませんでした。手動で保存してください。")


def run(listing: Listing, *, dry_run: bool = False, product_dir: Path | None = None, headless: bool = False) -> None:
    """メインの実行フロー."""
    print_listing_summary(listing)

    if dry_run:
        print("\n🔍 dry-run モード: ブラウザ操作は行いません。")
        return

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)

        ensure_session_dir()
        ctx_opts: dict[str, str] = {}
        sp = session_path(SITE)
        if has_valid_session(SITE):
            ctx_opts["storage_state"] = str(sp)
            print("✅ 保存済みセッションを読み込みました。")

        context = browser.new_context(
            viewport={"width": 1280, "height": 2400},
            **ctx_opts,
        )
        page = context.new_page()

        page.goto(BASE_URL, wait_until="networkidle")
        page.wait_for_timeout(3000)

        # ログインチェック
        if "login" in page.url.lower() or "signin" in page.url.lower():
            abort("ログインが必要です。先に login.py を実行してください。")

        print("\n📝 フォーム入力を開始します...")
        fill_form(page, listing, product_dir=product_dir)

        click_draft_save(page)
        page.wait_for_timeout(3000)
        print("\n✅ 下書き保存が完了しました。")
        print("⚠️  公開はユーザー自身で実施してください。")

        context.storage_state(path=str(sp))
        print(f"💾 セッションを保存しました: {sp}")

        context.close()
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="メルカリ出品自動入力")
    parser.add_argument("--input", required=True, help="listings/mercari.md のパス")
    parser.add_argument("--dry-run", action="store_true", help="入力内容の確認のみ")
    parser.add_argument("--headless", action="store_true", help="ヘッドレスモードで実行")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        abort(f"ファイルが見つかりません: {input_path}")

    listing = parse_listing_md(input_path)

    json_path = input_path.with_suffix(".json")
    save_listing_json(listing, json_path)
    print(f"📄 JSON保存: {json_path}")

    # 商品フォルダ = listings/ の親フォルダ
    product_dir = input_path.parent.parent
    run(listing, dry_run=args.dry_run, product_dir=product_dir,
        headless=args.headless)


if __name__ == "__main__":
    main()
