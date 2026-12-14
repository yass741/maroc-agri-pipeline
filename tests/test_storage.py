import pandas as pd

from agri_pipeline.storage import LocalStorage, write_parquet


def test_rewrite_same_day_does_not_duplicate(tmp_path):
    st = LocalStorage(str(tmp_path))
    df = pd.DataFrame({"a": [1, 2]})
    write_parquet(st, "t", "2026-12-14", df)
    write_parquet(st, "t", "2026-12-14", df)
    files = list(tmp_path.rglob("*.parquet"))
    assert len(files) == 1
    assert len(pd.read_parquet(files[0])) == 2
