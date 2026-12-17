"""Scenario model, not a quotation or measured full-volume cost."""

from __future__ import annotations

import csv
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "review_v3"
# assumptions: groups, legal candidates, active minutes per group, setup and supervision hours,
# extra high-risk reviews outside 10% sample, QA minutes per group, QA share and minutes per legal, reporting hours
SCENARIOS = [
    ("минимальный", 1500, 15000, 3, 24, 24, 100, 12, 0.01, 3, 24),
    ("базовый", 2250, 27500, 4, 32, 40, 150, 12, 0.01, 3, 32),
    ("расширенный", 3000, 40000, 5, 40, 64, 200, 12, 0.01, 3, 40),
]


def calculate():
    """Return active-hour scenarios of the v3 plan (historical; replaced by the v3.7 budget)."""
    rows = []
    for name, g, n_legal, minutes, setup, supervision, extra, qam, share, qlm, report in SCENARIOS:
        group_hours = g * minutes / 60
        group_qa_n = math.ceil(g * 0.1) + extra
        legal_qa_n = math.ceil(n_legal * share)
        qa_hours = group_qa_n * qam / 60 + legal_qa_n * qlm / 60
        total = setup + supervision + group_hours + qa_hours + report
        rows.append(
            dict(
                scenario=name,
                groups=g,
                legal_candidates=n_legal,
                active_min_per_group=minutes,
                setup_hours=setup,
                supervision_hours=supervision,
                group_hours=group_hours,
                group_qa_n=group_qa_n,
                group_qa_min=qam,
                legal_qa_n=legal_qa_n,
                legal_qa_min=qlm,
                qa_hours=qa_hours,
                report_hours=report,
                active_hours=total,
                person_days_8h=math.ceil(total / 8),
                work_weeks_40h=round(total / 40, 2),
                api_dadata_rub_year=56000,
                llm_tokens_estimate=g * 30000,
                llm_cost_usd="уточнить по модели, долям вход/выход и тарифу",
                analyst_cost_rub="active_hours × согласованная часовая ставка",
                note="Оценка, без машинного времени/ожидания доступа; резерв и лицензии по отдельному согласованию.",
            )
        )
    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / "budget_v3.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


if __name__ == "__main__":
    for r in calculate():
        print(r["scenario"], r["active_hours"], r["person_days_8h"], r["work_weeks_40h"])
