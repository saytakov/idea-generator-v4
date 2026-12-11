"""Проверки tools/tables.py: настройки, разбор ответов, а с node — вся связка с настоящим gateway/Code.gs на макете таблиц."""
import json
import shutil
import subprocess
import urllib.request

import pytest

from conftest import REPO
from tools import tables

NODE = shutil.which("node")
KEY = "a" * 40
needs_node = pytest.mark.skipif(NODE is None, reason="нет node — связку со шлюзом не проверить")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(tables, "RETRY_DELAYS", (0, 0, 0))


# ---------- настройки и разбор ----------

def test_parse_simple_yaml():
    t = tables.parse_simple_yaml('# коммент\ngateway_url: "https://script.google.com/macros/s/X/exec"  # хвост\nkey: abc # c\n\n')
    assert t == {"gateway_url": "https://script.google.com/macros/s/X/exec", "key": "abc"}


def cfg_file(tmp_path, url="https://script.google.com/macros/s/X/exec", key=KEY):
    p = tmp_path / "tables.local.yaml"
    p.write_text(f'gateway_url: "{url}"\nkey: "{key}"\n', encoding="utf-8")
    return p


def test_load_config_ok(tmp_path):
    assert tables.load_config(cfg_file(tmp_path))["key"] == KEY


@pytest.mark.parametrize("url,key,phrase", [
    ("<адрес>", KEY, "gateway_url"),
    ("https://script.google.com/macros/s/X/exec", "<ключ>", "key"),
    ("https://script.google.com/macros/s/X/exec", "коротко", "короткий"),
    ("https://evil.example/exec", KEY, "Ключ на другие адреса не отправляется"),
    ("http://script.google.com/macros/s/X/exec", KEY, "gateway_url"),
    ("https://script.google.com/other/path", KEY, "gateway_url"),
])
def test_load_config_rejects(tmp_path, url, key, phrase):
    with pytest.raises(tables.ToolError) as e:
        tables.load_config(cfg_file(tmp_path, url, key))
    assert phrase in str(e.value) and e.value.code == 2


