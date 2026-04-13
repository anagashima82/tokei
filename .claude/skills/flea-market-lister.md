---
name: flea-market-lister
description: フリマ3サイト（ラクマ・メルカリ・Yahoo!フリマ）への出品情報を並列生成するスキル。「フリマ出品」「出品情報を作って」「メルカリに出品」等で起動。
trigger: フリマ出品|出品情報|メルカリ|ラクマ|Yahoo!フリマ|ヤフフリ|出品して
---

# フリマ出品情報 並列生成スキル

商品フォルダ（写真＋メモ）から、ラクマ・メルカリ・Yahoo!フリマの3サイト分の出品情報を**並列Agent**で高速生成する。

## 起動条件

ユーザーが以下のいずれかを言及した場合に起動:
- 「フリマ出品」「出品情報を作って」「出品して」
- 「メルカリ/ラクマ/Yahoo!フリマに出品」
- 商品フォルダのパスを指定して出品を依頼

## Step 1: 商品フォルダの特定

1. ユーザーから商品フォルダのパスを受け取る
2. 未指定の場合、プロジェクトルート直下のフォルダを一覧して選択を促す
3. フォルダ内の画像ファイル（`*.jpg`, `*.JPG`, `*.png`）をリストアップ
4. メモファイル（`*.txt` または `*.md`）を読み込む

## Step 2: 共通情報の抽出（1回だけ実行）

メモファイルから以下を抽出する。**ChatGPTへの指示文（「〜を考えて」「〜にいれて」等）は無視**し、商品の事実情報のみ取り出す:

```yaml
product:
  name: ""           # 商品名（フォルダ名から推定可）
  brand: ""          # ブランド名
  model: ""          # 型番
  movement: ""       # ムーブメント（手巻き/クォーツ等）
  gender: ""         # レディース/メンズ
  case_size: ""      # ケースサイズ
  wrist_size: ""     # 腕回り
  dial_color: ""     # 文字盤カラー
  belt_color: ""     # ベルトカラー
  material: ""       # 素材
  features: []       # 特徴（オープンハート等）
  era: ""            # 年代（80s等）
  jewels: ""         # 石数（17石等）
  accessories: ""    # 附属品

condition:
  overall: ""        # 全体状態
  glass: ""          # ガラス面
  dial: ""           # 文字盤
  bezel: ""          # ベゼル
  case_side: ""      # ケース横
  case_back: ""      # ケース裏
  belt: ""           # ベルト
  function: ""       # 動作状況
  rank: ""           # 商品状態ランク（目立った傷や汚れなし 等）

pricing:
  price: 0           # 売値（円）
  shipping_size: ""  # 発送サイズ（ネコポス/宅急便コンパクト等）
```

### デフォルト設定の読み込み

`skills/flea-market-lister/config/defaults.yaml` を読み込み、以下をデフォルトとして適用:
- 発送元地域: 神奈川県
- 発送までの日数: 1〜2日で発送
- 定型挿入句（即購入OK / 複数購入割引 / 他サイト販売中 / コメント歓迎）
- サイト別配送方法マッピング

## Step 3: 並列Agentで3サイト分を同時生成

**重要: 以下の3つのAgentを1つのメッセージで並列起動すること。**

各Agentに渡す情報:
- Step 2で抽出した共通情報（YAML形式）
- サイト固有の制約（下記「サイト別ルール」セクション）
- `skills/flea-market-lister/skills/description-refiner/targets/` 配下にターゲット文があれば、文体の参考として渡す

### Agent 1: ラクマ用生成

```
subagent_type: general-purpose
model: sonnet

タスク: 以下の共通商品情報からラクマ向けの出品情報を生成してください。

【共通商品情報】
{Step 2の抽出結果をここに展開}

【ラクマ固有ルール】
- タイトル: 最大65文字（SEOのためフル活用）
- 商品説明: 最大1000文字
- ハッシュタグ: 説明末尾に #タグ 形式で10個
- カテゴリ:
  - レディース時計 → レディース > ファッション小物 > 腕時計
  - メンズ時計 → メンズ > 小物 > 腕時計
- 配送方法: かんたんラクマパック(ヤマト運輸)
- 配送料: 送料込み（出品者負担）
- 発送元: 神奈川県
- 発送日数: 支払い後、1〜2日で発送

【出力形式】
以下のmarkdownを生成し、<商品フォルダ>/listings/rakuma.md に Write で保存:

---
site: rakuma
title: "（65文字以内のタイトル）"
price: （数値）
category: "（カテゴリパス）"
condition: "（商品状態）"
brand: "（ブランド名）"
shipping_method: "かんたんラクマパック(ヤマト運輸)"
shipping_fee: "送料込み（出品者負担）"
shipping_region: "神奈川県"
shipping_days: "支払い後、1〜2日で発送"
---

{商品説明全文（キャッチコピー〜ハッシュタグまで）}
```

