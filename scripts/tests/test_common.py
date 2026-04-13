"""common.py のユニットテスト."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from common import (
    Listing,
    is_dangerous_button,
    parse_listing_md,
    save_listing_json,
)


@pytest.fixture()
def sample_listing_md(tmp_path: Path) -> Path:
    """サンプルのlisting mdファイルを作成."""
    content = textwrap.dedent("""\
        ---
        site: mercari
        title: "HMT SONA 0231 手巻き メンズ 腕時計 80s ヴィンテージ 美品"
        price: 12000
        category: "ファッション > メンズ > 時計 > その他"
        condition: "目立った傷や汚れなし"
        brand: "HMT"
        shipping_method: "らくらくメルカリ便"
        shipping_fee: "送料込み（出品者負担）"
        shipping_region: "神奈川県"
        shipping_days: "1〜2日で発送"
        ---

        ヴィンテージウォッチ愛好家必見！

        【仕様】
        ・ブランド：HMT SONA

        #HMT #HMTSONA #インド時計
    """)
    p = tmp_path / "mercari.md"
    p.write_text(content, encoding="utf-8")
    return p


class TestParseListing:
    def test_parse_basic_fields(self, sample_listing_md: Path) -> None:
        listing = parse_listing_md(sample_listing_md)
        assert listing.site == "mercari"
        assert listing.title == "HMT SONA 0231 手巻き メンズ 腕時計 80s ヴィンテージ 美品"
        assert listing.price == 12000
        assert listing.brand == "HMT"
        assert listing.shipping_region == "神奈川県"

    def test_parse_category(self, sample_listing_md: Path) -> None:
        listing = parse_listing_md(sample_listing_md)
        assert "ファッション" in listing.category
        assert "メンズ" in listing.category

    def test_parse_hashtags(self, sample_listing_md: Path) -> None:
        listing = parse_listing_md(sample_listing_md)
        assert "#HMT" in listing.hashtags
        assert "#HMTSONA" in listing.hashtags
        assert len(listing.hashtags) == 3

    def test_parse_description_body(self, sample_listing_md: Path) -> None:
        listing = parse_listing_md(sample_listing_md)
        assert "ヴィンテージウォッチ愛好家必見" in listing.description

    def test_missing_frontmatter(self, tmp_path: Path) -> None:
        p = tmp_path / "bad.md"
        p.write_text("no frontmatter here", encoding="utf-8")
        with pytest.raises(ValueError, match="frontmatter"):
            parse_listing_md(p)


class TestListingJson:
    def test_to_json(self, sample_listing_md: Path) -> None:
        listing = parse_listing_md(sample_listing_md)
        d = listing.to_json()
        assert d["site"] == "mercari"
        assert d["price"] == 12000
        assert d["category_path"] == ["ファッション", "メンズ", "時計", "その他"]

    def test_save_json(self, sample_listing_md: Path, tmp_path: Path) -> None:
        listing = parse_listing_md(sample_listing_md)
        out = tmp_path / "mercari.json"
        save_listing_json(listing, out)
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["title"] == listing.title
        assert data["price"] == 12000


class TestSafetyChecks:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("出品する", True),
            ("確定する", True),
            ("公開する", True),
            ("出品を確定", True),
            ("下書きに保存する", False),
            ("下書き保存", False),
            ("キャンセル", False),
        ],
    )
    def test_dangerous_button(self, text: str, expected: bool) -> None:
        assert is_dangerous_button(text) == expected
