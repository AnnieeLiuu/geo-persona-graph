"""Build graph data for the viz from data/processed/*.csv.

Writes viz/graph_data.js (window.GRAPH = {...}) so viz/index.html opens
straight from disk with no server.

Note: groundingMetadata does not say which sub-search found which source,
so there are no query -> domain edges. Queries hang off (group, question);
domains hang off (group, question) through citations.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"

# Labels for groups that are not personas in personas.yaml (P0 = neutral baseline).
EXTRA_LABELS = {"P0": "一般提問"}
GROUP_LABELS = {"baseline": "基準組", "explicit": "顯性組", "implicit": "隱性組"}


def read(name: str) -> list[dict]:
    with (PROC / f"{name}.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def jaccard(a: set, b: set) -> float | None:
    return len(a & b) / len(a | b) if a | b else None


def main() -> int:
    personas = yaml.safe_load((ROOT / "config" / "personas.yaml").read_text(encoding="utf-8"))["personas"]
    names = {p["id"]: p["name"] for p in personas} | EXTRA_LABELS
    answers, queries, sources, supports = (read(n) for n in ("answers", "queries", "sources", "supports"))

    # A "side" of the comparison = persona + group (e.g. P6/explicit).
    def side_id(r):
        return f'{r["persona"]}_{r["group"]}'

    sides = {}
    for r in answers:
        sid = side_id(r)
        sides.setdefault(sid, {
            "id": sid, "persona": r["persona"], "group": r["group"],
            "label": f'{names.get(r["persona"], r["persona"])}（{GROUP_LABELS.get(r["group"], r["group"])}）',
        })
    # Baseline first, then the rest in a stable order.
    side_order = sorted(sides, key=lambda s: (sides[s]["group"] != "baseline", s))

    questions = {}
    for r in answers:
        questions.setdefault(r["qid"], r["question"])

    # citations[side][qid][domain] = count
    cites = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in sources:
        cites[side_id(r)][r["qid"]][r["domain"]] += 1

    q_by = defaultdict(list)
    for r in queries:
        q_by[(side_id(r), r["qid"])].append(r["query"])

    # segments[side][qid][domain] -> list of cited answer segments
    segs = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in supports:
        for d in dict.fromkeys(filter(None, r["domains"].split(";"))):
            segs[side_id(r)][r["qid"]][d].append(r["text"])

    runs = []
    for r in answers:
        sid = side_id(r)
        runs.append({
            "side": sid, "qid": r["qid"], "run": int(r["run"]),
            "searched": r["searched"] == "True",
            "queries": q_by[(sid, r["qid"])],
            "citations": dict(cites[sid][r["qid"]]),
            "segments": {d: v for d, v in segs[sid][r["qid"]].items()},
        })

    # Per-question Jaccard between the first two sides (the pilot comparison).
    overlap = {}
    if len(side_order) >= 2:
        a, b = side_order[:2]
        for qid in sorted(questions):
            j = jaccard(set(cites[a][qid]), set(cites[b][qid]))
            overlap[qid] = None if j is None else round(j, 3)

    graph = {
        "sides": [sides[s] for s in side_order],
        "questions": [{"id": k, "text": v} for k, v in sorted(questions.items())],
        "runs": runs,
        "overlap": overlap,
    }
    out = ROOT / "viz" / "graph_data.js"
    out.parent.mkdir(exist_ok=True)
    out.write_text("window.GRAPH = " + json.dumps(graph, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}: {len(side_order)} sides, {len(questions)} questions, {len(runs)} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
