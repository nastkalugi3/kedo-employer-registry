"""Инварианты собранного реестра (data/out/*.csv): дубликаты, диапазоны, ссылки, согласие с правилами."""

from pathlib import Path

import pandas as pd
import pytest

from wei_kedo.rules import segment

OUT = Path(__file__).resolve().parents[1] / "data" / "out"


@pytest.fixture(scope="module")
def units() -> pd.DataFrame:
    """Лист «Группы и компании»."""
    return pd.read_csv(OUT / "units.csv", dtype=str).fillna("")


@pytest.fixture(scope="module")
def legal() -> pd.DataFrame:
    """Лист «Юрлица»."""
    return pd.read_csv(OUT / "legal_entities.csv", dtype=str).fillna("")


@pytest.fixture(scope="module")
def evidence() -> pd.DataFrame:
    """Лист «КЭДО свидетельства»."""
    return pd.read_csv(OUT / "evidence.csv", dtype=str).fillna("")


def test_no_duplicates(units: pd.DataFrame, legal: pd.DataFrame) -> None:
    """Одна строка на группу и на ИНН: юрлицо не попадает в две группы."""
    assert units.unit_id.is_unique
    assert legal.inn.is_unique
    # юрлица с ошибкой сопоставления по названию хранятся для метрики точности и не входят в группы
    matched = legal[~legal.match_check.str.contains("ошибка")]
    assert matched.unit_id.isin(units.unit_id).all()
    assert (legal.loc[legal.match_check.str.contains("ошибка"), "unit_id"] == "").all()


def test_headcount_ranges(units: pd.DataFrame, legal: pd.DataFrame) -> None:
    """Численность положительна, ИНН юрлиц — 10 цифр."""
    hc = pd.to_numeric(units.hc_final, errors="coerce").dropna()
    assert (hc > 0).all()
    assert legal.inn.str.fullmatch(r"\d{10}").all()


def test_segments_agree_with_rules(units: pd.DataFrame) -> None:
    """Сегмент в реестре совпадает с правилом модуля rules (единый источник логики)."""
    for r in units.itertuples():
        hc = int(r.hc_final) if r.hc_final else None
        lower = "нижняя граница" in r.hc_method or "нижняя граница" in r.hc_public_conf
        assert r.segment == segment(hc, lower, r.type), r.unit_id


def test_evidence_complete(evidence: pd.DataFrame, units: pd.DataFrame) -> None:
    """Каждое свидетельство: ссылка, фрагмент ≤ 15 слов, статус 0–3, известная группа."""
    assert evidence.url.str.startswith("http").all()
    assert (evidence.quote.str.split().str.len() <= 15).all()
    assert evidence.status.astype(int).between(0, 3).all()
    assert evidence.unit_id.isin(units.unit_id).all()
