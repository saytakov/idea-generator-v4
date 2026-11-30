import json
import re

from conftest import REPO

REFS = REPO / ".agents/skills/generate-ideas/references"
CARD = REFS / "card.md"
SERVICE_COLUMNS = ["Найдено (МСК)", "Номер идеи агента", "Трек", "Оценка агента", "Почему",
                   "Бюджет и НМЦК", "Похожие контракты", "Срок", "Поставщики", "Режим",
                   "Кто запустил", "Решение креатора", "Причина решения"]


def schema() -> dict:
    return json.loads((REPO / "tests/fixtures/main_schema.json").read_text(encoding="utf-8"))


def section_columns(title: str) -> list[str]:
    text = (REFS / "columns.md").read_text(encoding="utf-8")
    part = text.split(f"## {title}", 1)[1].split("\n## ", 1)[0]
    return [m.group(2).strip() for m in re.finditer(r"^\| ([A-Z]{1,2}) \| ([^|]+) \|", part, re.M)]


def drafts_columns() -> list[str]:
    return section_columns("Черновики")


def registry_columns() -> list[str]:
    return section_columns("Реестр")


def test_drafts_first_column_is_number():
    assert drafts_columns()[0] == "№"


def test_drafts_columns_match_main():
    assert drafts_columns()[1:28] == schema()["columns_B_AB"]


def test_drafts_service_columns():
    assert drafts_columns()[28:] == SERVICE_COLUMNS


def test_registry_columns():
    assert registry_columns() == ["Номер идеи агента", "Найдено (МСК)", "Орган", "Трек", "Название", "Суть", "Похожие идеи"]


def test_card_uses_list_values():
    c = CARD.read_text(encoding="utf-8")
    assert "«Инновации»" in c and "«В работе отдела»" in c
    assert all(t in c for t in schema()["Технология"])


def test_card_covers_every_drafts_column():
    c = CARD.read_text(encoding="utf-8")
    assert all(f"**{col}**" in c for col in drafts_columns())


def test_contractor_limit():
    c = (REPO / "config/contractor.md").read_text(encoding="utf-8")
    assert "20 000 000 ₽" in c and "ориентировочно, не НМЦК по 44-ФЗ" in c and "без опоры на контракты" in c
