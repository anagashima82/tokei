# CLAUDE.md — フリマ出品自動化プロジェクト

承認（許可）を求めるときは、**必ず日本語で、中学生でもわかる言葉で**説明してください。

## 説明のルール
- 専門用語・英語オプション（例: `--allow-local-files`）はそのまま見せず、意味を言い換える
- 「何のために」「何が起きるか」を1〜2文で説明する
- こわい操作（削除など）は ⚠️ をつける

---

## プロジェクト概要

腕時計を中心としたフリマ出品（ラクマ・メルカリ・Yahoo!フリマ）の一括出品ワークフロー。
商品フォルダ（写真＋メモtxt）から3サイト分の出品情報を生成し、各サイトに登録する。

### 現行スキル構成（Cowork版）

```
skills/flea-market-lister/
├── SKILL.md                           # 親スキル（全体フロー定義）
├── CLAUDE.md                          # Cowork版の動作ガイド
├── config/defaults.yaml               # デフォルト設定（発送元・定型句等）
├── templates/memo-template.txt        # メモ記載テンプレート
├── references/reference-listings.md   # 参考出品のメタ情報
└── skills/
    ├── rakuma/SKILL.md                # ラクマ子スキル
    ├── mercari/SKILL.md               # メルカリ子スキル
    ├── yahoo-fleamarket/SKILL.md      # Yahoo!フリマ子スキル
    └── description-refiner/           # 説明文の類似度反復改善
        ├── SKILL.md
        ├── scripts/similarity.py
        ├── targets/                   # ユーザー過去出品文（スタイル基準）
        ├── candidates/                # 反復候補
        └── result.md                  # 最終合格文
```

### 商品フォルダ構成

```
<商品名フォルダ>/
├── IMG_*.jpg / IMG_*.JPG              # 商品写真
├── Chat Gpt 実店舗質問.txt             # メモ（商品情報＋ChatGPTへの指示混在）
├── drive-download-*.zip               # Google Drive DL元
└── listings/                          # 出力先（生成後）
    ├── rakuma.md
    ├── mercari.md
    ├── yahoo.md
    └── summary.md
```

---

## 現行の課題分析

### ボトルネック: Claude in Chromeによるブラウザ自動入力が遅い

| 工程 | 現行（Cowork） | 所要時間目安 |
|---|---|---|
| メモ読み込み・情報抽出 | Claudeが手動で読む | 〜1分 |
| 出品情報生成（3サイト） | **逐次**生成 | 〜5分 |
| ブラウザ入力（3サイト） | Claude in Chromeで**1サイトずつ** | 〜15分/サイト |
| **合計（1商品）** | | **〜50分** |

**遅い主な理由:**
1. 3サイトの出品情報を**逐次生成**している（並列化できていない）
2. ブラウザ自動入力が**Claude in Chrome経由**で低速（DOM操作のラウンドトリップ）
3. description-refinerの反復改善が**最大10回ループ**（類似度90%到達まで）
4. 毎回SKILL.mdを全て読み直すコンテキスト構築コスト

---

## Claude Code移管設計

### Phase 1: 出品情報生成の高速化 ✅ 実装済み

**スキルファイル:** `.claude/skills/flea-market-lister.md`

#### 使い方

```
ユーザー: 「このフォルダの商品をフリマ出品して」
ユーザー: 「k260404 HMT... フォルダの出品情報を作って」
```

#### アーキテクチャ

```
[メモ読み込み] → 共通情報抽出（1回だけ）
                     ↓
              ┌──────┼──────┐
              ↓      ↓      ↓
          [ラクマ] [メルカリ] [Yahoo]   ← 並列Agent（sonnet）
              ↓      ↓      ↓
              └──────┼──────┘
                     ↓
              [summary.md生成] → ユーザー確認
```

- 共通情報の抽出を1回だけ行い、3つのAgentに同じ情報を渡す
- 各Agentはサイト固有ルール（文字数・カテゴリ・配送方法）に従って独立生成
- 出力は `<商品フォルダ>/listings/{rakuma,mercari,yahoo,summary}.md`

#### description-refiner（オプション）

