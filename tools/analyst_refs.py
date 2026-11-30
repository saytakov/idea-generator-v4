"""Что аналитики считали дублями: ссылки в комментариях основной таблицы.

- `families` — «семейства решений»: паспорта, на которые аналитики чаще всего ссылаются как
  на дубль. Их получают исследователи (обходить) и проверяющие (сверять). Пишется в data/families.md.
- `pairs` — пары «идея-дубль → идеи, которые она повторяет» для замера проверки повторов.
  Пишется в eval/data/pairs.json (не в git).

Запуск разработчиком:
    python tools/analyst_refs.py families --xlsx eval/data/main.xlsx --out data/families.md
    python tools/analyst_refs.py pairs --xlsx eval/data/main.xlsx --out eval/data/pairs.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

SHEET = "База идей"
DUP_REASON = "Дублирует"
DUP_STATUS = "Объединена с другой идеей"
NUMBER = re.compile(r"(?<![\d.,/\-v])(\d{2,3})(?![\d]|[.,]\d)(?!\s*(?:%|тыс|млн|млрд|руб|₽|год|лет|шт|км|кв))")
IDEA_BEFORE = re.compile(r"(?:иде[яиейю]\w*|строк\w*|№)\s*\(?\s*(?:см\.\s*)?№?\s*$", re.I)
IDEA_AFTER = re.compile(r"^\s*иде", re.I)
PASSPORT_CONTEXT = re.compile(r"паспорт|дубл|скоринг|аналог|частн\w* (?:случа|решени)", re.I)
NAME = re.compile(r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)? [А-ЯЁ]\. ?[А-ЯЁ]\.")
LINK = re.compile(r"https?://\S+")


@dataclass
class Refs:
    passports: list[int] = field(default_factory=list)
    ideas: list[int] = field(default_factory=list)


@dataclass
class Family:
    passport: int
    title: str
    gist: str
    refs: int


def extract_refs(text: str) -> Refs:
    """Номера паспортов и идей, на которые ссылается комментарий."""
    out = Refs()
    has_passport_words = bool(PASSPORT_CONTEXT.search(text))
    for m in NUMBER.finditer(text):
        n = int(m.group(1))
        before = text[max(0, m.start() - 25):m.start()]
        after = text[m.end():m.end() + 10]
        near_passport = "паспорт" in before[-15:].lower()
        if (IDEA_BEFORE.search(before) and not near_passport) or IDEA_AFTER.search(after):
            if n not in out.ideas:
                out.ideas.append(n)
        elif has_passport_words and n not in out.passports:
            out.passports.append(n)
    return out


def load(xlsx: Path) -> list[dict]:
    """Строки «Базы идей» с названием; первый столбец всегда «№»."""
    ws = openpyxl.load_workbook(xlsx, data_only=True)[SHEET]
    rows = list(ws.iter_rows(values_only=True))
    head = ["№"] + [str(h or "").strip() for h in rows[0][1:]]
    out = []
    for r in rows[1:]:
        d = {h: ("" if v is None else str(v).strip()) for h, v in zip(head, r) if h}
        if d.get("Название"):
            out.append(d)
    return out


def _int(v: str) -> int | None:
    try:
        return int(float(v))
    except ValueError:
        return None


def _is_dup(row: dict) -> bool:
    return DUP_REASON in row.get("Причина остановки на текущем этапе", "") or row.get("Статус") == DUP_STATUS


def pairs(rows: list[dict]) -> dict[int, list[int]]:
    by_number = {n: r for r in rows if (n := _int(r["№"])) is not None}
    by_passport: dict[int, list[int]] = {}
    for n, r in by_number.items():
        p = _int(r.get("№ паспорта (если есть)", ""))
        if p is not None:
            by_passport.setdefault(p, []).append(n)
    out = {}
    for n, r in by_number.items():
        if not _is_dup(r):
            continue
        refs = extract_refs(r.get("Комментарий", ""))
        targets = [i for i in refs.ideas if i in by_number]
        targets += [i for p in refs.passports for i in by_passport.get(p, [])]
        targets = sorted(set(targets) - {n})
        if targets:
            out[n] = targets
    return out


def _clean(text: str, limit: int) -> str:
    t = LINK.sub("", NAME.sub("", text))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def families(rows: list[dict], min_refs: int = 2) -> list[Family]:
    counts = Counter(p for r in rows if _is_dup(r) for p in extract_refs(r.get("Комментарий", "")).passports)
    by_passport = {}
    for r in rows:
        p = _int(r.get("№ паспорта (если есть)", ""))
        if p is not None and p not in by_passport:
            by_passport[p] = r
    out = [Family(p, _clean(by_passport[p]["Название"], 120), _clean(by_passport[p].get("Описание", ""), 200), c)
           for p, c in counts.items() if c >= min_refs and p in by_passport]
    return sorted(out, key=lambda f: (-f.refs, f.passport))


def render(fams: list[Family]) -> str:
    lines = [
        "# Семейства решений",
        "",
        "Паспорта, на которые аналитики чаще всего ссылались, когда отсеивали идею как дубль. "
        "Сделано tools/analyst_refs.py из комментариев основной таблицы.",
        "",
        "Как пользоваться: новая идея, которая по сути — ещё одно решение из такого семейства "
        "(для любого органа), считается повтором. Исследователь такие темы обходит, проверяющий "
        "сверяет с ними каждый черновик.",
        "",
        "| Паспорт | Решение | Суть | Раз назван дублем |",
        "|---|---|---|---|",
    ]
    for f in fams:
        lines.append(f"| {f.passport:03d} | {f.title} | {f.gist or '—'} | {f.refs} |".replace("\n", " "))
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["families", "pairs"])
    ap.add_argument("--xlsx", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rows = load(a.xlsx)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.what == "families":
        fams = families(rows)
        a.out.write_text(render(fams), encoding="utf-8")
        print(f"семейств: {len(fams)} → {a.out}")
    else:
        p = pairs(rows)
        a.out.write_text(json.dumps({str(k): v for k, v in p.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"пар: {len(p)} → {a.out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
