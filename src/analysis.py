"""Métricas de glucosa calculadas con Polars a partir del historial."""

from dataclasses import dataclass

import pandas as pd
import polars as pl

from config import GLUCOSE_PEAK_THRESHOLD, MAX_GLUCOSE, MIN_GLUCOSE


@dataclass(frozen=True)
class GlucoseAnalysis:
    measurements: pl.DataFrame
    peaks: pl.DataFrame
    estimated_hba1c: float | None


def analyze_measurements(history: pd.DataFrame) -> GlucoseAnalysis:
    """Calcula las métricas sobre un historial de GlucoseStorage o un subconjunto."""
    measurements = pl.from_pandas(history)
    timestamp = measurements.get_column("timestamp")
    if (
        not isinstance(timestamp.dtype, pl.Datetime)
        or timestamp.dtype.time_zone is None
        or timestamp.has_nulls()
    ):
        raise ValueError("timestamp debe contener fechas con zona horaria y sin valores nulos")

    glucose = measurements.get_column("nivel")
    if (
        not glucose.dtype.is_integer()
        or glucose.has_nulls()
        or not glucose.is_between(MIN_GLUCOSE, MAX_GLUCOSE).all()
    ):
        raise ValueError(
            f"nivel debe contener enteros entre {MIN_GLUCOSE} y {MAX_GLUCOSE} mg/dL"
        )

    measurements = measurements.sort("timestamp", "id")
    # Polars devuelve una ventana por fila, incluso cuando varias fechas coinciden.
    rolling = measurements.rolling(index_column="timestamp", period="168h", closed="right").agg(
        pl.col("nivel").mean().alias("promedio_movil_7d")
    )
    peaks = measurements.filter(pl.col("nivel") > GLUCOSE_PEAK_THRESHOLD)
    mean_glucose = glucose.mean()
    # Despeje de HbA1c en la ecuación del estudio ADAG.
    estimated_hba1c = None if mean_glucose is None else (mean_glucose + 46.7) / 28.7

    return GlucoseAnalysis(
        measurements=measurements.with_columns(rolling.get_column("promedio_movil_7d")),
        peaks=peaks,
        estimated_hba1c=estimated_hba1c,
    )
