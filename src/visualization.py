"""Tablero interactivo de glucosa con Plotly."""

from html import escape
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

from config import GLUCOSE_PEAK_THRESHOLD
from src.analysis import GlucoseAnalysis

_WEEKDAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def dashboard_figure(analysis: GlucoseAnalysis, timezone: ZoneInfo) -> go.Figure:
    """Grafica la serie temporal en UTC y agrupa las lecturas por hora local."""
    history = analysis.measurements
    timestamps = history["timestamp"].dt.convert_time_zone("UTC")
    peaks = analysis.peaks
    date_hover = "%{x|%Y-%m-%d %H:%M:%S} UTC<br>"

    figure = make_subplots(
        rows=2,
        cols=1,
        vertical_spacing=0.19,
        subplot_titles=("Evolución de glucosa (UTC)", f"Glucosa promedio por día y hora ({timezone.key})"),
    )
    figure.add_trace(
        go.Scatter(
            x=timestamps.to_list(),
            y=history["nivel"].to_list(),
            mode="lines+markers",
            name="Mediciones",
            marker={"color": "#007b83", "size": 6},
            customdata=[escape(label) for label in history["etiqueta"]],
            hovertemplate=date_hover + "%{y} mg/dL<br>%{customdata}<extra>Medición</extra>",
        ),
        row=1, col=1,
    )
    figure.add_trace(
        go.Scatter(
            x=timestamps.to_list(),
            y=history["promedio_movil_7d"].to_list(),
            mode="lines",
            name="Promedio móvil de 7 días",
            line={"color": "#6554a4", "dash": "dash"},
            hovertemplate=date_hover + "%{y:.1f} mg/dL<extra>Promedio móvil de 7 días</extra>",
        ),
        row=1, col=1,
    )
    figure.add_trace(
        go.Scatter(
            x=peaks["timestamp"].dt.convert_time_zone("UTC").to_list(),
            y=peaks["nivel"].to_list(),
            mode="markers",
            name=f"Picos (> {GLUCOSE_PEAK_THRESHOLD} mg/dL)",
            marker={"color": "#c45124", "size": 10, "symbol": "diamond"},
            hovertemplate=date_hover + "%{y} mg/dL<extra>Pico</extra>",
        ),
        row=1, col=1,
    )

    local_time = pl.col("timestamp").dt.convert_time_zone(timezone.key)
    cells = history.group_by(
        local_time.dt.weekday().alias("day"), local_time.dt.hour().alias("hour"),
    ).agg(pl.col("nivel").mean().alias("average"), pl.len().alias("count"))

    averages = [[None] * 24 for _ in _WEEKDAYS]
    counts = [[0] * 24 for _ in _WEEKDAYS]
    for day, hour, average, count in cells.iter_rows():
        averages[day - 1][hour] = average
        counts[day - 1][hour] = count

    figure.add_trace(
        go.Heatmap(
            x=[f"{hour:02d}:00" for hour in range(24)],
            y=_WEEKDAYS,
            z=averages,
            customdata=counts,
            colorscale="Viridis",
            colorbar={"title": "mg/dL", "len": 0.39, "y": 0.205},
            hoverongaps=False,
            hovertemplate=date_hover + "%{y} %{x}<br>%{z:.1f} mg/dL<br>Lecturas: %{customdata}<extra></extra>",
            xgap=2,
            ygap=2,
        ),
        row=2, col=1,
    )
    figure.update_xaxes(title_text="Fecha (UTC)", type="date", row=1, col=1)
    figure.update_yaxes(title_text="Glucosa (mg/dL)", row=1, col=1)
    figure.update_xaxes(title_text="Hora del día", tickangle=-45, row=2, col=1)
    figure.update_yaxes(autorange="reversed", row=2, col=1)
    figure.update_layout(
        title="GlycoChronos · Historial de glucosa",
        template="plotly_white",
        height=780,
        hovermode="closest",
        legend={"orientation": "h", "y": 1.08, "x": 0},
        margin={"t": 135, "b": 70, "l": 90, "r": 75},
    )
    return figure