### Agent 2: メルカリ用生成

```
subagent_type: general-purpose
model: sonnet

タスク: 以下の共通商品情報からメルカリ向けの出品情報を生成してください。

【共通商品情報】
{Step 2の抽出結果をここに展開}

【メルカリ固有ルール】
- タイトル: 最大40文字（3サイト中最短。ブランド > 主要特徴 > カラー > 状態の優先順位で削る）
- 商品説明: 最大1000文字
- ハッシュタグ: 説明末尾に #タグ 形式で10個
- カテゴリ:
  - レディース時計 → ファッション > レディース > 時計 > その他
  - メンズ時計 → ファッション > メンズ > 時計 > その他
- 配送方法: らくらくメルカリ便（匿名配送）
  - ネコポス/宅急便コンパクト/宅急便 → らくらくメルカリ便（ヤマト運輸）
  - ゆうパケット → ゆうゆうメルカリ便（日本郵便）
- 配送料: 送料込み（出品者負担）
- 発送元: 神奈川県
- 発送日数: 1〜2日で発送
- 販売価格下限: 300円

【出力形式】
以下のmarkdownを生成し、<商品フォルダ>/listings/mercari.md に Write で保存:

---
site: mercari
title: "（40文字以内のタイトル）"
price: （数値）
category: "（カテゴリパス）"
condition: "（商品状態）"
brand: "（ブランド名）"
shipping_method: "らくらくメルカリ便"
shipping_fee: "送料込み（出品者負担）"
shipping_region: "神奈川県"
shipping_days: "1〜2日で発送"
---

{商品説明全文（キャッチコピー〜ハッシュタグまで）}
```

### Agent 3: Yahoo!フリマ用生成

```
subagent_type: general-purpose
model: sonnet

タスク: 以下の共通商品情報からYahoo!フリマ向けの出品情報を生成してください。

【共通商品情報】
{Step 2の抽出結果をここに展開}

【Yahoo!フリマ固有ルール】
- タイトル: 最大65文字（SEO重視、ほぼフルに使う）
- 商品説明: 最大1000文字
- ハッシュタグ: 説明末尾に #タグ 形式で10個（補助的）
- 画像: 最大10枚（メルカリ/ラクマの20枚より少ない）
- カテゴリ:
  - レディース時計 → ファッション > 腕時計、アクセサリー > レディース腕時計 > 腕時計
  - メンズ時計 → ファッション > 腕時計、アクセサリー > メンズ腕時計 > 腕時計
- 配送方法: おてがる配送（ヤマト運輸）
- 配送料: 送料無料（出品者負担）
- 発送元: 神奈川県
- 発送日数: 1〜2日で発送

【出力形式】
以下のmarkdownを生成し、<商品フォルダ>/listings/yahoo.md に Write で保存:

---
site: yahoo-fleamarket
title: "（65文字以内のタイトル）"
price: （数値）
category: "（カテゴリパス）"
condition: "（商品状態）"
brand: "（ブランド名）"
shipping_method: "おてがる配送（ヤマト運輸）"
shipping_fee: "送料無料（出品者負担）"
shipping_region: "神奈川県"
shipping_days: "1〜2日で発送"
---

{商品説明全文（キャッチコピー〜ハッシュタグまで）}
```

## Step 4: summary.md の生成

3つのAgentが完了したら、`listings/summary.md` を生成する:

```markdown
# 出品サマリー: {商品名}

| 項目 | ラクマ | メルカリ | Yahoo!フリマ |
|---|---|---|---|
| タイトル | {65文字} | {40文字} | {65文字} |
| 価格 | {価格}円 | {価格}円 | {価格}円 |
| カテゴリ | {パス} | {パス} | {パス} |
| 配送方法 | {方法} | {方法} | {方法} |

## ラクマ用説明文
{rakuma.mdの説明文}

## メルカリ用説明文
{mercari.mdの説明文}

## Yahoo!フリマ用説明文
{yahoo.mdの説明文}
```

## Step 5: ユーザー確認

