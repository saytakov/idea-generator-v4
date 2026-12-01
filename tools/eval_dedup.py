"""Замер проверки повторов на парах, размеченных аналитиками.

prepare: из выгрузки основной таблицы и пар (tools/analyst_refs.py pairs) делает
  part_NN.md — «База идей» частями без строк-черновиков, drafts.md — идеи-дубли как черновики,
  key.json — какие номера каждый черновик повторяет.
score: сверяет answers.json (ответы проверяющих, слитые по всем частям) с key.json.

    python tools/eval_dedup.py prepare --xlsx eval/data/main.xlsx --pairs eval/data/pairs.json --out eval/runs/<папка>
    python tools/eval_dedup.py score --run eval/runs/<папка>
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from tools.analyst_refs import load

# Замер считает, нашёл ли проверяющий пару, которую аналитики назвали дублем, — а аналитики считают дублем
# и тиражирование, и семейство. Поэтому набор шире правила отсева в прогоне (там отсеиваются только
# повтор, частный случай и «уже реализовано»), и это намеренно.
BLOCKING = {"повтор", "частный случай", "тиражирование", "семейство"}
PART_FIELDS = ("Название", "Описание", "Решаемая проблематика", "ФЗ", "Статус", "Причина остановки на текущем этапе")
DRAFT_FIELDS = ("Название", "Описание", "Решаемая проблематика", "ФЗ")


@dataclass
class Score:
    found_blocking: int
    found_any: int
    total: int
    control_flags: int


def _num(v) -> int | None:
    """Номер идеи «Базы идей»: «264», «264.0» (так его отдаёт выгрузка), «Б-264» (из указателя) → 264;
    «С-12» (другой лист), «паспорт 100» → None."""
    m = re.fullmatch(r"\s*(?:Б-)?(\d+)(?:\.0+)?\s*", str(v))
    return int(m.group(1)) if m else None


def _block(row: dict, fields: tuple[str, ...], limit: int = 1500) -> list[str]:
    out = []
    for f in fields:
        v = re.sub(r"\s+", " ", row.get(f, "")).strip()
        if v:
            out.append(f"- {f}: {v[:limit]}")
    return out


def prepare(xlsx: Path, pairs_path: Path, out: Path, part_rows: int = 100, seed: int = 7) -> None:
    rows = load(xlsx)
    by_number = {n: r for r in rows if (n := _num(r["№"])) is not None}
    pairs = {int(k): v for k, v in json.loads(pairs_path.read_text(encoding="utf-8")).items()}
    sources = set(pairs) & set(by_number)
    part_numbers = [n for n in by_number if n not in sources]
    available = set(part_numbers)

    out.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(part_numbers), part_rows):
        chunk = part_numbers[i:i + part_rows]
        lines = [f"# Часть {i // part_rows + 1}: строки основной таблицы", ""]
        for n in chunk:
            lines += [f"## № {n}", *_block(by_number[n], PART_FIELDS), ""]
        (out / f"part_{i // part_rows + 1:02d}.md").write_text("\n".join(lines), encoding="utf-8")

    drafts = [s for s in sorted(sources) if set(pairs[s]) & available]
    random.Random(seed).shuffle(drafts)
    key, lines = {}, ["# Черновики новых идей", ""]
    for i, s in enumerate(drafts, 1):
        lines += [f"## Ч{i}", *_block(by_number[s], DRAFT_FIELDS, limit=900), ""]
        key[f"Ч{i}"] = {"source": s, "targets": sorted(set(pairs[s]) & available)}
    (out / "drafts.md").write_text("\n".join(lines), encoding="utf-8")
    (out / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")


def score(key_path: Path, answers_path: Path) -> Score:
    key = json.loads(key_path.read_text(encoding="utf-8"))
    answers = json.loads(answers_path.read_text(encoding="utf-8"))
    blocking = any_ = flags = 0
    for draft, k in key.items():
        targets = set(k["targets"])
        got = answers.get(draft, [])
        named_any = {n for a in got if (n := _num(a.get("number"))) is not None}
        named_block = {n for a in got if a.get("class") in BLOCKING and (n := _num(a.get("number"))) is not None}
        any_ += bool(targets & named_any)
        blocking += bool(targets & named_block)
        flags += len(named_block - targets)
    return Score(blocking, any_, len(key), flags)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--xlsx", type=Path, required=True)
    p.add_argument("--pairs", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--part-rows", type=int, default=100)
    s = sub.add_parser("score")
    s.add_argument("--run", type=Path, required=True)
    a = ap.parse_args()
    if a.what == "prepare":
        prepare(a.xlsx, a.pairs, a.out, a.part_rows)
        parts = len(list(a.out.glob("part_*.md")))
        drafts = len(json.loads((a.out / "key.json").read_text(encoding="utf-8")))
        print(f"частей: {parts}, черновиков: {drafts} → {a.out}")
        return 0
    r = score(a.run / "key.json", a.run / "answers.json")
    share = r.found_blocking / r.total if r.total else 0
    print(f"Найдено как повтор: {r.found_blocking} из {r.total} ({share:.0%}); "
          f"увидено в любом классе: {r.found_any}; ложных повторов: {r.control_flags}")
    print("Планка 90 %:", "пройдена" if share >= 0.9 else "не пройдена")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
