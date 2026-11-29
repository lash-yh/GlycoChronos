import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from numbers import Integral
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import pandas as pd

from config import DATA_FILE, MAX_GLUCOSE, MIN_GLUCOSE


_COLUMN_TYPES = {
    "id": "string",
    "timestamp": "datetime64[us, UTC]",
    "nivel": "UInt16",
    "etiqueta": "category",
}


class GlucoseStorage:
    """Almacena el historial local en un archivo Parquet."""

    def __init__(self, file_path: str | Path = DATA_FILE) -> None:
        self.file_path = Path(file_path).resolve()

    def add_measurement(self, timestamp: datetime, nivel: int, etiqueta: str) -> str:
        """Guarda una medición y devuelve su ID."""
        if (
            not isinstance(timestamp, datetime)
            or timestamp.tzinfo is None
            or timestamp.utcoffset() is None
        ):
            raise ValueError("timestamp debe ser un datetime con zona horaria")
        if (
            isinstance(nivel, bool)
            or not isinstance(nivel, Integral)
            or not MIN_GLUCOSE <= nivel <= MAX_GLUCOSE
        ):
            raise ValueError(
                f"nivel debe ser un entero entre {MIN_GLUCOSE} y {MAX_GLUCOSE} mg/dL"
            )
        if not isinstance(etiqueta, str) or not etiqueta.strip():
            raise ValueError("etiqueta debe contener texto")

        measurement_id = str(uuid4())
        measurement = pd.DataFrame(
            {
                "id": [measurement_id],
                "timestamp": [timestamp.astimezone(UTC)],
                "nivel": [nivel],
                "etiqueta": [etiqueta.strip()],
            }
        ).astype(_COLUMN_TYPES)
        with self._write_lock():
            history = self._read()
            updated = pd.concat([history, measurement], ignore_index=True)
            updated["etiqueta"] = updated["etiqueta"].astype(_COLUMN_TYPES["etiqueta"])
            self._write(updated)
        return measurement_id

    def list_measurements(self) -> pd.DataFrame:
        """Devuelve el historial ordenado por fecha e ID."""
        return self._read().sort_values(["timestamp", "id"], ignore_index=True)

    def delete_measurement(self, id: str) -> bool:
        """Borra una medición por ID y devuelve si existía."""
        with self._write_lock():
            history = self._read()
            matches = history["id"].eq(id)
            if not matches.any():
                return False

            updated = history.loc[~matches].copy()
            updated["etiqueta"] = updated["etiqueta"].cat.remove_unused_categories()
            self._write(updated)
        return True

    def _read(self) -> pd.DataFrame:
        try:
            source = self.file_path.open("rb")
        except FileNotFoundError:
            return pd.DataFrame(
                {name: pd.Series(dtype=dtype) for name, dtype in _COLUMN_TYPES.items()}
            )

        with source:
            history = pd.read_parquet(source, engine="pyarrow")
        if (
            list(history.columns) != list(_COLUMN_TYPES)
            or history.dtypes.astype(str).to_dict() != _COLUMN_TYPES
        ):
            raise ValueError("El archivo Parquet tiene un esquema incompatible con GlycoChronos")
        return history

    @contextmanager
    def _write_lock(self) -> Iterator[None]:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.file_path.with_name(f".{self.file_path.name}.lock")
        with lock_path.open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _write(self, history: pd.DataFrame) -> None:
        with NamedTemporaryFile(
            dir=self.file_path.parent,
            prefix=f".{self.file_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)

        try:
            history.to_parquet(temporary_path, engine="pyarrow", index=False)
            os.replace(temporary_path, self.file_path)
        finally:
            temporary_path.unlink(missing_ok=True)
