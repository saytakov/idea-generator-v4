import json
import re

from tools.analyst_refs import load, pairs
from tools.eval_dedup import prepare, score

KEY = {"Ч1": {"source": 310, "targets": [264]},
       "Ч2": {"source": 248, "targets": [90]},
       "Ч3": {"source": 543, "targets": [540]}}


def write(tmp_path, key, answers):
    (tmp_path / "key.json").write_text(json.dumps(key, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "answers.json").write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8")
    return tmp_path / "key.json", tmp_path / "answers.json"


def test_score_counts_blocking(tmp_path):
    key, ans = write(tmp_path, KEY, {
        "Ч1": [{"number": "264", "class": "повтор", "why": ""}],
        "Ч2": [{"number": "90", "class": "тиражирование", "why": ""}],
        "Ч3": [],
    })
    s = score(key, ans)
    assert (s.found_blocking, s.found_any, s.total) == (2, 2, 3)


def test_alternative_not_blocking(tmp_path):
    key, ans = write(tmp_path, KEY, {"Ч1": [{"number": "264", "class": "альтернатива", "why": ""}]})
    s = score(key, ans)
    assert s.found_blocking == 0 and s.found_any == 1


def test_wrong_number_is_control_flag(tmp_path):
    key, ans = write(tmp_path, KEY, {"Ч1": [{"number": "7", "class": "повтор", "why": ""}]})
    s = score(key, ans)
    assert s.found_blocking == 0 and s.control_flags == 1


def test_family_answer_is_not_a_number(tmp_path):
    key, ans = write(tmp_path, KEY, {"Ч2": [{"number": "паспорт 100", "class": "семейство", "why": ""}]})
    assert score(key, ans).found_blocking == 0


def test_index_numbers_are_understood(tmp_path):
    # проверяющий берёт номера из указателя: «Б-264» — «База идей», «С-12» — «Старая база идей»
    key, ans = write(tmp_path, KEY, {
        "Ч1": [{"number": "Б-264", "class": "повтор", "why": ""}],
        "Ч2": [{"number": "С-90", "class": "повтор", "why": ""}],
    })
    s = score(key, ans)
    assert (s.found_blocking, s.found_any) == (1, 1)


def test_prepare_removes_draft_rows(tmp_path, xlsx):
    p = tmp_path / "pairs.json"
    p.write_text(json.dumps({str(k): v for k, v in pairs(load(xlsx)).items()}), encoding="utf-8")
    out = tmp_path / "run"
    prepare(xlsx, p, out)
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    sources = {v["source"] for v in key.values()}
    in_parts = set()
    for part in out.glob("part_*.md"):
        in_parts |= {int(n) for n in re.findall(r"^## № (\d+)$", part.read_text(encoding="utf-8"), re.M)}
    assert not sources & in_parts
    assert all(set(v["targets"]) <= in_parts for v in key.values())
    assert len(key) >= 45


def test_prepare_parts_have_100_rows(tmp_path, xlsx):
    p = tmp_path / "pairs.json"
    p.write_text(json.dumps({str(k): v for k, v in pairs(load(xlsx)).items()}), encoding="utf-8")
    prepare(xlsx, p, tmp_path / "run", part_rows=100)
    first = (tmp_path / "run" / "part_01.md").read_text(encoding="utf-8")
    assert len(re.findall(r"^## № ", first, re.M)) == 100