- ユーザーが「過去の出品文と同じ文体で」と指示した場合のみ起動
- `skills/flea-market-lister/skills/description-refiner/targets/` のターゲット文を参照
- `scripts/similarity.py` で類似度90%以上まで反復改善

### Phase 2: ブラウザ自動入力の高速化 ✅ 実装済み

**スクリプト:** `scripts/fill_{rakuma,mercari,yahoo}.py`

#### セットアップ（初回のみ）
```bash
# （1）依存パッケージのインストール
pip install -r requirements.txt

# （2）Playwrightブラウザのインストール
playwright install chromium

# （3）セッションディレクトリの確認
mkdir -p ~/.flea-market-sessions

# （4）テストの実行（動作確認）
cd scripts && python3 -m pytest tests/ -v
```

#### 使い方
```bash
# dry-run（確認のみ）
python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.md" --dry-run

# 実行（ブラウザが開いて自動入力→下書き保存）
python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.md"
```

#### 安全ルール
- **「出品する」ボタンは絶対にクリックしない**（`is_dangerous_button()` でガード）
- 画像アップロード: ユーザー手動（Enterキーで続行）
- 価格入力前: ターミナルで確認プロンプト表示
- `--dry-run`: ブラウザ操作なしで入力内容だけ表示
- セッション: `~/.flea-market-sessions/` に保存（`.gitignore` 済み）

**危険ボタン判定（common.py より）:**
```python
DANGEROUS_BUTTONS = {
    "出品する",
    "確定する",
    "公開する",
    "出品を確定",
    # ... その他7-10個の危険ボタンテキスト
}

def is_dangerous_button(text: str) -> bool:
    """ボタンテキストが危険なキーワードを含むか判定"""
    for danger in DANGEROUS_BUTTONS:
        if danger in text:
            return True
    return False
```

- セッション有効期限: 7日
- Cookie 保存先: `~/.flea-market-sessions/{site}.json`

#### テスト
```bash
cd scripts && python3 -m pytest tests/ -v   # 32テスト全通過（2026-04-06）
```

**テスト構成:**
- `test_common.py`: frontmatter解析・JSON変換・安全チェック（7+条件パラメータ）
- `test_batch_pipeline.py`: 商品フォルダ検出（5テスト）
- `test_fill_mercari_brand.py`: メルカリブランド欄・都道府県マッピング・条件ラベル（13テスト新規）

#### メルカリ固有の実装ルール

**ブランド欄の処理（2026-04-06 新規実装）:**
```python
# fill_mercari.py 行146-156: B1.5 として商品名の後に挿入
brand_input = page.locator('input[placeholder*="ブランド"], input[name*="brand"]')
if brand_input.count() > 0 and listing.brand:
    brand_input.first.fill(listing.brand)
    # サジェストが出たらクリック
    suggestion = page.get_by_text(listing.brand, exact=False)
    if suggestion.count() > 0:
        suggestion.first.click()
```

- ブランド欄は「検索型」（他サイトと異なる）
- 該当なしの場合は空欄でOK（エラーにならない）
- ラクマ・Yahoo!フリマと同じサジェスト選択パターンを使用

**都道府県マッピング（メルカリ特有）:**
- 各都道府県を select value（"1" 〜 "47"）にマッピング
- `PREF_VALUES` 辞書で47都道府県全対応
- 例：神奈川県 → "14"

### Phase 3: パイプライン統合 ✅ 実装済み

**スクリプト:** `scripts/batch_pipeline.py`

#### 使い方
```bash
# 商品フォルダを自動検出して一覧表示
python3 scripts/batch_pipeline.py --auto-detect

# 全商品のブラウザ入力（dry-run）
python3 scripts/batch_pipeline.py --auto-detect --fill-only --dry-run

# 全商品のブラウザ入力（実行）
python3 scripts/batch_pipeline.py --auto-detect --fill-only

# 特定サイトのみ
python3 scripts/batch_pipeline.py --auto-detect --fill-only --sites mercari,rakuma
```

#### パイプライン構成
```
[商品A] ──→ [並列Agent生成] ──→ listings/*.md ──→ [Playwright入力] ──→ 下書きA
[商品B] ──→ [並列Agent生成] ──→ listings/*.md ──→ [Playwright入力] ──→ 下書きB
```
- 情報生成: 商品ごと × サイトごと = 最大9並列Agent
- ブラウザ入力: サイト単位で直列（セッション再利用）
- サイト間は並列可能（3ブラウザ並行）
- **期待効果:** 3商品 × 3サイト = 9出品 → 現行〜2.5時間 → **〜15分**

