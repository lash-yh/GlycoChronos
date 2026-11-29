"""Exportación del historial de glucosa a Excel."""

from datetime import UTC
from typing import BinaryIO

import xlsxwriter

from config import GLUCOSE_PEAK_THRESHOLD
from src.analysis import GlucoseAnalysis

_EXCEL_MAX_ROWS = 1_048_576


def write_excel_report(analysis: GlucoseAnalysis, output: BinaryIO) -> None:
    """Escribe un resumen y las mediciones en un libro de Excel."""
    history = analysis.measurements
    if history.height >= _EXCEL_MAX_ROWS:
        raise ValueError("El historial supera el límite de filas de Excel.")

    with xlsxwriter.Workbook(output, {"constant_memory": True}) as workbook:
        header = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#176B70"})
        decimal = workbook.add_format({"num_format": "0.00"})
        summary = workbook.add_worksheet("Resumen")
        summary.set_column("A:A", 40)
        summary.set_column("B:B", 34)
        summary.write_row(0, 0, ["Métrica", "Resultado"], header)
        summary.write_string(1, 0, "Mediciones")
        summary.write_number(1, 1, history.height)
        summary.write_string(2, 0, f"Picos (> {GLUCOSE_PEAK_THRESHOLD} mg/dL)")
        summary.write_number(2, 1, analysis.peaks.height)
        summary.write_string(3, 0, "HbA1c estimada (%)")
        if analysis.estimated_hba1c is None:
            summary.write_string(3, 1, "Sin mediciones")
        else:
            summary.write_number(3, 1, analysis.estimated_hba1c, decimal)
            dates = history["timestamp"].dt.convert_time_zone("UTC")
            summary.write_row(4, 0, ["Primera medición (UTC)", dates[0].isoformat()])
            summary.write_row(5, 0, ["Última medición (UTC)", dates[-1].isoformat()])
        summary.write_string(7, 0, "La HbA1c estimada se calcula a partir de las lecturas registradas.")

        detail = workbook.add_worksheet("Mediciones")
        detail.set_column("A:A", 35)
        detail.set_column("B:B", 19)
        detail.set_column("C:C", 29)
        detail.set_column("D:D", 28)
        detail.set_column("E:E", 12)
        detail.set_column("F:F", 38)
        detail.freeze_panes(1, 0)
        detail.write_row(
            0, 0,
            ["Fecha (UTC)", "Glucosa (mg/dL)", "Etiqueta", "Promedio móvil 7 d (mg/dL)", "Pico", "ID"],
            header,
        )
        peak_ids = set(analysis.peaks["id"])
        columns = ["timestamp", "nivel", "etiqueta", "promedio_movil_7d", "id"]
        for row, (timestamp, level, label, average, measurement_id) in enumerate(
            history.select(columns).iter_rows(), start=1
        ):
            detail.write_string(row, 0, timestamp.astimezone(UTC).isoformat())
            detail.write_number(row, 1, level)
            if detail.write_string(row, 2, label) == -2:
                raise ValueError("Una etiqueta supera el límite de 32 767 caracteres de Excel.")
            detail.write_number(row, 3, average, decimal)
            detail.write_string(row, 4, "Sí" if measurement_id in peak_ids else "No")
            detail.write_string(row, 5, measurement_id)
        detail.autofilter(0, 0, history.height, 5)