def test_load_config_missing_file(tmp_path, monkeypatch):
    for v in ("IDEA_GATEWAY_URL", "IDEA_GATEWAY_KEY", "IDEA_CONFIG"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(tables.ToolError) as e:
        tables.load_config(tmp_path / "нет.yaml")
    assert "tables.example.yaml" in str(e.value)


def test_load_config_env_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEA_GATEWAY_KEY", "k" * 30)
    assert tables.load_config(cfg_file(tmp_path))["key"] == "k" * 30


def test_parse_response_not_json():
    with pytest.raises(tables.ToolError) as e:
        tables.parse_response("<html>Войдите в аккаунт</html>")
    assert "не JSON" in str(e.value)


def test_parse_response_error_text():
    with pytest.raises(tables.ToolError) as e:
        tables.parse_response('{"ok": false, "error": "Ключ не подошёл."}')
    assert str(e.value) == "Ключ не подошёл."


def test_config_with_bom(tmp_path):
    p = tmp_path / "tables.local.yaml"
    p.write_bytes(("\ufeff" + f'gateway_url: "https://script.google.com/macros/s/X/exec"\nkey: "{KEY}"\n').encode("utf-8"))
    assert tables.load_config(p)["key"] == KEY


def test_load_rows_rejects_bad_cell_types(tmp_path):
    f = tmp_path / "r.json"
    f.write_text(json.dumps([[""] * 7 + [{"x": 1}]]), encoding="utf-8")
    with pytest.raises(tables.ToolError) as e:
        tables.load_rows(str(f), 8)
    assert "Строка 1, значение 8" in str(e.value)


def test_unexpected_error_is_russian(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tables, "load_config", lambda p=None: {"gateway_url": "http://127.0.0.1:1/x", "key": KEY})
    monkeypatch.setattr(tables, "cmd_ping", lambda cfg, args: 1 / 0)
    tables.build_parser()
    code = tables.main(["ping"])
    out = capsys.readouterr().out
    assert code == 1 and "непредвиденный сбой" in out and "Traceback" not in out


def test_compare_header():
    exp = ["a", "b", "c"]
    assert tables.compare_header(["a", "b", "c", ""], exp) == ("ok",)
    assert tables.compare_header(["", ""], exp) == ("empty",)
    assert tables.compare_header(["a", "b"], exp) == ("tail", ["c"])
    assert tables.compare_header(["a", "x"], exp) == ("mismatch", 2, "b", "x")


def test_parse_row_spec():
    assert tables.parse_row_spec("265, 270-272") == [[265, 265], [270, 272]]
    for bad in ("1", "5-3", "ab", ""):
        with pytest.raises(tables.ToolError):
            tables.parse_row_spec(bad)


def test_columns_md_sizes():
    assert len(tables.section_columns("Черновики")) == 42
    assert len(tables.section_columns("Реестр")) == 8


# ---------- связка со шлюзом ----------

class Gateway:
    def __init__(self, proc, port, tmp_path):
        self.proc, self.port = proc, port
        self.config = tmp_path / "tables.local.yaml"
        self.config.write_text(f'gateway_url: "http://127.0.0.1:{port}/macros/s/test/exec"\nkey: "{KEY}"\n', encoding="utf-8")

    def run(self, capsys, *argv):
        capsys.readouterr()
        code = tables.main(["--config", str(self.config), *argv])
        return code, capsys.readouterr().out

    def state(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/__state") as r:
            return json.loads(r.read().decode("utf-8"))

    def fail_next(self, n):
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/__fail?n={n}", method="POST", data=b""))


def seed(**extra):
    drafts, registry = tables.section_columns("Черновики"), tables.section_columns("Реестр")
    old = [f"с{i}" for i in range(22)]
    old[4] = "Название"
    base_row = lambda n, title, status="идея": [str(n)] + [""] * 9 + [status] + [""] * 2 + ["причина"] + [""] + [title] + [""] + ["проблема\tс табуляцией"] + [""] + ["ФЗ"] + [""] * 8
    data = {
        "headers": {"base": ["nlfv d ["] + drafts[1:28], "old": old, "drafts": drafts, "reg": registry},
        "baseRows": [base_row(1, "Первая идея"), [""] * 28, base_row(3, "Третья идея")],
        "oldRows": [["7"] + [""] * 3 + ["Старая идея"] + [""] * 17],
    }
    data.update(extra)
    return data


@pytest.fixture
def gateway(tmp_path):
    started = []

    def start(**extra):
        sp = tmp_path / "seed.json"
        sp.write_text(json.dumps(seed(**extra), ensure_ascii=False), encoding="utf-8")
        proc = subprocess.Popen([NODE, str(REPO / "tests/gateway_server.js"), str(sp)], stdout=subprocess.PIPE, text=True, encoding="utf-8")
        started.append(proc)
        port = int(proc.stdout.readline())
        return Gateway(proc, port, tmp_path)

    yield start
    for p in started:
        p.terminate()
        p.wait(timeout=10)


def row42(title, number="И-1"):
    r = [""] * 42
    r[15], r[29] = title, number
    return r


@needs_node
def test_ping_hides_key(gateway, capsys):
    gw = gateway()
    code, out = gw.run(capsys, "ping")
    assert code == 0 and "Кто запустил: Анна" in out and "/id-drafts/edit" in out
    assert KEY not in out


@needs_node
def test_check_ok_then_problems(gateway, capsys):
    gw = gateway()
    code, out = gw.run(capsys, "check")
    assert code == 0 and "Всё готово." in out and "столбцы B–AB совпадают" in out

    gw = gateway(emptyService=True)
    code, out = gw.run(capsys, "check")
    assert code == 1 and "шапки нет" in out and "Не готово" in out
    code, out = gw.run(capsys, "fix-headers")
    assert code == 0 and "записана шапка (42 столбцов)" in out and "записана шапка (8 столбцов)" in out
    code, out = gw.run(capsys, "check")
    assert code == 0, out
    code, out = gw.run(capsys, "fix-headers")
    assert "уже верная" in out


@needs_node
def test_check_missing_tail_and_fix(gateway, capsys):
    gw = gateway(partialDrafts=41)
    code, out = gw.run(capsys, "check")
    assert code == 1 and "не хватает столбцов: Направление" in out
    code, out = gw.run(capsys, "fix-headers")
    assert "дописаны столбцы с 42-го: Направление" in out
    assert gw.run(capsys, "check")[0] == 0


@needs_node
def test_check_reports_wrong_main_header(gateway, capsys):
    s = seed()
    s["headers"]["base"][5] = "Другое"
    gw = gateway(headers=s["headers"])
    code, out = gw.run(capsys, "check")
    assert code == 1 and "ожидалось «Отсев по предварительной оценке»" in out and "«Другое»" in out


@needs_node
def test_export_files(gateway, capsys, tmp_path):
    gw = gateway()
    run = tmp_path / "runs" / "1"
    code, out = gw.run(capsys, "export", str(run))
    assert code == 0 and "«База идей»: 2 строк" in out
    base = (run / "base.tsv").read_text(encoding="utf-8").splitlines()
    assert base[0].split("\t") == ["строка", "№", "Статус", "Причина остановки", "Название", "Решаемая проблематика", "ФЗ"]
    # строка 3 пустая и пропущена, но номера сохраняются: данные в строках 2 и 4
    assert [l.split("\t")[0] for l in base[1:]] == ["2", "4"]
    assert base[1].split("\t")[4] == "Первая идея"
    assert "проблема с табуляцией" in base[1]
    old = (run / "old.tsv").read_text(encoding="utf-8")
    assert "Старая идея" in old
    assert (run / "registry.tsv").read_text(encoding="utf-8").startswith("строка\t")


@needs_node
def test_rows_full(gateway, capsys):
    gw = gateway()
    code, out = gw.run(capsys, "rows", "base", "2,4")
    assert code == 0 and "== «База идей», строка 2 ==" in out
    assert "Название: Первая идея" in out and "Название: Третья идея" in out  # подписи берутся из шапки листа
    assert "Статус: идея" in out
    code, out = gw.run(capsys, "rows", "old", "2")
    assert "Старая идея" in out
    assert gw.run(capsys, "rows", "nope", "2")[0] == 2


@needs_node
def test_write_drafts_and_repeat(gateway, capsys, tmp_path):
    gw = gateway()
    f = tmp_path / "d.json"
    f.write_text(json.dumps([row42("Ч1"), row42("Ч2")], ensure_ascii=False), encoding="utf-8")
    code, out = gw.run(capsys, "write-drafts", str(f))
    assert code == 0 and "Вставлено 2 строк под шапку «Черновики»" in out
    grid = gw.state()["DRAFTS/Черновики"]
    assert [grid[1][15], grid[2][15]] == ["Ч1", "Ч2"]
    code, out = gw.run(capsys, "write-drafts", str(f))
    assert "повтор того же файла" in out
    assert len(gw.state()["DRAFTS/Черновики"]) == 3
    journal = gw.state()["DRAFTS/Журнал"]
    assert journal[1][1] == "Анна"


@needs_node
def test_write_drafts_many_rows_in_batches(gateway, capsys, tmp_path):
    gw = gateway()
    f = tmp_path / "d.json"
    f.write_text(json.dumps([row42(f"Ч{i}") for i in range(120)], ensure_ascii=False), encoding="utf-8")
    code, out = gw.run(capsys, "write-drafts", str(f))
    assert code == 0 and "Вставлено 120 строк" in out
    grid = gw.state()["DRAFTS/Черновики"]
    assert len(grid) == 121
    # порядок под шапкой — как в файле, хотя пакеты вставлялись по очереди (последний первым)
    assert [r[15] for r in grid[1:]] == [f"Ч{i}" for i in range(120)]


@needs_node
def test_write_rejects_wrong_width_and_header(gateway, capsys, tmp_path):
    gw = gateway()
    f = tmp_path / "d.json"
    f.write_text(json.dumps([row42("Ч1"), ["мало"]]), encoding="utf-8")
    code, out = gw.run(capsys, "write-drafts", str(f))
    assert code == 2 and "Строка 2: нужно 42 значений" in out
    assert len(gw.state()["DRAFTS/Черновики"]) == 1

    gw = gateway(partialDrafts=41)
    f.write_text(json.dumps([row42("Ч1")]), encoding="utf-8")
    code, out = gw.run(capsys, "write-drafts", str(f))
    assert code == 1 and "Шапка листа «Черновики» не совпала" in out
    assert len(gw.state()["DRAFTS/Черновики"]) == 1


@needs_node
def test_append_registry(gateway, capsys, tmp_path):
    gw = gateway()
    f = tmp_path / "r.json"
    f.write_text(json.dumps([[f"И-{i}", "01.12.2026 10:00", "Орган", "внутренний", f"Идея {i}", "суть", "нет", "ДЖКХ"] for i in range(3)], ensure_ascii=False), encoding="utf-8")
    code, out = gw.run(capsys, "append-registry", str(f))
    assert code == 0 and "строки 2–4" in out
    assert len(gw.state()["DRAFTS/Реестр"]) == 4


@needs_node
def test_retry_on_server_errors(gateway, capsys):
    gw = gateway()
    gw.fail_next(2)
    code, out = gw.run(capsys, "ping")
    assert code == 0 and "Кто запустил" in out


@needs_node
def test_gives_up_after_retries(gateway, capsys):
    gw = gateway()
    gw.fail_next(10)
    code, out = gw.run(capsys, "ping")
    assert code == 1 and "Нет связи со шлюзом" in out


@needs_node
def test_wrong_key_message_without_key(gateway, capsys):
    gw = gateway()
    bad = "z" * 40
    gw.config.write_text(gw.config.read_text(encoding="utf-8").replace(KEY, bad), encoding="utf-8")
    code, out = gw.run(capsys, "ping")
    assert code == 1 and "Ключ не подошёл" in out and bad not in out


@needs_node
def test_wrong_path_is_clear_error(gateway, capsys):
    gw = gateway()
    gw.config.write_text(gw.config.read_text(encoding="utf-8").replace("/macros/s/test/exec", "/macros/s/other/exec"), encoding="utf-8")
    code, out = gw.run(capsys, "ping")
    assert code == 1 and "404" in out


@needs_node
def test_main_table_untouched_by_all_commands(gateway, capsys, tmp_path):
    gw = gateway(emptyService=True)
    before = {k: v for k, v in gw.state().items() if k.startswith("MAIN/")}
    f = tmp_path / "d.json"
    f.write_text(json.dumps([row42("Ч1")]), encoding="utf-8")
    gw.run(capsys, "fix-headers")
    gw.run(capsys, "export", str(tmp_path / "run"))
    gw.run(capsys, "write-drafts", str(f))
    gw.run(capsys, "rows", "base", "2")
    after = {k: v for k, v in gw.state().items() if k.startswith("MAIN/")}
    assert before == after


def test_gateway_unit_tests_pass():
    if NODE is None:
        pytest.skip("нет node")
    r = subprocess.run([NODE, str(REPO / "tests/gateway_test.js")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr + r.stdout