summary.md の内容をユーザーに提示し、修正要望があれば反映する。

---

## 商品説明の標準フォーマット（3サイト共通）

```
{キャッチコピー}（1文、15〜30文字）

{この商品の価値を伝える文章}（2〜4文）

【仕様】
・ブランド：
・ムーブメント/型番：
・表示形式：
・カラー：
・サイズ：
・腕回り/重さ：
・附属品：

【状態】
{メモの状態情報を箇条書き}

▪️発送について
丁寧に梱包し、追跡可能な匿名配送で迅速に発送いたします。
スピード発送（当日もしくは翌日）対応です。

即購入OK！
複数購入でさらに割引あり
他サイトでも販売中の為、早い者勝ちです！

■この商品を購入して出来ること
・（5項目前後の箇条書き）

ご質問などありましたらお気軽にコメントください♪

#ハッシュタグ1 #ハッシュタグ2 ... #ハッシュタグ10
```

## ハッシュタグ生成ルール
- 10個を目安
- 軸: ブランド / カテゴリ / 対象（レディース/メンズ）/ 特徴 / カラー / 形状 / 状態 / 補助キーワード

## オリジナル文章生成ルール（必須）

- 参考サイトの文章は**絶対に流用しない**
- ユーザーのメモ + defaults.yaml + 画像からのみ生成
- キャッチコピーが参考文と3語以上連続一致していないかセルフチェック
- 一致・類似がある場合は**ゼロから書き直す**

## description-refiner（オプション）

ユーザーが「過去の出品文と同じ文体で」「原文に寄せて」と指示した場合のみ起動:
1. `skills/flea-market-lister/skills/description-refiner/targets/` からターゲット文を読み込む
2. `scripts/similarity.py` で類似度を計算
3. 全体90%以上 & 各ブロック85%以上になるまで反復改善（最大10回）
4. 合格したら `result.md` として保存

---

## Step 6: Playwrightによるブラウザ自動入力（Phase 2）

ユーザーが「出品して」「ブラウザに入力して」と指示した場合に実行する。

### 事前準備（初回のみ）
```bash
pip install -r requirements.txt
playwright install chromium
```

### 単一商品の入力
```bash
# dry-run（確認のみ、ブラウザ操作なし）
python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.md" --dry-run
python3 scripts/fill_rakuma.py --input "<商品フォルダ>/listings/rakuma.md" --dry-run
python3 scripts/fill_yahoo.py --input "<商品フォルダ>/listings/yahoo.md" --dry-run

# 実行（ブラウザが開いて自動入力→下書き保存）
python3 scripts/fill_mercari.py --input "<商品フォルダ>/listings/mercari.md"
python3 scripts/fill_rakuma.py --input "<商品フォルダ>/listings/rakuma.md"
python3 scripts/fill_yahoo.py --input "<商品フォルダ>/listings/yahoo.md"
```

### 安全ルール
- **「出品する」ボタンは絶対にクリックしない**（下書き保存まで）
- 画像アップロードはユーザー手動
- 価格入力前にターミナルで確認プロンプト表示
- ログインが必要な場合はユーザーに手動ログインを促す
- セッション（Cookie）は `~/.flea-market-sessions/` に保存（リポジトリに含めない）

## Step 7: 複数商品の一括処理（Phase 3）

### 商品フォルダの自動検出
```bash
# プロジェクト内の商品フォルダを一覧表示
python3 scripts/batch_pipeline.py --auto-detect

# 全商品の出品情報を一括生成（Claude Codeスキル経由）
python3 scripts/batch_pipeline.py --auto-detect --generate-only

# 全商品をブラウザ入力（dry-run）
python3 scripts/batch_pipeline.py --auto-detect --fill-only --dry-run

# 全商品をブラウザ入力（実行）
python3 scripts/batch_pipeline.py --auto-detect --fill-only

# 特定サイトのみ
python3 scripts/batch_pipeline.py --auto-detect --fill-only --sites mercari,rakuma
```

### パイプライン構成
```
[商品A] ──→ [並列Agent生成] ──→ listings/*.md ──→ [Playwright入力] ──→ 下書きA
[商品B] ──→ [並列Agent生成] ──→ listings/*.md ──→ [Playwright入力] ──→ 下書きB
```
- 情報生成: 商品ごと × サイトごと = 最大9並列Agent
- ブラウザ入力: サイト単位で直列（セッション再利用）
- サイト間は並列可能（3ブラウザ並行）
