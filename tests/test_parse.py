"""Tests for src/parse.py using a tiny synthetic capture (raw data is gitignored)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from parse import byte_to_char, parse_response  # noqa: E402


def _chunk(parts, gm=None, usage=None):
    cand = [[parts, "model"], 1, None, None, None, None, None, gm]
    return [[cand], None, usage]


def _part(text, thought=False):
    p = [None, text] + [None] * 10
    if thought:
        p.append(1)
    return p


ANSWER_1 = "開架洗面乳"          # 5 chars, 15 bytes
ANSWER_2 = "推薦 A 款。"          # second streamed piece


def _capture():
    gm = [
        ["<style>...</style>"],
        [[["https://redirect/1", "dcard.tw"]], [["https://redirect/2", "cosme.net.tw"]]],
        [
            [[None, None, 15, ANSWER_1], [0]],                     # start None == 0
            [[None, 15, 15 + len(ANSWER_2.encode()), ANSWER_2], [0, 1]],
        ],
        None,
        ["開架 洗面乳 推薦", "洗面乳 Dcard"],
    ]
    return [[
        _chunk([_part("thinking...", thought=True)]),
        _chunk([_part(ANSWER_1)]),
        _chunk([_part(ANSWER_2)]),
        _chunk([_part("")], gm=gm, usage=[60, None, 300]),
    ]]


def test_byte_to_char():
    assert byte_to_char("開架A", 6) == 2
    assert byte_to_char("開架A", 7) == 3


def test_parse_response_extracts_everything():
    p = parse_response(_capture())
    assert p.answer == ANSWER_1 + ANSWER_2
    assert p.thought_chars == len("thinking...")
    assert p.queries == ["開架 洗面乳 推薦", "洗面乳 Dcard"]
    assert [s["domain"] for s in p.sources] == ["dcard.tw", "cosme.net.tw"]
    assert p.supports[0] == {"start": 0, "end": 5, "text": ANSWER_1, "chunk_indices": [0]}
    s1 = p.supports[1]
    assert p.answer[s1["start"]:s1["end"]] == ANSWER_2
    assert s1["chunk_indices"] == [0, 1]
    assert (p.prompt_tokens, p.total_tokens) == (60, 300)
    assert p.warnings == []


def test_no_grounding_is_flagged_not_crashing():
    p = parse_response([[_chunk([_part("沒有搜尋的回答")])]])
    assert p.answer == "沒有搜尋的回答"
    assert p.sources == [] and p.queries == []
    assert any("groundingMetadata" in w for w in p.warnings)
