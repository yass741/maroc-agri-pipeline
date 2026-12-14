from datetime import date
from pathlib import Path

import pytest

from agri_pipeline.sources import maadialna

FIXTURE = Path(__file__).parent / "fixtures" / "maadialna_home_sample.html"


@pytest.fixture(scope="module")
def snap():
    return maadialna.parse_home(FIXTURE.read_text(encoding="utf-8"))


def test_reading_date(snap):
    assert snap.national.reading_date == date(2026, 12, 14)


def test_national(snap):
    assert snap.national.fill_rate_pct == 64.99
    assert snap.national.stock_mm3 == 11065.83


def test_nine_basins_once_each(snap):
    codes = [b.basin_code for b in snap.basins]
    assert len(codes) == 9 and len(set(codes)) == 9


def test_basin_values(snap):
    tensift = next(b for b in snap.basins if b.basin_code == "tensift")
    assert (tensift.fill_rate_pct, tensift.fill_rate_last_year_pct, tensift.stock_mm3) == (81.93, 48.97, 166.46)
    sebou = next(b for b in snap.basins if b.basin_code == "sebou")
    assert sebou.stock_mm3 == 3831.07  # nombre avec espace des milliers


def test_dams(snap):
    assert len(snap.dams) == 5
    assert all(d.basin_code == "tensift" for d in snap.dams)
    last = snap.dams[-1]
    assert last.fill_rate_pct == 69.84 and last.fill_rate_last_year_pct == 100.0 and last.stock_mm3 == 8.91


def test_unknown_month_layout_fails_loudly():
    with pytest.raises(ValueError):
        maadialna.parse_reading_date("aucune date ici")
