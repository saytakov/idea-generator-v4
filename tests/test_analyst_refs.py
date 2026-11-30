import re

from tools.analyst_refs import extract_refs, families, load, pairs, render


def test_passport_ref():
    assert extract_refs('дубль паспорта 079 "Самоуправляемые коляски"').passports == [79]


def test_two_passports():
    assert extract_refs("Имеются аналогичные паспорта (См. Паспорта 035 и 014)").passports == [35, 14]


def test_year_is_not_passport():
    assert extract_refs("паспорт 2024 года").passports == []


def test_version_and_date_are_not_refs():
    r = extract_refs("Есть аналогичный паспорт (050 Скоринг (v6.3) - Дрон), опросник от 13.12.2025")
    assert r.passports == [50] and r.ideas == []


def test_percent_is_not_ref():
    assert extract_refs("дубль: 35% обращений уходят на ручной разбор").passports == []


def test_idea_ref():
    assert extract_refs('объединена с идеей 264 "Платформа"').ideas == [264]


def test_hash_idea_ref():
    assert extract_refs("ранее предварительно отсеяна схожая идея (см. №90)").ideas == [90]


def test_number_before_word_idea():
    assert extract_refs("Инновации: дубль 452 идеи").ideas == [452]


def test_row_ref_is_idea_and_passports_too():
    r = extract_refs('похоже на дубль строки 457. Мало отличается от 046 "BIM" и 047 "БТИ"')
    assert r.ideas == [457] and r.passports == [46, 47]


def test_passport_with_number_sign():
    r = extract_refs("Есть аналогичный паспорт (№005)")
    assert r.passports == [5] and r.ideas == []


def test_pairs_count(xlsx):
    assert len(pairs(load(xlsx))) >= 50


def test_pairs_known(xlsx):
    p = pairs(load(xlsx))
    assert 264 in p[310]
    assert 90 in p[248]


def test_families_no_names(xlsx):
    text = render(families(load(xlsx)))
    assert not re.search(r"[А-ЯЁ][а-яё]+ [А-ЯЁ]\. ?[А-ЯЁ]\.", text)
    assert "http" not in text


def test_families_top_passports(xlsx):
    numbers = {f.passport for f in families(load(xlsx))}
    assert {5, 14, 35, 90, 100} <= numbers
