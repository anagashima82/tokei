#!/usr/bin/env python3
"""Yahoo!フリマ出品画面への自動入力スクリプト（下書き保存まで）.

Usage:
    python3 scripts/fill_yahoo.py --input "<商品フォルダ>/listings/yahoo.md"
    python3 scripts/fill_yahoo.py --input "<商品フォルダ>/listings/yahoo.md" --dry-run
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from common import (
    Listing,
    abort,
    confirm_with_user,
    ensure_session_dir,
    has_valid_session,
    is_dangerous_button,
    parse_listing_md,
    print_listing_summary,
    save_listing_json,
    session_path,
)

SITE = "yahoo-fleamarket"
# 出品フォームへの直接URL
BASE_URL = "https://paypayfleamarket-sec.yahoo.co.jp/item/add?from=sellTop"

# 都道府県 → select value マッピング
YAHOO_PREF_VALUES: dict[str, str] = {
    "北海道": "HOKKAIDO", "青森県": "AOMORI", "岩手県": "IWATE",
    "宮城県": "MIYAGI", "秋田県": "AKITA", "山形県": "YAMAGATA",
    "福島県": "FUKUSHIMA", "茨城県": "IBARAKI", "栃木県": "TOCHIGI",
    "群馬県": "GUNMA", "埼玉県": "SAITAMA", "千葉県": "CHIBA",
    "東京都": "TOKYO", "神奈川県": "KANAGAWA", "新潟県": "NIIGATA",
    "富山県": "TOYAMA", "石川県": "ISHIKAWA", "福井県": "FUKUI",
    "山梨県": "YAMANASHI", "長野県": "NAGANO", "岐阜県": "GIFU",
    "静岡県": "SHIZUOKA", "愛知県": "AICHI", "三重県": "MIE",
    "滋賀県": "SHIGA", "京都府": "KYOTO", "大阪府": "OSAKA",
    "兵庫県": "HYOGO", "奈良県": "NARA", "和歌山県": "WAKAYAMA",
    "鳥取県": "TOTTORI", "島根県": "SHIMANE", "岡山県": "OKAYAMA",
    "広島県": "HIROSHIMA", "山口県": "YAMAGUCHI", "徳島県": "TOKUSHIMA",
    "香川県": "KAGAWA", "愛媛県": "EHIME", "高知県": "KOCHI",
    "福岡県": "FUKUOKA", "佐賀県": "SAGA", "長崎県": "NAGASAKI",
    "熊本県": "KUMAMOTO", "大分県": "OITA", "宮崎県": "MIYAZAKI",
    "鹿児島県": "KAGOSHIMA", "沖縄県": "OKINAWA",
}


def upload_images(page: Page, product_dir: Path) -> None:
    """商品フォルダから画像を取得してアップロードする."""
    images = sorted(product_dir.glob("*.JPG")) + sorted(product_dir.glob("*.jpg"))
    images += sorted(product_dir.glob("*.jpeg")) + sorted(product_dir.glob("*.png"))

    # 画像が見つからない場合、末尾スペースのフォルダも探す
    if not images:
        alt_dir = Path(str(product_dir) + " ")
        if alt_dir.exists():
            images = sorted(alt_dir.glob("*.JPG")) + sorted(alt_dir.glob("*.jpg"))
            images += sorted(alt_dir.glob("*.jpeg")) + sorted(alt_dir.glob("*.png"))

    image_paths = [str(img.resolve()) for img in images[:20]]

    if not image_paths:
        print("  ⚠️  画像ファイルが見つかりません")
        return

    print(f"  📸 画像を{len(image_paths)}枚アップロード中...")
    add_img_btn = page.locator('button:has-text("画像を追加する")')
    if add_img_btn.count() == 0:
        print("  ⚠️  「画像を追加する」ボタンが見つかりません")
        return

    add_img_btn.click()
    page.wait_for_timeout(2000)

    file_input = page.locator('input[type="file"][accept="image/*"]').first
    if file_input.count() == 0:
        print("  ⚠️  ファイル入力要素が見つかりません")
        return

    file_input.set_input_files(image_paths)
    # アップロード完了を待つ（画像数に応じて調整）
    wait_ms = max(10000, len(image_paths) * 2000)
    page.wait_for_timeout(wait_ms)

    # 閉じるボタンがあれば閉じる
    close_btn = page.get_by_text("閉じる", exact=True)
    if close_btn.count() > 0 and close_btn.first.is_visible():
        close_btn.first.click()
        page.wait_for_timeout(1000)

    print(f"  ✅ 画像{len(image_paths)}枚アップロード完了")


def fill_form(page: Page, listing: Listing, product_dir: Path | None = None) -> None:
    """Yahoo!フリマ出品フォームの全フィールドを入力する."""
    # --- Y0. 画像アップロード（最初に実行） ---
    if product_dir:
        upload_images(page, product_dir)

    # --- Y2. カテゴリ（商品名入力前に選択。入力後だとAI推薦ダイアログが出る） ---
    print("  📁 カテゴリーを選択...")
    try:
        # カテゴリ選択: 「カテゴリ」ラベルの下にある選択行全体をクリック
        # div全体をクリックしないとReactイベントが発火しない
        cat_row = page.locator('div:has(> p:has-text("選択してください（必須）"))').first
        if cat_row.is_visible():
            cat_row.click(timeout=5000)
            page.wait_for_timeout(2000)
        else:
            # フォールバック: p要素の親divをマウスクリック
            cat_p = page.locator('p:has-text("選択してください（必須）")').first
            if cat_p.is_visible():
                box = cat_p.bounding_box()
                if box:
                    page.mouse.click(
                        box["x"] + box["width"] + 50,
                        box["y"] + box["height"] / 2,
                    )
                    page.wait_for_timeout(2000)

        # Yahoo!フリマはAI推薦ダイアログ「カテゴリはこちらですか」を表示する
        # → 「他のカテゴリから選ぶ」をクリックしてカテゴリ一覧を開く
        other_cat = page.get_by_text("他のカテゴリから選ぶ", exact=False)
        if other_cat.count() > 0 and other_cat.first.is_visible():
            other_cat.first.click()
            page.wait_for_timeout(2000)
        category_parts = [c.strip() for c in listing.category.split(">")]
        for part in category_parts:
            # サブカテゴリのDOM出現を待つ（最大5秒）
            try:
                page.wait_for_selector(
                    f'li:has-text("{part}")', state="visible", timeout=5000
                )
            except Exception:
                pass
            options = page.locator(f'li:has-text("{part}")')
            count = options.count()
            clicked = False
            for j in range(count):
                opt = options.nth(j)
                if opt.is_visible():
                    txt = opt.inner_text().strip()
                    if txt == part:
                        # Reactイベントを発火させるため通常clickを使用
                        # オーバーレイが被っている場合のみforceを使う
                        try:
                            opt.click(timeout=3000)
                        except Exception:
                            opt.click(force=True, timeout=3000)
                        page.wait_for_timeout(1500)
                        clicked = True
                        break
            if not clicked:
                print(f"  ⚠️  カテゴリ「{part}」が見つかりません (候補{count}個)")
    except Exception as e:
        print(f"  ⚠️  カテゴリ選択でエラー: {e}")
        print("  → カテゴリは手動で選択してください")

    # --- Y1. 商品名（カテゴリ選択後に入力） ---
    print("  📝 商品名を入力...")
    title_input = page.locator('input[placeholder*="商品名を入力"]')
    title_input.fill(listing.title[:65])
    page.wait_for_timeout(300)

    # --- Y3. 商品の状態（カスタムドロップダウン） ---
    print("  📋 商品の状態を選択...")
    try:
        # 「商品の状態」ラベルの隣にある選択トリガーをクリック
        cond_trigger = page.locator(
            'p:has-text("選択してください")'
        )
        # カテゴリ選択後に残っている「選択してください」をクリック
        for i in range(cond_trigger.count()):
            t = cond_trigger.nth(i)
            if t.is_visible():
                t.click(force=True, timeout=5000)
                page.wait_for_timeout(1500)
                # 状態選択肢をli要素から選ぶ
                cond_option = page.locator(
                    f'li:has-text("{listing.condition}") >> visible=true'
                )
                if cond_option.count() > 0:
                    cond_option.first.click(force=True)
                    page.wait_for_timeout(500)
                else:
                    # フォールバック: exact textマッチ
                    cond_text = page.get_by_text(listing.condition, exact=True)
                    for j in range(cond_text.count()):
                        if cond_text.nth(j).is_visible():
                            cond_text.nth(j).click(force=True)
                            break
                break
    except Exception as e:
        print(f"  ⚠️  商品の状態選択でエラー: {e}")
        print("  → 商品の状態は手動で選択してください")

    # --- Y4. 商品説明 ---
    print("  📝 商品説明を入力...")
    desc_input = page.locator('textarea')
    if desc_input.count() > 0:
        desc_input.first.fill(listing.description)

    # --- Y5. 配送方法（ラジオボタン、不可視inputはforce click） ---
    print("  🚚 配送方法を選択...")
    try:
        if "日本郵便" in (listing.shipping_method or ""):
            jp_radio = page.locator('input[name="JAPAN_POST"]')
            if jp_radio.count() > 0 and jp_radio.is_checked():
                print("  ✅ おてがる配送（日本郵便）は既に選択済み")
            else:
                jp_radio.click(force=True, timeout=5000)
                page.wait_for_timeout(500)
        else:
            yamato_radio = page.locator('input[name="YAMATO"]')
            if yamato_radio.count() > 0 and yamato_radio.is_checked():
                print("  ✅ おてがる配送（ヤマト運輸）は既に選択済み")
            else:
                yamato_radio.click(force=True, timeout=5000)
                page.wait_for_timeout(500)
    except Exception as e:
        print(f"  ⚠️  配送方法選択でエラー: {e}")
        print("  → 配送方法は手動で選択してください")

    # --- Y6. 発送までの日数（select） ---
    print("  ⏰ 発送までの日数を設定...")
    days_select = page.locator('select[name="timeToShip"]')
    if days_select.count() > 0:
        if "1" in (listing.shipping_days or "") and "2" in (listing.shipping_days or ""):
            days_select.select_option(value="ONE_TO_TWO_DAYS")
        elif "2" in (listing.shipping_days or "") and "3" in (listing.shipping_days or ""):
            days_select.select_option(value="TWO_TO_THREE_DAYS")
        else:
            days_select.select_option(value="THREE_TO_SEVEN_DAYS")

    # --- Y7. 発送元の地域（select） ---
    print("  📍 発送元の地域を設定...")
    pref_select = page.locator('select[name="prefectures"]')
    if pref_select.count() > 0:
        pref_val = YAHOO_PREF_VALUES.get(listing.shipping_region, "")
        if pref_val:
            pref_select.select_option(value=pref_val)

    # --- Y8. 販売価格 ---
    print("  💰 販売価格を入力...")
    price_input = page.locator('input[type="tel"][placeholder="0"]')
    if price_input.count() > 0:
        price_input.fill(str(listing.price))


def click_draft_save(page: Page) -> None:
    """下書き保存ボタンをクリック。出品ボタンは絶対に押さない."""
    # カテゴリダイアログが開いていたら閉じる
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)

    draft_btn = page.locator('button:has-text("下書きに保存する")')
    if draft_btn.count() > 0:
        text = draft_btn.first.inner_text()
        if is_dangerous_button(text):
            print("  ⚠️  危険ボタンのためスキップします。手動で保存してください。")
            return
        draft_btn.first.scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        # React合成イベントで発火（通常clickでは反応しないため）
        page.evaluate("""(el) => {
            el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true}));
            el.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, cancelable: true}));
            el.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
        }""", draft_btn.first.element_handle())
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

        context = browser.new_context(**ctx_opts)
        page = context.new_page()

        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)

        # ログインチェック
        if "login" in page.url.lower() or "signin" in page.url.lower():
            abort("ログインが必要です。先に login.py を実行してください。")

        print("\n📝 フォーム入力を開始します...")
        fill_form(page, listing, product_dir=product_dir)

        # 下書き保存
        print("\n  💾 下書き保存中...")
        click_draft_save(page)
        page.wait_for_timeout(5000)

        # 保存成功の確認（URLが変わるか、成功メッセージが出るか）
        saved = page.url != BASE_URL
        if not saved:
            # 成功トーストやメッセージを探す
            success = page.locator('text=/保存しました|下書き/')
            saved = success.count() > 0

        if saved:
            print("  ✅ 下書き保存が完了しました。")
        else:
            print("  ⚠️  下書き保存を確認してください（ブラウザで「下書きに保存する」をクリック）")

        context.storage_state(path=str(sp))
        print(f"💾 セッションを保存しました: {sp}")

        context.close()
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Yahoo!フリマ出品自動入力")
    parser.add_argument("--input", required=True, help="listings/yahoo.md のパス")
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
