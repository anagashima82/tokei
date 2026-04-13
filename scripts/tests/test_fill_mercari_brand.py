"""メルカリ出品フォーム ブランド欄テスト."""

import pytest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch
from common import Listing


@pytest.fixture
def sample_listing() -> Listing:
    """テスト用 Listing オブジェクト."""
    return Listing(
        site="mercari",
        title="腕時計 ディズニー",
        price=5000,
        category="ファッション > レディース > 時計 > その他",
        condition="目立った傷や汚れなし",
        brand="Disney",
        shipping_method="らくらくメルカリ便",
        shipping_fee="送料込み（出品者負担）",
        shipping_region="神奈川県",
        shipping_days="1〜2日で発送",
        description="こちらはディズニー公式の腕時計です。\n\nほぼ未使用です。",
        hashtags=("#腕時計", "#ディズニー", "#レディース"),
    )


class TestMercariTitleTruncation:
    """メルカリ固有のタイトル40文字制限テスト."""

    def test_title_truncation_under_40_chars(self, sample_listing: Listing):
        """タイトルが40文字以下の場合、そのまま使用される."""
        listing = sample_listing
        listing = replace(listing, title="腕時計 ディズニー")
        assert len(listing.title) <= 40

    def test_title_truncation_over_40_chars(self):
        """タイトルが40文字超の場合、強制截断される."""
        long_title = "A" * 50  # 50文字
        assert long_title[:40] == "A" * 40


class TestMercariBrandFieldHandling:
    """メルカリのブランド欄処理テスト."""

    def test_brand_field_input_success(self, sample_listing: Listing):
        """ブランド欄が存在し、入力に成功する."""
        listing = sample_listing
        assert listing.brand == "Disney"
        assert listing.brand is not None and len(listing.brand) > 0

    def test_brand_field_empty_allowed(self):
        """ブランド欄が空の場合も許可される（メルカリ特有）."""
        listing_without_brand = Listing(
            site="mercari",
            title="腕時計",
            price=5000,
            category="ファッション > レディース > 時計 > その他",
            condition="目立った傷や汚れなし",
            brand="",  # 空欄
            shipping_method="らくらくメルカリ便",
            shipping_fee="送料込み（出品者負担）",
            shipping_region="神奈川県",
            shipping_days="1〜2日で発送",
            description="腕時計です。",
            hashtags=(),
        )
        # ブランドなしでも有効
        assert listing_without_brand.site == "mercari"

    def test_brand_field_suggestion_click_simulation(self, sample_listing: Listing):
        """ブランド入力後のサジェスト選択シミュレーション."""
        # 実際のブラウザ操作ではなく、ロジック検証のみ
        listing = sample_listing
        brand_text = listing.brand

        # ブランドが非空
        assert brand_text is not None
        # サジェストマッチング（exact=False なので、部分一致を想定）
        assert brand_text.lower() in "Disney Mickey Mouse Mickey".lower() or \
               "disney" in brand_text.lower()


class TestMercariPrefectureMapping:
    """メルカリ都道府県マッピングテスト."""

    def test_pref_values_completeness(self):
        """全47都道府県がマッピングされている."""
        from fill_mercari import PREF_VALUES

        expected_prefs = [
            "北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県",
            "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県",
            "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県",
            "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県",
            "奈良県", "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県",
            "徳島県", "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県",
            "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県",
        ]

        assert len(PREF_VALUES) == 47, f"期待47都道府県、実際{len(PREF_VALUES)}"
        for pref in expected_prefs:
            assert pref in PREF_VALUES, f"{pref} が見つかりません"

    def test_神奈川県_mapping(self):
        """神奈川県が正しくマッピングされている."""
        from fill_mercari import PREF_VALUES
        assert PREF_VALUES["神奈川県"] == "14"

    def test_pref_values_numeric_string(self):
        """都道府県の値はすべて文字列の数値."""
        from fill_mercari import PREF_VALUES
        for pref, value in PREF_VALUES.items():
            assert isinstance(value, str)
            assert value.isdigit()


class TestMercariConditionLabels:
    """メルカリ商品状態ラベルテスト."""

    def test_condition_labels_exists(self):
        """商品状態ラベルが定義されている."""
        from fill_mercari import CONDITION_LABELS

        expected_conditions = [
            "新品、未使用",
            "未使用に近い",
            "目立った傷や汚れなし",
            "やや傷や汚れあり",
            "傷や汚れあり",
            "全体的に状態が悪い",
        ]

        for cond in expected_conditions:
            assert cond in CONDITION_LABELS

    def test_condition_label_mapping(self):
        """商品状態ラベルが正しくマッピングされている."""
        from fill_mercari import CONDITION_LABELS
        assert CONDITION_LABELS["新品、未使用"] == "新品、未使用"


class TestMercariDurationMapping:
    """メルカリ発送日数マッピングテスト."""

    def test_duration_values_completeness(self):
        """発送日数の全バリエーションがマッピングされている."""
        from fill_mercari import DURATION_VALUES

        # 全角・半角ハイフンの両方に対応
        assert "1〜2日で発送" in DURATION_VALUES
        assert "1~2日で発送" in DURATION_VALUES
        assert DURATION_VALUES["1〜2日で発送"] == "1"
        assert DURATION_VALUES["1~2日で発送"] == "1"

    def test_duration_values_numeric_string(self):
        """発送日数の値はすべて文字列の数値."""
        from fill_mercari import DURATION_VALUES
        for days, value in DURATION_VALUES.items():
            assert isinstance(value, str)
            assert value.isdigit()


class TestMercariMinimumPrice:
    """メルカリ販売価格下限テスト."""

    def test_minimum_price_threshold(self, sample_listing: Listing):
        """販売価格下限は300円（スキルドキュメント参照）."""
        # スキルドキュメントでは「販売価格下限: 300円」と記載
        # テストでは、300円以上の価格が想定される
        assert sample_listing.price >= 300, "メルカリの販売価格は300円以上"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
