"""Сборка справочника органов: data/organs.yaml и data/organs/<код>.md.

Источники: файл «ОИВ-Продукты.xlsx» (какой орган курирует какой продукт ДИТ) и профили
органов из первой версии (функции из положений). Запуск разработчиком:

    python tools/build_organs.py --products <ОИВ-Продукты.xlsx> --v1 <idea-agent/data>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import openpyxl
import yaml

REPO = Path(__file__).resolve().parents[1]
PARTIAL_MARK = "(частично)"
LEGAL_DRAFTS = "подготовка проектов правовых актов"
MAYOR_OFFICE = "Аппарат Мэра и Правительства Москвы"

# Как органы записаны в столбце «ФЗ» основной таблицы и в разговоре.
ALIASES: dict[str, list[str]] = {
    "ОАТИ": ["ОАТИ"],
    "ДЖКХ": ["ЖКХ", "Департамент ЖКХ"],
    "ДЗМ": ["ДепЗдрав", "Депздрав", "Департамент здравоохранения"],
    "ДЕПТРАНС": ["ДепТранс", "Дептранс", "Департамент транспорта"],
    "ГГИ": ["ГИН", "Госинспекция по недвижимости"],
    "ДСЗН": ["ДТСЗН", "Соцзащита"],
    "ДЕПКУЛЬТ": ["Депкульт", "ДКгМ", "Департамент культуры"],
    "ДОНМ": ["Депобр", "Департамент образования"],
    "MOSKOMSPORT": ["Москомспорт", "Департамент спорта"],
    "MOSKOMVET": ["Комитет ветеринарии", "Мосветкомитет"],
    "GLAVKONTROL": ["Главконтроль"],
    "ДПИООС": ["ДПиООС", "Депприроды", "ДИПИОС"],
    "STROINADZOR": ["Мосгосстройнадзор", "Стройнадзор"],
    "МЖИ": ["Мосжилинспекция", "ГЖИ"],
    "ГОЧСИПБ": ["ДГОЧСиПБ", "ГОЧСиПБ"],
    "ЗАГС": ["Управление ЗАГС"],
    "ДЭПР": ["ДЭПиР"],
    "ДЕПФИН": ["Депфин", "Департамент финансов"],
    "ДТУ": ["ДТиУ"],
    "ДПИР": ["ДПиИР"],
    "ДКН": ["Мосгорнаследие"],
    "КОС": ["Комитет общественных связей"],
    "ТУРИЗМ": ["Комтуризм", "Мостуризм"],
    "МКЭ": ["Москомэкспертиза"],
    "МОСАРХИВ": ["Главархив"],
    "TENDER": ["Тендерный комитет"],
    "ДНПИМС": ["ДНПиМС"],
    "DSTI": ["ДСТИИ"],
    "АППАРАТ": ["Аппарат Мэра"],
}


def norm(text: str) -> str:
    t = text.lower().replace("ё", "е")
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def typical_items(funcs: dict[str, list[str]], min_organs: int = 5) -> set[str]:
    """Пункты положений, одинаковые у многих органов: они ничего не говорят о конкретном органе."""
    counts = Counter(n for items in funcs.values() for n in {norm(i) for i in items})
    return {n for n, c in counts.items() if c >= min_organs}


def clean_functions(items: list[str], typical: set[str]) -> list[str]:
    out, seen = [], set()
    for item in items:
        n = norm(item)
        if n in typical or LEGAL_DRAFTS in n or n in seen:
            continue
        seen.add(n)
        out.append(item.strip())
    return out


def load_products(xlsx: Path) -> list[dict]:
    ws = openpyxl.load_workbook(xlsx, data_only=True).worksheets[0]
    out = []
    for name, product, *_ in ws.iter_rows(min_row=2, values_only=True):
        if not name:
            continue
        product = (product or "").strip()
        partial = PARTIAL_MARK in product
        out.append({"name": str(name).strip(),
                    "product": product.replace(PARTIAL_MARK, "").strip() or None,
                    "partial": partial})
    return out


def load_v1(v1: Path) -> dict[str, tuple[str, list[str]]]:
    structures = json.loads((v1 / "structures.json").read_text(encoding="utf-8"))
    out = {}
    for s in structures:
        files = sorted((v1 / "profiles" / s["code"]).glob("v*.items.json"),
                       key=lambda p: int(re.search(r"v(\d+)", p.name).group(1)))
        items = json.loads(files[-1].read_text(encoding="utf-8")) if files else []
        texts = [i["text"] for i in items if i.get("kind") == "function"]
        out[norm(s["name"])] = (s["code"], texts)
    return out


def organ_md(o: dict, functions: list[str]) -> str:
    lines = [f"# {o['name']}", ""]
    if o["product"]:
        part = " (частично)" if o["partial"] else ""
        lines.append(f"Продукт ДИТ: {o['product']}{part}.")
    else:
        lines.append("Продукта ДИТ нет.")
    if o["aliases"]:
        lines.append(f"Как ещё называют: {', '.join(o['aliases'])}.")
    lines += ["", "## Функции из положения", ""]
    lines += [f"- {f}" for f in functions]
    return "\n".join(lines) + "\n"


def build(xlsx: Path, v1: Path, out: Path = REPO / "data") -> list[dict]:
    products = load_products(xlsx)
    v1map = load_v1(v1)
    typical = typical_items({code: texts for code, texts in v1map.values()})
    (out / "organs").mkdir(parents=True, exist_ok=True)
    organs = []
    for p in products:
        code, texts = v1map.get(norm(p["name"]), ("АППАРАТ" if p["name"] == MAYOR_OFFICE else None, []))
        if code is None:
            raise ValueError(f"нет кода для органа: {p['name']}")
        o = {"code": code, "name": p["name"], "product": p["product"], "partial": p["partial"],
             "aliases": ALIASES.get(code, []), "functions": None}
        funcs = clean_functions(texts, typical)
        if funcs:
            rel = f"data/organs/{code}.md"
            (out.parent / rel).write_text(organ_md(o, funcs), encoding="utf-8")
            o["functions"] = rel
        organs.append(o)
    header = ("# Органы власти для идей. Сделано tools/build_organs.py из «ОИВ-Продукты» и профилей v1.\n"
              "# functions: null — функций из положения нет, исследователь ищет их сам.\n")
    (out / "organs.yaml").write_text(header + yaml.safe_dump(organs, allow_unicode=True, sort_keys=False),
                                     encoding="utf-8")
    return organs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=Path, required=True)
    ap.add_argument("--v1", type=Path, required=True)
    a = ap.parse_args()
    organs = build(a.products, a.v1)
    empty = [o["name"] for o in organs if not o["functions"]]
    print(f"органов: {len(organs)}, с продуктом: {sum(bool(o['product']) for o in organs)}")
    print("без функций:", "; ".join(empty) or "нет")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
