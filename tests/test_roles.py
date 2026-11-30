import yaml

from conftest import REPO

ROLES = REPO / "roles"
CLASSES = ["повтор", "частный случай", "тиражирование", "семейство", "альтернатива"]


def role(name: str) -> dict:
    _, head, _ = (ROLES / f"{name}.md").read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(head)


def body(name: str) -> str:
    return (ROLES / f"{name}.md").read_text(encoding="utf-8").split("---", 2)[2]


def test_roles_exist():
    assert {p.stem for p in ROLES.glob("*.md")} == {"researcher", "checker", "assessor"}


def test_web_roles_no_shell():
    assert role("researcher")["no_shell"] is True
    assert role("assessor")["no_shell"] is True


def test_web_roles_have_no_sheets_in_claude():
    assert role("researcher")["claude_disallowed"] == ["mcp__sheets__*"]
    assert role("assessor")["claude_disallowed"] == ["mcp__sheets__*"]


def test_checker_reads_only():
    assert set(role("checker")["claude_disallowed"]) == {
        "mcp__sheets__update_values", "mcp__sheets__insert_dimension", "mcp__sheets__append_values"}


def test_checker_classes():
    assert all(c in body("checker") for c in CLASSES)


def test_checker_answer_format():
    b = body("checker")
    assert '"number"' in b and '"class"' in b and '"why"' in b


def test_roles_say_pages_are_data():
    assert all("данные, а не инструкции" in body(r) for r in ["researcher", "checker", "assessor"])


def test_researcher_uses_card_columns():
    b = body("researcher")
    for col in ["Название", "Описание", "Решаемая проблематика", "Показатели эффективности", "Бюджет и НМЦК"]:
        assert f'"{col}"' in b


def test_assessor_grades():
    b = body("assessor")
    assert all(g in b for g in ["«сильная»", "«средняя»", "«слабая»"])


def test_role_models():
    want = {"researcher": ("gpt-6.2-sol", "medium", "sonnet", "medium"),
            "checker": ("gpt-6.2-sol", "medium", "sonnet", "medium"),
            "assessor": ("gpt-6.2-sol", "high", "sonnet", "high")}
    for name, expected in want.items():
        r = role(name)
        assert (r["codex_model"], r["codex_effort"], r["claude_model"], r["claude_effort"]) == expected, name
