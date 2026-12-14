from datetime import date

from agri_pipeline.sources import openmeteo


class FakeResp:
    def raise_for_status(self):
        pass

    def json(self):
        return {"daily": {"time": ["2026-12-01", "2026-12-02"], "precipitation_sum": [0.0, 12.4]}}


class FakeSession:
    def __init__(self):
        self.params = None

    def get(self, url, params, timeout):
        self.params = params
        return FakeResp()


def test_fetch_daily_precipitation_shapes_rows():
    s = FakeSession()
    df = openmeteo.fetch_daily_precipitation("sebou", date(2026, 12, 1), date(2026, 12, 2), session=s)
    assert list(df.columns) == ["obs_date", "basin_code", "precipitation_mm"]
    assert df["precipitation_mm"].tolist() == [0.0, 12.4]
    assert s.params["daily"] == "precipitation_sum"
