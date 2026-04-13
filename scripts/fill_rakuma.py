#!/usr/bin/env python3
"""ラクマ出品画面への自動入力スクリプト（下書き保存まで）.

Usage:
    python3 scripts/fill_rakuma.py --input "<商品フォルダ>/listings/rakuma.md"
    python3 scripts/fill_rakuma.py --input "<商品フォルダ>/listings/rakuma.md" --dry-run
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

SITE = "rakuma"
BASE_URL = "https://fril.jp/item/new"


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
    file_input = page.locator('input[type="file"]').first
    if file_input.count() == 0:
        print("  ⚠️  ファイル入力要素が見つかりません")
        return

    file_input.set_input_files(image_paths)
    wait_ms = max(10000, len(image_paths) * 2000)
    page.wait_for_timeout(wait_ms)
    print(f"  ✅ 画像{len(image_paths)}枚アップロード完了")


def fill_form(page: Page, listing: Listing, product_dir: Path | None = None) -> None:
    """ラクマ出品フォームの全フィールドを入力する."""
    # --- B0. 画像アップロード ---
    if product_dir:
        upload_images(page, product_dir)

    # --- B1. タイトル ---
    print("  📝 商品名を入力...")
    title_input = page.locator('input[name="itemName"]')
    title_input.fill(listing.title[:40])
    page.wait_for_timeout(300)

    # --- B2. カテゴリ選択（ボタン型ダイアログ） ---
    print("  📁 カテゴリーを選択...")
    cat_label = page.locator('label:has-text("カテゴリ")')
    cat_button = cat_label.locator("..").locator("button")
    if cat_button.count() > 0:
        cat_button.first.click()
        page.wait_for_timeout(1000)
        category_parts = [c.strip() for c in listing.category.split(">")]
        for part in category_parts:
            option = page.get_by_text(part, exact=False)
            if option.count() > 0:
                option.first.click()
                page.wait_for_timeout(500)

    # --- B3. ブランド（ボタン型ダイアログ） ---
    if listing.brand:
        print("  🏷️  ブランドを入力...")
        brand_label = page.locator('label:has-text("ブランド")')
        brand_button = brand_label.locator("..").locator("button")
        if brand_button.count() > 0:
            brand_button.first.click()
            page.wait_for_timeout(1000)
            # ブランド検索用の入力欄を探す
            brand_search = page.locator(
                'input[placeholder*="ブランド"], input[placeholder*="検索"]'
            )
            if brand_search.count() > 0:
                brand_search.first.fill(listing.brand)
                page.wait_for_timeout(1000)
                suggestion = page.get_by_text(listing.brand, exact=False)
                if suggestion.count() > 0:
                    suggestion.first.click()
                    page.wait_for_timeout(500)

    # --- B4. 商品の状態（select） ---
    print("  📋 商品の状態を選択...")
    status_select = page.locator('select[name="status"]')
    if status_select.count() > 0:
        status_select.select_option(label=listing.condition)

    # --- B5. 商品説明 ---
    print("  📝 商品説明を入力...")
    desc_input = page.locator('textarea[name="detail"]')
    desc_input.fill(listing.description)

    # --- B6. 配送料の負担（select） ---
    print("  📦 配送料の負担を設定...")
    carriage_select = page.locator('select[name="carriage"]')
    if carriage_select.count() > 0:
        fee_label = listing.shipping_fee or "送料込み（出品者が負担）"
        # ラクマの表記に合わせる
        if "出品者負担" in fee_label or "出品者が負担" in fee_label or "送料込み" in fee_label:
            carriage_select.select_option(value="1")
        else:
            carriage_select.select_option(value="2")

    # --- B7. 配送方法（ボタン型） ---
    print("  🚚 配送方法を選択...")
    # 配送方法はボタンとして表示されている
    shipping_button = page.locator('button:has-text("かんたんラクマパック")')
    if shipping_button.count() > 0 and "かんたんラクマパック" in listing.shipping_method:
        # すでに選択済みならスキップ
        print("  ✅ 配送方法は既に選択済み")
    else:
        delivery_label = page.locator('label:has-text("配送方法")')
        delivery_button = delivery_label.locator("..").locator("button")
        if delivery_button.count() > 0:
            delivery_button.first.click()
            page.wait_for_timeout(1000)

    # --- B8. 発送日の目安（select） ---
    print("  ⏰ 発送日の目安を設定...")
    days_select = page.locator('select[name="deliveryDate"]')
    if days_select.count() > 0:
        if "1〜2日" in (listing.shipping_days or "") or "1～2日" in (listing.shipping_days or ""):
            days_select.select_option(value="1")
        elif "2〜3日" in (listing.shipping_days or "") or "2～3日" in (listing.shipping_days or ""):
            days_select.select_option(value="2")
        else:
            days_select.select_option(value="3")

    # --- B9. 発送元の地域（select） ---
    print("  📍 発送元の地域を設定...")
    area_select = page.locator('select[name="deliveryArea"]')
    if area_select.count() > 0:
        area_select.select_option(label=listing.shipping_region)

    # --- B10. 販売価格 ---
    print("  💰 販売価格を入力...")
    price_input = page.locator('input[name="sellPrice"]')
    price_input.fill(str(listing.price))


def click_draft_save(page: Page) -> None:
    """下書き保存ボタンをクリック。出品ボタンは絶対に押さない."""
    draft_btn = page.locator('button:has-text("下書きに保存する")')
    if draft_btn.count() > 0:
        # 安全確認: 危険ボタンでないことを再チェック
        text = draft_btn.first.inner_text()
        if is_dangerous_button(text):
            print("⚠️  危険ボタンのためスキップします。手動で保存してください。")
            return
        draft_btn.first.click()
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

        # セッション復元
        ensure_session_dir()
        ctx_opts: dict[str, str] = {}
        sp = session_path(SITE)
        if has_valid_session(SITE):
            ctx_opts["storage_state"] = str(sp)
            print("✅ 保存済みセッションを読み込みました。")

        context = browser.new_context(**ctx_opts)
        page = context.new_page()

        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2000)

        # ログインチェック
        if "login" in page.url.lower() or "sign_in" in page.url.lower():
            abort("ログインが必要です。先に login.py を実行してください。")

        print("\n📝 フォーム入力を開始します...")
        fill_form(page, listing, product_dir=product_dir)

        click_draft_save(page)
        page.wait_for_timeout(2000)
        print("\n✅ 下書き保存が完了しました。")
        print("⚠️  公開はユーザー自身で実施してください。")

        context.storage_state(path=str(sp))
        print(f"💾 セッションを保存しました: {sp}")

        context.close()
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ラクマ出品自動入力")
    parser.add_argument("--input", required=True, help="listings/rakuma.md のパス")
    parser.add_argument("--dry-run", action="store_true", help="入力内容の確認のみ")
    parser.add_argument("--headless", action="store_true", help="ヘッドレスモードで実行")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        abort(f"ファイルが見つかりません: {input_path}")

    listing = parse_listing_md(input_path)

    # JSON版も保存
    json_path = input_path.with_suffix(".json")
    save_listing_json(listing, json_path)
    print(f"📄 JSON保存: {json_path}")

    # 商品フォルダ = listings/ の親フォルダ
    product_dir = input_path.parent.parent
    run(listing, dry_run=args.dry_run, product_dir=product_dir,
        headless=args.headless)


if __name__ == "__main__":
    main()
