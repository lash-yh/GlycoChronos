from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID, uuid4

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.storage import GlucoseStorage


TIMESTAMP = datetime(2026, 11, 29, 14, 30, 0, 123456, tzinfo=UTC)


def test_missing_file_returns_empty_typed_history(tmp_path):
    path = tmp_path / "data" / "registros.parquet"

    history = GlucoseStorage(path).list_measurements()

    assert history.empty
    assert history.dtypes.astype(str).to_dict() == {
        "id": "string",
        "timestamp": "datetime64[us, UTC]",
        "nivel": "UInt16",
        "etiqueta": "category",
    }
    assert not path.parent.exists()


def test_history_round_trip_preserves_types_values_and_order(tmp_path):
    path = tmp_path / "data" / "registros.parquet"
    storage = GlucoseStorage(path)
    later_id = storage.add_measurement(TIMESTAMP + timedelta(hours=1), 105, "Después de comer")
    local_time = TIMESTAMP.astimezone(timezone(timedelta(hours=-6)))
    first_id = storage.add_measurement(local_time, 1, " En ayunas ")
    second_id = storage.add_measurement(TIMESTAMP, 65535, "Antes de comer")

    history = GlucoseStorage(path).list_measurements()

    assert history["id"].tolist() == [*sorted([first_id, second_id]), later_id]
    assert all(UUID(id).version == 4 for id in history["id"])
    assert history["timestamp"].tolist() == [TIMESTAMP, TIMESTAMP, TIMESTAMP + timedelta(hours=1)]
    assert history.set_index("id").loc[first_id, "etiqueta"] == "En ayunas"
    assert history.set_index("id")["nivel"].to_dict() == {first_id: 1, second_id: 65535, later_id: 105}
    assert history.dtypes.astype(str).tolist() == ["string", "datetime64[us, UTC]", "UInt16", "category"]
    schema = pq.read_schema(path)
    assert schema.names == ["id", "timestamp", "nivel", "etiqueta"]
    assert schema.field("timestamp").type == pa.timestamp("us", tz="UTC")
    assert schema.field("nivel").type == pa.uint16()
    assert pa.types.is_dictionary(schema.field("etiqueta").type)


def test_delete_by_id_preserves_other_measurements_and_empty_schema(tmp_path):
    path = tmp_path / "registros.parquet"
    storage = GlucoseStorage(path)
    empty = storage.list_measurements()
    first_id = storage.add_measurement(TIMESTAMP, 100, "En ayunas")
    second_id = storage.add_measurement(TIMESTAMP, 101, "Antes de comer")
    original_bytes = path.read_bytes()

    assert storage.delete_measurement(str(uuid4())) is False
    assert path.read_bytes() == original_bytes
    assert storage.delete_measurement(first_id) is True
    remaining = GlucoseStorage(path).list_measurements()
    assert remaining["id"].tolist() == [second_id]
    assert remaining["etiqueta"].cat.categories.tolist() == ["Antes de comer"]
    assert storage.delete_measurement(first_id) is False
    assert storage.delete_measurement(second_id) is True
    assert path.is_file()
    pd.testing.assert_frame_equal(GlucoseStorage(path).list_measurements(), empty)


@pytest.mark.parametrize(
    ("timestamp", "nivel", "etiqueta", "field"),
    [
        (TIMESTAMP.replace(tzinfo=None), 100, "En ayunas", "timestamp"),
        ("2026-11-29T14:30:00Z", 100, "En ayunas", "timestamp"),
        (TIMESTAMP, True, "En ayunas", "nivel"),
        (TIMESTAMP, 100.0, "En ayunas", "nivel"),
        (TIMESTAMP, 0, "En ayunas", "nivel"),
        (TIMESTAMP, -1, "En ayunas", "nivel"),
        (TIMESTAMP, 65536, "En ayunas", "nivel"),
        (TIMESTAMP, 100, " \t", "etiqueta"),
        (TIMESTAMP, 100, None, "etiqueta"),
    ],
)
def test_invalid_input_does_not_create_a_file(tmp_path, timestamp, nivel, etiqueta, field):
    path = tmp_path / "data" / "registros.parquet"

    with pytest.raises(ValueError, match=field):
        GlucoseStorage(path).add_measurement(timestamp, nivel, etiqueta)

    assert not path.parent.exists()


def test_concurrent_adds_from_separate_instances_preserve_both_measurements(tmp_path):
    path = tmp_path / "registros.parquet"
    start = Barrier(2, timeout=5)

    def add(nivel):
        storage = GlucoseStorage(path)
        start.wait()
        return storage.add_measurement(TIMESTAMP, nivel, "En ayunas")

    with ThreadPoolExecutor(max_workers=2) as executor:
        ids = list(executor.map(add, [100, 101], timeout=10))

    history = GlucoseStorage(path).list_measurements()
    assert history["id"].tolist() == sorted(ids)
    assert history.set_index("id")["nivel"].to_dict() == dict(zip(ids, [100, 101], strict=True))


def test_failed_replacement_keeps_history_and_removes_temporary_file(tmp_path, monkeypatch):
    path = tmp_path / "registros.parquet"
    storage = GlucoseStorage(path)
    first_id = storage.add_measurement(TIMESTAMP, 100, "En ayunas")
    original_bytes = path.read_bytes()

    def fail_replace(source, destination):
        raise OSError("falló el reemplazo")

    with monkeypatch.context() as patch:
        patch.setattr("src.storage.os.replace", fail_replace)
        with pytest.raises(OSError, match="falló el reemplazo"):
            storage.add_measurement(TIMESTAMP, 101, "Después de comer")

    assert path.read_bytes() == original_bytes
    assert not list(tmp_path.glob("*.tmp"))
    assert storage.list_measurements()["id"].tolist() == [first_id]


def test_corrupt_parquet_is_preserved(tmp_path):
    path = tmp_path / "registros.parquet"
    original_bytes = b"Parquet ilegible"
    path.write_bytes(original_bytes)
    storage = GlucoseStorage(path)

    with pytest.raises(pa.ArrowInvalid):
        storage.list_measurements()
    with pytest.raises(pa.ArrowInvalid):
        storage.add_measurement(TIMESTAMP, 100, "En ayunas")
    with pytest.raises(pa.ArrowInvalid):
        storage.delete_measurement(str(uuid4()))

    assert path.read_bytes() == original_bytes


def test_incompatible_parquet_is_preserved(tmp_path):
    path = tmp_path / "registros.parquet"
    pd.DataFrame({"nivel": [100]}).to_parquet(path, engine="pyarrow", index=False)
    original_bytes = path.read_bytes()
    storage = GlucoseStorage(path)

    with pytest.raises(ValueError, match="esquema incompatible"):
        storage.add_measurement(TIMESTAMP, 100, "En ayunas")

    assert path.read_bytes() == original_bytes
