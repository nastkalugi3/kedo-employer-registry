"""Тесты таблиц для Looker Studio: полнота, типы и совпадение итогов с реестром."""

from pathlib import Path

import pandas as pd
import pytest

from wei_kedo.looker import NO_BRAND, brand_long_table, canonical_brands, clean_segment, entities_table, groups_table

OUT = Path(__file__).resolve().parents[1] / "data" / "out"


@pytest.fixture(scope="module")
def tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Реестр и построенные из него таблицы дашборда."""
    units = pd.read_csv(OUT / "units.csv", dtype=str).fillna("")
    legal = pd.read_csv(OUT / "legal_entities.csv", dtype=str).fillna("")
    groups = groups_table(units)
    return units, groups, entities_table(legal, groups)


def test_brand_and_segment_parsing() -> None:
    """Бренды приводятся к каноническим названиям, сегмент отделяется от флага нижней границы."""
    assert canonical_brands("Saby (Тензор); VK HR Tek") == ["Saby (Тензор)", "VK HR Tek"]
    assert canonical_brands("собственный продукт группы (Северсталь – ЦЕС)") == ["Собственная разработка"]
    assert canonical_brands("—") == [NO_BRAND]
    assert clean_segment("ME (по нижней границе)") == ("ME", "Да")
    assert clean_segment("не определён (дочерняя, группа не собрана; юрлицо 367)") == ("Не определён", "Нет")


def test_groups_totals_match_registry(tables: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]) -> None:
    """Итоги дашборда совпадают с реестром: 26 групп, 19 целевых, 12 со статусом 2–3, сумма численности."""
    units, groups, _ = tables
    assert len(groups) == len(units) == 26 and groups.ID.is_unique
    target = groups[groups["Целевая выборка (≥2 000)"] == "Да"]
    assert len(target) == 19 and target["Группа со статусом 2–3"].sum() == 12
    assert target["Численность, чел."].sum() == 2_579_182
    share = (target["Сотрудники при статусе 3"].sum(), target["Сотрудники при статусе 2–3"].sum())
    assert round(share[0] / target["Численность, чел."].sum(), 3) == 0.031
    assert round(share[1] / target["Численность, чел."].sum(), 3) == 0.736


def test_brand_flags_consistent(tables: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]) -> None:
    """Флаги брендов согласованы с текстовым полем; у каждой группы хотя бы один флаг."""
    _, groups, _ = tables
    flags = [c for c in groups.columns if c.startswith("Бренд: ")]
    assert (groups[flags].sum(axis=1) >= 1).all()
    for c in flags:
        name = c.removeprefix("Бренд: ")
        assert (groups[c] == groups["Бренды КЭДО"].str.contains(name, regex=False).astype(int)).all()
    assert groups["Бренд: HRlink"].sum() == 5  # как в отчёте: HRlink — 5 групп


def test_entities(tables: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]) -> None:
    """Юрлица: без ошибок сопоставления, ИНН уникален, у каждого есть группа."""
    _, _, ent = tables
    assert len(ent) == 314 and ent["ИНН"].is_unique
    assert ent["Группа / компания"].ne("").all()


def test_brand_long_lod_totals(tables: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]) -> None:
    """Длинная таблица: COUNTD(ID) и SUM(MAX(численность) по ID) воспроизводят итоги без двойного учёта."""
    _, groups, _ = tables
    long = brand_long_table(groups)
    assert len(long) == 29 and long["ID"].nunique() == 26  # Магнит — 2 бренда, РЖД — 3
    target = long[long["Целевая выборка (≥2 000)"] == "Да"]
    assert target.groupby("ID")["Численность, чел."].max().sum() == 2_579_182
    hrlink = long[long["Бренд КЭДО"] == "HRlink"]
    assert hrlink["ID"].nunique() == 5
