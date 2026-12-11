#!/usr/bin/env python3
"""Работа с таблицами через шлюз (gateway/Code.gs). Только стандартная библиотека Python 3.9+.

Команды (формат запросов — docs/gateway-api.md):
  ping                      связь, имя владельца ключа, адрес служебной таблицы
  check                     сверить листы и шапки с references/columns.md
  fix-headers               записать шапки в «Черновики» и «Реестр» или дописать недостающие столбцы
  export <папка прогона>    выгрузить основную таблицу и реестр в base.tsv, old.tsv, registry.tsv
  rows <лист> <строки>      прочитать строки целиком: rows base 265,270-272
  write-drafts <файл.json>  вставить строки под шапку «Черновиков»
  append-registry <файл.json>  дописать строки в конец «Реестра»

Адрес шлюза и личный ключ — в config/tables.local.yaml (gateway_url, key); можно задать и
переменными IDEA_GATEWAY_URL, IDEA_GATEWAY_KEY. Ключ нигде не печатается.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[1]
COLUMNS_MD = REPO / ".agents/skills/generate-ideas/references/columns.md"
DEFAULT_CONFIG = REPO / "config/tables.local.yaml"

BATCH = 50  # столько строк шлюз принимает за один запрос
TIMEOUT = 120
RETRY_DELAYS = (2, 5, 10)  # секунды между повторами при обрыве связи
MIN_KEY_LENGTH = 24

ALIASES = {"base": "База идей", "old": "Старая база идей", "registry": "Реестр"}
# что выгружает export: лист, столбцы (None — все), названия для заголовка, файл
EXPORT_PLAN = {
    "base": ("База идей", ["A", "K", "N", "P", "R", "T"],
             ["№", "Статус", "Причина остановки", "Название", "Решаемая проблематика", "ФЗ"], "base.tsv"),
    "old": ("Старая база идей", ["A", "G", "K", "E", "N", "P"],
            ["№", "Этап", "Причина остановки", "Название", "Решаемая проблематика", "ФЗ"], "old.tsv"),
    "registry": ("Реестр", None, None, "registry.tsv"),
}


class ToolError(Exception):
    """Понятная креатору ошибка: печатается без трассировки."""

    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


# ---------- настройки ----------

def parse_simple_yaml(text: str) -> dict:
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if value[:1] in ("'", '"'):
            end = value.find(value[0], 1)
            value = value[1:end] if end > 0 else value[1:]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        out[key.strip()] = value
    return out


def load_config(path=None) -> dict:
    cfg = {}
    path = Path(path or os.environ.get("IDEA_CONFIG") or DEFAULT_CONFIG)
    if path.exists():
        cfg = parse_simple_yaml(path.read_text(encoding="utf-8-sig"))
    url = os.environ.get("IDEA_GATEWAY_URL") or cfg.get("gateway_url", "")
    key = os.environ.get("IDEA_GATEWAY_KEY") or cfg.get("key", "")
    if not url and not path.exists():
        raise ToolError(f"Нет файла {path.name} с адресом шлюза и ключом. Разработчик должен скопировать "
                        "config/tables.example.yaml в config/tables.local.yaml и вписать gateway_url и key "
                        "(docs/gateway-setup.md, часть Б).", 2)
    if not url or url.startswith("<"):
        raise ToolError("В config/tables.local.yaml не заполнен gateway_url (адрес веб-приложения шлюза).", 2)
    if not key or key.startswith("<"):
        raise ToolError("В config/tables.local.yaml не заполнен key (личный ключ креатора).", 2)
    if len(key) < MIN_KEY_LENGTH:
        raise ToolError("Ключ в config/tables.local.yaml слишком короткий: проверьте, что скопирован целиком.", 2)
    check_url(url)
    return {"gateway_url": url, "key": key}


def check_url(url: str) -> None:
    u = urlparse(url)
    local = u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")
    google = (u.scheme == "https" and u.hostname == "script.google.com"
              and (u.path.startswith("/macros/s/") or u.path.startswith("/a/")))
    if not (local or google):
        raise ToolError("gateway_url должен быть адресом веб-приложения вида "
                        "https://script.google.com/macros/s/…/exec. Ключ на другие адреса не отправляется.", 2)


# ---------- обмен со шлюзом ----------

def call(cfg: dict, action: str, **params) -> dict:
    body = {"key": cfg["key"], "action": action, **params}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    last = None
    for attempt in range(len(RETRY_DELAYS) + 1):
        req = urllib.request.Request(cfg["gateway_url"], data=data, method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise ToolError(f"Шлюз ответил кодом {e.code}. Проверьте gateway_url и развёртывание.") from None
            last = f"код {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = str(getattr(e, "reason", e))
        else:
            return parse_response(raw)
        if attempt < len(RETRY_DELAYS):
            time.sleep(RETRY_DELAYS[attempt])
    raise ToolError(f"Нет связи со шлюзом ({last}). Проверьте интернет и повторите; "
                    "запись повторного запроса дубль не создаст.")


def parse_response(raw: str) -> dict:
    try:
        out = json.loads(raw)
    except ValueError:
        raise ToolError("Шлюз вернул не JSON. Скорее всего, в развёртывании скрипта не выбрано «Доступ: все», "
                        "адрес не от последнего развёртывания или Google вернул страницу ошибки (сбой, превышен лимит). "
                        "Проверьте gateway_url по docs/gateway-setup.md, часть А, шаг А6.") from None
    if not isinstance(out, dict) or not out.get("ok"):
        raise ToolError(str((out or {}).get("error") or "Шлюз вернул ошибку без пояснения."))
    return out


# ---------- шапки ----------

def section_columns(title: str) -> list:
    text = COLUMNS_MD.read_text(encoding="utf-8")
    part = text.split(f"## {title}", 1)[1].split("\n## ", 1)[0]
    return [m.group(2).strip() for m in re.finditer(r"^\| ([A-Z]{1,2}) \| ([^|]+) \|", part, re.M)]


def compare_header(actual: list, expected: list):
    """('ok',) | ('empty',) | ('tail', [недостающие]) | ('mismatch', номер, ожидали, стоит)."""
    cur = list(actual)
    while cur and cur[-1] == "":
        cur.pop()
    if not cur:
        return ("empty",)
    for i, name in enumerate(cur):
        if i >= len(expected) or name != expected[i]:
            return ("mismatch", i + 1, expected[i] if i < len(expected) else "—", name)
    if len(cur) < len(expected):
        return ("tail", expected[len(cur):])
    return ("ok",)


# ---------- команды ----------

def cmd_ping(cfg, args) -> int:
    r = call(cfg, "ping")
    print(f"Ключ принят. Кто запустил: {r['user']}")
    print(f"Версия шлюза: {r['version']}; московское время: {r['now_msk']}")
    if r.get("drafts_url"):
        print(f"Служебная таблица: {r['drafts_url']}")
    if r.get("registry_url"):
        print(f"Реестр (отдельная таблица): {r['registry_url']}")
    return 0


def cmd_check(cfg, args) -> int:
    rows = []
    r = call(cfg, "ping")
    rows.append(("Подключение к шлюзу", f"работает, ключ: {r['user']}", "—"))
    drafts, registry = section_columns("Черновики"), section_columns("Реестр")
    by = {s["sheet"]: s for s in call(cfg, "headers")["sheets"]}
    ok = True

    def add(name, good, result, todo="—"):
        nonlocal ok
        ok = ok and good
        rows.append((name, result, todo))

    for sheet in ("База идей", "Старая база идей"):
        s = by.get(sheet)
        if not s or not s["exists"]:
            add(f"Основная: «{sheet}»", False, "листа нет", "проверить, что роботу открыта нужная таблица")
        elif sheet == "База идей":
            got, want = s["header"][1:28], drafts[1:28]
            bad = next((i for i, w in enumerate(want) if i >= len(got) or got[i] != w), None)
            if bad is None:
                add("Основная: «База идей»", True, "столбцы B–AB совпадают")
            else:
                g = got[bad] if bad < len(got) else "—"
                add("Основная: «База идей»", False, f"столбец {bad + 2}: ожидалось «{want[bad]}», стоит «{g}»",
                    "сообщить разработчику")
        else:
            title = s["header"][4] if len(s["header"]) > 4 else ""
            if title == "Название":
                add("Основная: «Старая база идей»", True, "столбец E — «Название»")
            else:
                add("Основная: «Старая база идей»", False, f"в столбце E стоит «{title}», нужно «Название»", "сообщить разработчику")

    for sheet, expected in (("Черновики", drafts), ("Реестр", registry)):
        s = by.get(sheet)
        label = f"Служебная: «{sheet}»"
        if not s or not s["exists"]:
            add(label, False, "листа нет", "команда fix-headers создаст лист и запишет шапку")
            continue
        res = compare_header(s["header"], expected)
        if res[0] == "ok":
            add(label, True, "шапка совпадает")
        elif res[0] == "empty":
            add(label, False, "шапки нет", "fix-headers запишет шапку")
        elif res[0] == "tail":
            add(label, False, "не хватает столбцов: " + ", ".join(res[1]), "fix-headers допишет их")
        else:
            add(label, False, f"столбец {res[1]}: ожидалось «{res[2]}», стоит «{res[3]}»", "ничего не менять, сообщить разработчику")

    print("| Проверка | Итог | Что сделать |\n|---|---|---|")
    for a, b, c in rows:
        print(f"| {a} | {b} | {c} |")
    if r.get("drafts_url"):
        print(f"\nСлужебная таблица: {r['drafts_url']}")
    print("\nВсё готово." if ok else "\nНе готово: исправьте пункты выше.")
    return 0 if ok else 1


def cmd_fix_headers(cfg, args) -> int:
    for sheet, title in (("Черновики", "Черновики"), ("Реестр", "Реестр")):
        r = call(cfg, "write_headers", sheet=sheet, header=section_columns(title), request_id=uuid.uuid4().hex)
        if r["action"] == "same":
            print(f"«{sheet}»: шапка уже верная.")
        elif r["action"] == "written":
            print(f"«{sheet}»: записана шапка ({len(r['written'])} столбцов).")
        else:
            print(f"«{sheet}»: дописаны столбцы с {r['from_column']}-го: " + ", ".join(r["written"]))
    return 0


def tsv_cell(v) -> str:
    return re.sub(r"[\t\r\n]+", " ", str(v)).strip()


def cmd_export(cfg, args) -> int:
    out = Path(args.run_dir)
    out.mkdir(parents=True, exist_ok=True)
    for alias, (sheet, cols, names, fname) in EXPORT_PLAN.items():
        params = {"sheet": sheet}
        if cols:
            params["columns"] = cols
        r = call(cfg, "read", **params)
        names = names or section_columns("Реестр")
        lines = ["строка\t" + "\t".join(names)]
        for i, row in enumerate(r["rows"]):
            if any(str(c).strip() for c in row):
                lines.append(str(r["first_row"] + i) + "\t" + "\t".join(tsv_cell(c) for c in row))
        (out / fname).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"«{sheet}»: {len(lines) - 1} строк → {out / fname}")
    return 0


def parse_row_spec(spec: str) -> list:
    ranges = []
    for part in spec.split(","):
        m = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        if not m:
            raise ToolError(f"Не понял строки «{part}». Пример: 265,270-272.", 2)
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if a < 2 or b < a:
            raise ToolError(f"Строки считаются с 2 и по возрастанию: «{part}».", 2)
        ranges.append([a, b])
    return ranges


def cmd_rows(cfg, args) -> int:
    sheet = ALIASES.get(args.sheet)
    if not sheet:
        raise ToolError("Лист: base, old или registry.", 2)
    ranges = parse_row_spec(args.spec)
    names = next(s["header"] for s in call(cfg, "headers")["sheets"] if s["sheet"] == sheet)
    r = call(cfg, "read", sheet=sheet, row_ranges=ranges)
    for item in r["rows"]:
        print(f"== «{sheet}», строка {item['row']} ==")
        any_value = False
        for i, v in enumerate(item["values"]):
            if str(v).strip():
                any_value = True
                label = names[i] if i < len(names) and names[i] else f"столбец {i + 1}"
                print(f"{label}: {v}")
        if not any_value:
            print("(пусто)")
    return 0


def check_cell(value, row: int, col: int) -> None:
    if value is not None and not isinstance(value, (str, int, float, bool)):
        raise ToolError(f"Строка {row}, значение {col}: допустимы только текст, числа и пустые значения. Ничего не записано.", 2)


def load_rows(path: str, width: int) -> list:
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ToolError(f"Не прочитал файл со строками {path}: {e}", 2) from None
    if not isinstance(rows, list) or not rows:
        raise ToolError("В файле должен быть непустой список строк.", 2)
    for i, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != width:
            n = len(row) if isinstance(row, list) else "не список"
            raise ToolError(f"Строка {i}: нужно {width} значений, в файле {n}. Ничего не записано.", 2)
        for j, value in enumerate(row, 1):
            check_cell(value, i, j)
    return rows


def write_batches(cfg, path: str, sheet: str, action: str) -> int:
    header = section_columns(sheet)
    rows = load_rows(path, len(header))
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()[:40]
    batches = [(n, rows[start:start + BATCH]) for n, start in enumerate(range(0, len(rows), BATCH))]
    top = action == "write_drafts"
    if top:
        # каждый пакет вставляется под шапку, поэтому последний пакет шлём первым: итоговый порядок — как в файле
        batches.reverse()
    done, first_rows = 0, []
    for n, batch in batches:
        try:
            r = call(cfg, action, rows=batch, header=header, request_id=f"{digest}-{n}")
        except ToolError as e:
            where = f" Уже записано {done} из {len(rows)} строк." if done else " Ничего не записано."
            raise ToolError(f"{e}{where}") from None
        done += len(batch)
        first_rows.append((r["first_row"], r["count"], r.get("repeat", False)))
    repeat = all(x[2] for x in first_rows)
    note = (" Это повтор того же файла: строки уже были записаны в последние 6 часов, второй раз не добавлялись."
            if repeat else "")
    if top:
        print(f"Вставлено {done} строк под шапку «{sheet}» (порядок как в файле, свежие сверху).{note}")
    else:
        parts = [f"строки {a}–{a + c - 1}" for a, c, _ in first_rows]
        print(f"Записано {done} строк в «{sheet}»: " + ", ".join(parts) + f".{note}")
    return 0


def cmd_write_drafts(cfg, args) -> int:
    return write_batches(cfg, args.file, "Черновики", "write_drafts")


def cmd_append_registry(cfg, args) -> int:
    return write_batches(cfg, args.file, "Реестр", "append_registry")


# ---------- запуск ----------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tables.py", description="Работа с таблицами через шлюз.")
    p.add_argument("--config", help="путь к файлу настроек (по умолчанию config/tables.local.yaml)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("ping").set_defaults(fn=cmd_ping)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("fix-headers").set_defaults(fn=cmd_fix_headers)
    e = sub.add_parser("export")
    e.add_argument("run_dir")
    e.set_defaults(fn=cmd_export)
    r = sub.add_parser("rows")
    r.add_argument("sheet", help="base, old или registry")
    r.add_argument("spec", help="номера строк: 265,270-272")
    r.set_defaults(fn=cmd_rows)
    for name, fn in (("write-drafts", cmd_write_drafts), ("append-registry", cmd_append_registry)):
        w = sub.add_parser(name)
        w.add_argument("file", help="JSON-файл: список строк")
        w.set_defaults(fn=fn)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.fn(load_config(args.config), args)
    except ToolError as e:
        print(f"ОШИБКА: {e}")
        return e.code
    except Exception as e:  # непредвиденное — тоже по-русски и без трассировки
        print(f"ОШИБКА: непредвиденный сбой программы ({type(e).__name__}: {e}). Покажите это сообщение разработчику.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
