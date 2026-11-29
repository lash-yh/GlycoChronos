from datetime import UTC, datetime, timedelta

import pandas as pd
import polars as pl
import pytest

from src.analysis import analyze_measurements
from src.storage import GlucoseStorage


def test_analyzes_parquet_history_with_a_time_window(tmp_path):
    path = tmp_path / "registros.parquet"
    storage = GlucoseStorage(path)
    start = datetime(2026, 11, 1, 12, tzinfo=UTC)
    last_id = storage.add_measurement(start + timedelta(days=14), 190, "En ayunas")
    peak_id = storage.add_measurement(start + timedelta(days=1), 200, "Después de comer")
    limit_id = storage.add_measurement(start + timedelta(days=1), 180, "Después de comer")
    first_id = storage.add_measurement(start, 81, "En ayunas")
    week_id = storage.add_measurement(start + timedelta(days=7), 120, "En ayunas")
    original_bytes = path.read_bytes()
    history = storage.list_measurements().iloc[::-1]

    result = analyze_measurements(history)

    expected_ids = [first_id, *sorted([peak_id, limit_id]), week_id, last_id]
    assert result.measurements["id"].to_list() == expected_ids
    assert result.measurements["promedio_movil_7d"].to_list() == pytest.approx(
        [81, 461 / 3, 461 / 3, 500 / 3, 190]
    )
    assert result.peaks["id"].to_list() == [peak_id, last_id]
    assert result.peaks["nivel"].to_list() == [200, 190]
    assert result.estimated_hba1c == pytest.approx(7.0)
    assert path.read_bytes() == original_bytes


def test_empty_history_returns_typed_results_and_no_estimate(tmp_path):
    storage = GlucoseStorage(tmp_path / "registros.parquet")

    result = analyze_measurements(storage.list_measurements())

    assert result.measurements.is_empty()
    assert result.measurements.schema["promedio_movil_7d"] == pl.Float64
    assert result.peaks.is_empty()
    assert result.peaks.schema["nivel"] == pl.UInt16
    assert result.estimated_hba1c is None


@pytest.mark.parametrize(
    ("column", "values"),
    [
        ("nivel", [-1]),
        ("nivel", [0]),
        ("nivel", [65536]),
        ("nivel", [100.0]),
        ("nivel", [True]),
        ("nivel", pd.array([pd.NA], dtype="UInt16")),
        ("timestamp", pd.to_datetime([None], utc=True)),
        ("timestamp", pd.to_datetime(["2026-11-01"])),
    ],
)
def test_rejects_invalid_values_in_an_analysis_snapshot(tmp_path, column, values):
    storage = GlucoseStorage(tmp_path / "registros.parquet")
    storage.add_measurement(datetime(2026, 11, 1, tzinfo=UTC), 100, "En ayunas")
    history = storage.list_measurements().assign(**{column: values})

    with pytest.raises(ValueError, match=column):
        analyze_measurements(history)
