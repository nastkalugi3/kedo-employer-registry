"""Выгрузка плоских таблиц для Looker Studio: data/out/ls_groups.csv и data/out/ls_entities.csv.

Запуск из корня репозитория после build.py: python scripts/export_looker.py
Затем таблицы записываются на листы «LS_группы» и «LS_юрлица» пилотного реестра (источник данных дашборда).
"""

import logging
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from wei_kedo.looker import brand_long_table, entities_table, groups_table  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("export_looker")


def main() -> None:
    """Построить и сохранить таблицы для дашборда."""
    out = ROOT / "data" / "out"
    units = pd.read_csv(out / "units.csv", dtype=str).fillna("")
    legal = pd.read_csv(out / "legal_entities.csv", dtype=str).fillna("")
    groups = groups_table(units)
    entities = entities_table(legal, groups)
    groups.to_csv(out / "ls_groups.csv", index=False)
    entities.to_csv(out / "ls_entities.csv", index=False)
    # xlsx с явными типами: при загрузке в Google Sheets ИНН остаются текстом (ведущие нули не теряются)
    with pd.ExcelWriter(out / "looker_tables.xlsx", engine="openpyxl") as xw:
        groups.to_excel(xw, sheet_name="LS_группы", index=False)
        entities.to_excel(xw, sheet_name="LS_юрлица", index=False)
        brand_long_table(groups).to_excel(xw, sheet_name="DL_группы_бренды", index=False)
    log.info("LS_группы: %d строк, %d полей; LS_юрлица: %d строк", len(groups), groups.shape[1], len(entities))


if __name__ == "__main__":
    main()
