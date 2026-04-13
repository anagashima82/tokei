#!/usr/bin/env python3
"""
類似度計算スクリプト

ターゲット文と候補文の類似度を計算し、ブロック別の差分レポートを出力する。

Usage:
    python3 similarity.py --target targets/xxx.md --candidate candidates/iter_00.md
    python3 similarity.py --target targets/xxx.md --candidate candidates/iter_00.md --json
"""

import argparse
import json
import re
import sys
from difflib import SequenceMatcher, unified_diff
from pathlib import Path


def normalize(text: str) -> str:
    """比較用にテキストを正規化。"""
    # 全角空白を半角に
    text = text.replace("\u3000", " ")
    # 連続空白を1つに
    text = re.sub(r"[ \t]+", " ", text)
    # 連続改行を1つに
    text = re.sub(r"\n{2,}", "\n\n", text)
    # 記号の正規化
    text = text.replace("▫️", "▪️").replace("□", "■").replace("・", "・")
    # 前後の空白削除
    return text.strip()


# ブロック分割のルール（見出しのregex と名前）
BLOCK_HEADERS = [
    ("catch", r"^(?!▪️|■|状態[:：]|#).+?$"),  # 先頭の1行（キャッチコピー）は別処理
    ("specs", r"^▪️\s*仕様"),
    ("state", r"^状態[:：]|^▪️\s*コンディション|^▪️\s*状態"),
    ("shipping", r"^▪️\s*発送"),
    ("value_list", r"^■.*(?:価値|できること|出来ること)"),
    ("hashtags", r"^#"),
]


def split_blocks(text: str) -> dict:
    """テキストをブロックに分割して dict で返す。"""
    lines = text.split("\n")
    blocks = {
        "catch": "",
        "value_prose": "",
        "specs": "",
        "state": "",
        "shipping": "",
        "template_phrases": "",
        "value_list": "",
        "closing": "",
        "hashtags": "",
    }

    current = None
    buffer = []
    value_prose_done = False

    def flush(key):
        if key and buffer:
            blocks[key] = "\n".join(buffer).strip()

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if current:
                buffer.append(line)
            continue

        # キャッチコピーは先頭の非空行
        if blocks["catch"] == "" and current is None:
            blocks["catch"] = stripped
            current = "value_prose"
            continue

        # 見出しの検出
        if re.match(r"^▪️\s*仕様", stripped):
            flush(current)
            buffer = [line]
            current = "specs"
            value_prose_done = True
            continue
        if re.match(r"^(状態[:：]|▪️\s*コンディション|▪️\s*状態)", stripped):
            flush(current)
            buffer = [line]
            current = "state"
            continue
        if re.match(r"^▪️\s*発送", stripped):
            flush(current)
            buffer = [line]
            current = "shipping"
            continue
        if stripped.startswith("即購入OK") or stripped.startswith("複数購入") or stripped.startswith("他サイトでも"):
            if current != "template_phrases":
                flush(current)
                buffer = []
                current = "template_phrases"
            buffer.append(line)
            continue
        if re.match(r"^■.*(価値|できること|出来ること)", stripped):
            flush(current)
            buffer = [line]
            current = "value_list"
            continue
        if stripped.startswith("ご質問") or stripped.startswith("コメント"):
            flush(current)
            buffer = [line]
            current = "closing"
            continue
        if stripped.startswith("#"):
            if current != "hashtags":
                flush(current)
                buffer = []
                current = "hashtags"
            buffer.append(line)
            continue

        buffer.append(line)

    flush(current)
    return blocks


def similarity(a: str, b: str) -> float:
    """SequenceMatcher ratio (0.0 - 1.0)。"""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def compute_report(target_text: str, candidate_text: str) -> dict:
    """全体・ブロック別の類似度と差分レポートを返す。"""
    t_norm = normalize(target_text)
    c_norm = normalize(candidate_text)

    overall = SequenceMatcher(None, t_norm, c_norm).ratio()

    t_blocks = split_blocks(target_text)
    c_blocks = split_blocks(candidate_text)

    block_scores = {}
    for key in t_blocks.keys():
        block_scores[key] = {
            "similarity": round(similarity(t_blocks[key], c_blocks[key]), 4),
            "target_len": len(t_blocks[key]),
            "candidate_len": len(c_blocks[key]),
        }

    # 差分（unified diff）
    diff_lines = list(
        unified_diff(
            t_norm.split("\n"),
            c_norm.split("\n"),
            fromfile="target",
            tofile="candidate",
            lineterm="",
            n=1,
        )
    )

    # ハッシュタグの数を集計
    target_tags = re.findall(r"#\S+", t_blocks.get("hashtags", ""))
    cand_tags = re.findall(r"#\S+", c_blocks.get("hashtags", ""))

    # 合格判定
    all_blocks_ok = all(
        v["similarity"] >= 0.85 for k, v in block_scores.items() if v["target_len"] > 0
    )
    tags_ok = abs(len(target_tags) - len(cand_tags)) <= 1
    passed = overall >= 0.90 and all_blocks_ok and tags_ok

    return {
        "overall_similarity": round(overall, 4),
        "block_scores": block_scores,
        "target_hashtag_count": len(target_tags),
        "candidate_hashtag_count": len(cand_tags),
        "target_hashtags": target_tags,
        "candidate_hashtags": cand_tags,
        "passed": passed,
        "threshold": {"overall": 0.90, "per_block": 0.85, "hashtag_diff": 1},
        "diff": diff_lines,
    }


def print_human(report: dict):
    """人間が読みやすい形で出力。"""
    print("=" * 60)
    print(f"全体類似度: {report['overall_similarity']:.4f}  (threshold: 0.90)")
    print(f"合格判定: {'✅ PASS' if report['passed'] else '❌ FAIL'}")
    print("=" * 60)
    print("\n【ブロック別類似度】")
    for key, score in report["block_scores"].items():
        mark = (
            "—"
            if score["target_len"] == 0
            else ("✅" if score["similarity"] >= 0.85 else "❌")
        )
        print(
            f"  {mark} {key:20s} sim={score['similarity']:.4f}  "
            f"target={score['target_len']:4d}字  candidate={score['candidate_len']:4d}字"
        )
    print(
        f"\n【ハッシュタグ】 target={report['target_hashtag_count']} / candidate={report['candidate_hashtag_count']}"
    )
    print("  target:", " ".join(report["target_hashtags"]))
    print("  candid:", " ".join(report["candidate_hashtags"]))
    print("\n【差分（抜粋）】")
    for line in report["diff"][:40]:
        print("  " + line)
    if len(report["diff"]) > 40:
        print(f"  ... (残り{len(report['diff'])-40}行)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, help="ターゲット文のパス")
    parser.add_argument("--candidate", required=True, help="候補文のパス")
    parser.add_argument("--json", action="store_true", help="JSON形式で出力")
    args = parser.parse_args()

    target_text = Path(args.target).read_text(encoding="utf-8")
    candidate_text = Path(args.candidate).read_text(encoding="utf-8")

    report = compute_report(target_text, candidate_text)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human(report)

    sys.exit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
