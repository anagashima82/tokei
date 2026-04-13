"""batch_pipeline.py のユニットテスト."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from batch_pipeline import IGNORE_DIRS, detect_product_folders


@pytest.fixture()
def mock_project(tmp_path: Path) -> Path:
    """テスト用のプロジェクト構造を作成."""
    # 商品フォルダ1（listings あり）
    product1 = tmp_path / "HMT SONA 腕時計"
    product1.mkdir()
    (product1 / "IMG_001.jpg").write_bytes(b"\xff\xd8")
    (product1 / "memo.txt").write_text("売値：12000円", encoding="utf-8")
    listings1 = product1 / "listings"
    listings1.mkdir()
    (listings1 / "rakuma.md").write_text(
        textwrap.dedent("""\
            ---
            site: rakuma
            title: "test"
            price: 12000
            category: "メンズ > 小物 > 腕時計"
            condition: "目立った傷や汚れなし"
            brand: "HMT"
            shipping_method: "かんたんラクマパック(ヤマト運輸)"
            shipping_fee: "送料込み（出品者負担）"
            shipping_region: "神奈川県"
            shipping_days: "1〜2日で発送"
            ---

            テスト説明文
        """),
        encoding="utf-8",
    )

    # 商品フォルダ2（listings なし）
    product2 = tmp_path / "Disney ミッキー 腕時計"
    product2.mkdir()
    (product2 / "IMG_002.JPG").write_bytes(b"\xff\xd8")
    (product2 / "Chat Gpt.txt").write_text("売値：9800円", encoding="utf-8")

    # 無視すべきフォルダ
    (tmp_path / ".claude").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "skills").mkdir()

    return tmp_path


class TestDetectProductFolders:
    def test_detects_product_folders(self, mock_project: Path) -> None:
        folders = detect_product_folders(mock_project)
        assert len(folders) == 2

    def test_ignores_system_dirs(self, mock_project: Path) -> None:
        folders = detect_product_folders(mock_project)
        names = {f.name for f in folders}
        for ignore in IGNORE_DIRS:
            assert ignore not in names

    def test_detects_listings_status(self, mock_project: Path) -> None:
        folders = detect_product_folders(mock_project)
        by_name = {f.name: f for f in folders}

        hmt = by_name["HMT SONA 腕時計"]
        assert hmt.has_listings is True
        assert "rakuma" in hmt.listing_sites

        disney = by_name["Disney ミッキー 腕時計"]
        assert disney.has_listings is False

    def test_detects_memo_and_images(self, mock_project: Path) -> None:
        folders = detect_product_folders(mock_project)
        for f in folders:
            assert f.has_memo is True
            assert f.has_images is True

    def test_empty_project(self, tmp_path: Path) -> None:
        folders = detect_product_folders(tmp_path)
        assert len(folders) == 0
