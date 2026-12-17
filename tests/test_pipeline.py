"""Сквозные тесты скриптов: разбор ФНС на синтетическом архиве и воспроизводимость сборки пилота."""

import filecmp
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]

XML = (
    '<?xml version="1.0" encoding="utf-8"?><Файл>'
    '<Документ ДатаСост="01.07.2026"><СведНП ИННЮЛ="7700000001" НаимОрг="А"/><СведССЧР КолРаб="2500"/></Документ>'
    '<Документ ДатаСост="01.07.2026"><СведНП ИННЮЛ="7700000002" НаимОрг="Б"/><СведССЧР КолРаб="350"/></Документ>'
    '<Документ ДатаСост="01.07.2026"><СведНП ИННЮЛ="7700000003" НаимОрг="В"/><СведССЧР КолРаб="12"/></Документ>'
    "</Файл>"
)


def test_fns_parse_thresholds(tmp_path: Path) -> None:
    """Пороги отбора ФНС: ≥300 — кандидаты в периметры, ≥2 000 — целевые; ИНН без потерь и дублей."""
    arc = tmp_path / "sshr.zip"
    with zipfile.ZipFile(arc, "w") as z:
        z.writestr("a.xml", XML)
    out = tmp_path / "out"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "fns_parse.py"), "--schr", str(arc), "--out", str(out)],
        check=True,
        capture_output=True,
    )
    base = pd.read_csv(out / "fns_base.csv", dtype={"inn": str})
    assert len(base) == 3 and base.inn.is_unique
    assert set(pd.read_csv(out / "fns_candidates.csv", dtype={"inn": str}).inn) == {"7700000001", "7700000002"}
    assert set(pd.read_csv(out / "fns_target.csv", dtype={"inn": str}).inn) == {"7700000001"}


@pytest.mark.skipif(not (ROOT / "data" / "raw").exists(), reason="сырые данные пилота не входят в репозиторий")
def test_build_reproducible(tmp_path: Path) -> None:
    """Сборка из data/raw даёт ровно сохранённые data/out/*.csv (детерминированность пайплайна)."""
    saved = tmp_path / "saved"
    shutil.copytree(ROOT / "data" / "out", saved)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build.py")], check=True, capture_output=True)
    for name in ("units.csv", "legal_entities.csv", "evidence.csv", "rejected.csv"):
        assert filecmp.cmp(saved / name, ROOT / "data" / "out" / name, shallow=False), name
