"""Тесты правил реестра: граничные значения сегментов, дедупликация, статус КЭДО, ДИ."""

import pytest

from wei_kedo.rules import Evidence, group_headcount, is_false_positive, kedo_status, segment, wilson_interval


@pytest.mark.parametrize(
    ("hc", "expected"),
    [(1_999, "вне цели (<2 000)"), (2_000, "ME"), (4_999, "ME"), (5_000, "L"), (9_999, "L"), (10_000, "LE")],
)
def test_segment_boundaries(hc: int, expected: str) -> None:
    """Границы сегментов из ТЗ: граница относится к старшему сегменту."""
    assert segment(hc) == expected


def test_segment_lower_bound_and_subsidiary() -> None:
    """Нижняя граница помечается; дочерняя без периметра и граница < 2 000 — «не определён»."""
    assert segment(3_500, lower_bound=True) == "ME (по нижней границе)"
    assert segment(40_000, lower_bound=True) == "LE"
    assert segment(1_140, unit_type="дочерняя группы").startswith("не определён")
    assert segment(1_500, lower_bound=True).startswith("не определён")
    assert segment(None) == "не определён"


def test_group_headcount_never_sums() -> None:
    """Публичная и раскрытая численность не складываются (двойной учёт)."""
    hc, _ = group_headcount(360_000, [27_276])
    assert hc == 360_000
    hc, method = group_headcount(None, [1_500, 522])
    assert hc == 2_022 and "нижняя граница" in method
    assert group_headcount(None, [])[0] is None


def test_kedo_status_caps_subsidiary_and_plan() -> None:
    """Дочерняя и план внедрения дают не выше 2; головная с фактом охвата — 3."""
    head = "2309085638"
    assert kedo_status([Evidence("2723205733", 3)], head) == 2
    assert kedo_status([Evidence("2310031475", 3, group_scope=True, is_plan=True)], head) == 2
    assert kedo_status([Evidence(head, 3)], head) == 3
    assert kedo_status([], head) == 0


def test_wilson_interval() -> None:
    """ДИ Вильсона: 12 из 19 ≈ 41–81%."""
    lo, hi = wilson_interval(12, 19)
    assert round(lo, 2) == 0.41 and round(hi, 2) == 0.81
    with pytest.raises(ValueError):
        wilson_interval(1, 0)


def test_false_positive_filter() -> None:
    """B2B-ЭДО и ЕСЭД отклоняются, кадровый ЭДО — нет."""
    assert is_false_positive("ЭДО с поставщиками, УПД")
    assert is_false_positive("ЕСЭД на платформе Авандок")
    assert not is_false_positive("Частичное КЭДО (не во всех процессах)")
