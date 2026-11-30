import yaml

from conftest import REPO
from tools.build_organs import clean_functions, norm, typical_items


def organs() -> list[dict]:
    return yaml.safe_load((REPO / "data/organs.yaml").read_text(encoding="utf-8"))


def alias_map() -> dict[str, str]:
    m = {}
    for o in organs():
        for a in [o["code"], *o["aliases"]]:
            m[a] = o["code"]
    return m


def functions(code: str) -> list[str]:
    o = next(o for o in organs() if o["code"] == code)
    text = (REPO / o["functions"]).read_text(encoding="utf-8")
    return [line[2:] for line in text.splitlines() if line.startswith("- ")]


def test_43_organs():
    assert len(organs()) == 43


def test_product_counts():
    assert sum(bool(o["product"]) for o in organs()) == 24
    assert sum(o["partial"] for o in organs()) == 3


def test_partial_names():
    assert {o["code"] for o in organs() if o["partial"]} == {"ДПИООС", "ДТОИВ", "ДЭПР"}


def test_partial_product_name_is_clean():
    o = next(o for o in organs() if o["code"] == "ДПИООС")
    assert o["product"] == "Комплекс городского хозяйства"


def test_aliases_unique():
    a = [x for o in organs() for x in o["aliases"]]
    assert len(a) == len(set(a))


def test_known_aliases():
    m = alias_map()
    assert m["ОАТИ"] == "ОАТИ"
    assert m["ДепЗдрав"] == "ДЗМ"
    assert m["ДепТранс"] == "ДЕПТРАНС"
    assert m["ГИН"] == "ГГИ"
    assert m["ДТСЗН"] == "ДСЗН"


def test_typical_items_dropped():
    assert not any("подготовка проектов правовых актов" in f.lower() for f in functions("ДЖКХ"))
    assert len(functions("ДЖКХ")) > 20


def test_every_file_exists():
    assert all(o["functions"] is None or (REPO / o["functions"]).exists() for o in organs())


def test_mayor_office_has_code():
    assert any(o["name"] == "Аппарат Мэра и Правительства Москвы" for o in organs())


def test_norm_ignores_case_and_punctuation():
    assert norm("Осуществляет, закупки  товаров.") == norm("осуществляет закупки товаров")


def test_item_in_five_organs_is_typical():
    funcs = {f"О{i}": ["Ведёт бухгалтерский учёт", f"особое {i}"] for i in range(5)}
    assert typical_items(funcs, min_organs=5) == {norm("Ведёт бухгалтерский учёт")}
    assert clean_functions(["Ведёт бухгалтерский учёт", "особое 1"], typical_items(funcs, 5)) == ["особое 1"]
