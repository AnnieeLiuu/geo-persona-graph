"""Parse raw AI Studio Playground captures into tidy CSV tables.

Input:  data/raw/{persona}_{group}_{qid}_r{run}.txt
        One GenerateContent response body per file (copied from DevTools ->
        Network). It is a JSON array of streamed chunks in positional
        (JSPB-style) form, not the named-field JSON of the public API.

Output (data/processed/):
  answers.csv   one row per run: answer text, counts, token usage
  queries.csv   sub-searches the model issued (webSearchQueries)
  sources.csv   cited sources (groundingChunks): domain + redirect URL
  supports.csv  answer segment -> source mapping (groundingSupports),
                with offsets converted from UTF-8 bytes to characters

Layout of the positional format (found by inspecting the captures):
  chunk          = data[0][i]
  candidate      = chunk[0][0]
  parts          = candidate[0][0]; part[1] = text, part[12] == 1 -> thought
  groundingMeta  = candidate[7] (final chunk only)
      [0][0] search-entry-point HTML
      [1]    chunks:   [[redirect_uri, domain], ...]
      [2]    supports: [[None, start_byte|None, end_byte, text], [chunk idx...]]
      [4]    webSearchQueries: [str, ...]
  usage          = chunk[2]; [0] prompt tokens, [2] total tokens
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r"^(?P<persona>[A-Za-z0-9]+)_(?P<group>[a-z]+)_(?P<qid>[A-Za-z0-9]+)_r(?P<run>\d+)$")


@dataclass
class Parsed:
    answer: str = ""
    thought_chars: int = 0
    queries: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)   # {domain, uri}
    supports: list[dict] = field(default_factory=list)  # {start, end, text, chunk_indices}
    prompt_tokens: int | None = None
    total_tokens: int | None = None
    warnings: list[str] = field(default_factory=list)


def _at(x, *path):
    """Safe positional lookup: returns None if any step is missing."""
    for i in path:
        if not isinstance(x, list) or i >= len(x):
            return None
        x = x[i]
    return x


def byte_to_char(text: str, byte_offset: int) -> int:
    """Convert a UTF-8 byte offset in `text` to a character offset."""
    return len(text.encode("utf-8")[:byte_offset].decode("utf-8", errors="ignore"))


def parse_response(data) -> Parsed:
    out = Parsed()
    chunks = _at(data, 0) or []
    gm = None
    for ch in chunks:
        cand = _at(ch, 0, 0)
        for part in _at(cand, 0, 0) or []:
            text = _at(part, 1)
            if not isinstance(text, str):
                continue
            if _at(part, 12) == 1:
                out.thought_chars += len(text)
            else:
                out.answer += text
        if isinstance(_at(cand, 7), list):
            gm = _at(cand, 7)
        usage = _at(ch, 2)
        if isinstance(usage, list):
            out.prompt_tokens = _at(usage, 0)
            out.total_tokens = _at(usage, 2)

    if gm is None:
        out.warnings.append("no groundingMetadata (search not triggered?)")
        return out

    out.queries = [q for q in (_at(gm, 4) or []) if isinstance(q, str)]
    for c in _at(gm, 1) or []:
        out.sources.append({"uri": _at(c, 0, 0), "domain": _at(c, 0, 1)})

    raw_bytes = out.answer.encode("utf-8")
    for seg, idx in _at(gm, 2) or []:
        sb = _at(seg, 1) or 0
        eb = _at(seg, 2)
        seg_text = _at(seg, 3) or ""
        if raw_bytes[sb:eb].decode("utf-8", errors="replace") != seg_text:
            out.warnings.append(f"support offset mismatch at bytes {sb}-{eb}")
        out.supports.append({
            "start": byte_to_char(out.answer, sb),
            "end": byte_to_char(out.answer, eb),
            "text": seg_text,
            "chunk_indices": list(idx or []),
        })
    return out


def load_questions() -> dict[str, str]:
    cfg = yaml.safe_load((ROOT / "config" / "questions.yaml").read_text(encoding="utf-8"))
    return {q["id"]: q["text"] for t in cfg["topics"] for q in t["questions"]}


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel shows 中文
        if not rows:
            return
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed")
    args = ap.parse_args(argv)

    questions = load_questions()
    answers, queries, sources, supports = [], [], [], []
    files = sorted(args.raw.glob("*.txt"))
    if not files:
        print(f"no .txt files in {args.raw}", file=sys.stderr)
        return 1

    for f in files:
        m = NAME_RE.match(f.stem)
        if not m:
            print(f"skip {f.name}: name doesn't match persona_group_qid_rN", file=sys.stderr)
            continue
        key = m.groupdict()
        key["run"] = int(key["run"])
        run_id = f.stem
        p = parse_response(json.loads(f.read_text(encoding="utf-8")))
        for w in p.warnings:
            print(f"WARN {f.name}: {w}", file=sys.stderr)

        answers.append({
            "run_id": run_id, **key,
            "question": questions.get(key["qid"], ""),
            "searched": bool(p.queries or p.sources),
            "n_queries": len(p.queries), "n_sources": len(p.sources),
            "n_domains": len({s["domain"] for s in p.sources}),
            "n_supports": len(p.supports),
            "prompt_tokens": p.prompt_tokens, "total_tokens": p.total_tokens,
            "answer_chars": len(p.answer), "thought_chars": p.thought_chars,
            "answer": p.answer,
        })
        queries += [{"run_id": run_id, **key, "query_idx": i, "query": q} for i, q in enumerate(p.queries)]
        sources += [{"run_id": run_id, **key, "chunk_idx": i, "domain": s["domain"], "uri": s["uri"]}
                    for i, s in enumerate(p.sources)]
        for i, s in enumerate(p.supports):
            doms = [p.sources[j]["domain"] for j in s["chunk_indices"] if j < len(p.sources)]
            supports.append({
                "run_id": run_id, **key, "support_idx": i,
                "start": s["start"], "end": s["end"],
                "chunk_indices": ";".join(map(str, s["chunk_indices"])),
                "domains": ";".join(doms), "text": s["text"],
            })

    for name, rows in [("answers", answers), ("queries", queries), ("sources", sources), ("supports", supports)]:
        write_csv(args.out / f"{name}.csv", rows)
        print(f"{name}.csv: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