---

## 移管ロードマップ

| Phase | 内容 | 前提条件 | 見込み |
|---|---|---|---|
| **Phase 1** ✅ | 出品情報の並列生成スキル化 | 完了 | 生成3倍速 |
| **Phase 2** ✅ | Playwrightによるブラウザ自動入力 | `pip install -r requirements.txt && playwright install chromium` | 入力7倍速 |
| **Phase 3** ✅ | 複数商品一括パイプライン | Phase 1+2完了 | 全体10倍速 |

---

## ファイル構成

```
Tokei/
├── CLAUDE.md                          # このファイル（設計書）
├── .claude/skills/
│   └── flea-market-lister.md          # Claude Codeスキル（Phase 1）
├── .gitignore
├── requirements.txt                   # Python依存パッケージ
├── scripts/                           # Phase 2 & 3
│   ├── common.py                      # 共通ユーティリティ（Listing解析・安全チェック）
│   ├── fill_rakuma.py                 # ラクマ Playwrightスクリプト
│   ├── fill_mercari.py                # メルカリ Playwrightスクリプト
│   ├── fill_yahoo.py                  # Yahoo!フリマ Playwrightスクリプト
│   ├── batch_pipeline.py              # 一括パイプライン
│   ├── login.py                       # ログイン＆セッション保存（手動ログイン自動検知）
│   └── tests/
│       ├── test_common.py             # common.py テスト
│       ├── test_batch_pipeline.py     # batch_pipeline.py テスト
│       └── test_fill_mercari_brand.py # メルカリ ブランド欄・タイトル截断テスト
├── skills/                            # 旧Coworkスキル（参照用に残す）
│   └── flea-market-lister/
│       ├── SKILL.md / CLAUDE.md
│       ├── config/defaults.yaml       # デフォルト設定（現行使用中）
│       ├── templates/memo-template.txt
│       ├── references/reference-listings.md
│       └── skills/{rakuma,mercari,yahoo-fleamarket,description-refiner}/
├── <商品フォルダA>/
│   ├── *.jpg / *.JPG                  # 商品写真
│   ├── *.txt                          # メモ
│   └── listings/                      # 生成出力（Phase 1で生成）
│       ├── rakuma.md / rakuma.json
│       ├── mercari.md / mercari.json
│       ├── yahoo.md / yahoo.json
│       └── summary.md
└── <商品フォルダB>/ ...
```

---

## 重要ルール（全Phase共通）

### オリジナル文章生成ルール
- 参考サイトの文章は**絶対に流用しない**
- ユーザーのメモ + defaults.yaml + 商品画像からのみ生成
- `references/reference-listings.md` は構造（項目の並び順）のみ参考

### 安全ルール
- **「出品する」ボタンは絶対にクリックしない**（下書き保存まで）
- 価格・カテゴリ・配送方法は入力前にユーザー確認
- 認証情報（Cookie・パスワード）はリポジトリに含めない
- 画像アップロードはユーザー手動

### サイト別タイトル文字数
| サイト | 最大文字数 |
|---|---|
| ラクマ | 65文字 |
| Yahoo!フリマ | 65文字 |
| メルカリ | 40文字 |

### メモファイルの注意
- 現行のメモ（`Chat Gpt 実店舗質問.txt`）にはChatGPTへの指示文が混在している
- 商品情報（状態・サイズ・価格等）のみを抽出し、指示文は無視する
- 将来的には `templates/memo-template.txt` 形式への統一を推奨

---

## よく使うコマンド

```bash
# 類似度チェック（description-refiner）
python3 skills/flea-market-lister/skills/description-refiner/scripts/similarity.py \
  --target <ターゲット文> --candidate <候補文>

# Playwright実行（Phase 2以降）
python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.json" --dry-run
python3 scripts/fill_rakuma.py --input "<商品フォルダ>/listings/rakuma.json"
python3 scripts/fill_yahoo.py --input "<商品フォルダ>/listings/yahoo.json"
```
