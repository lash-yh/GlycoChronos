"""Interfaz de terminal de GlycoChronos."""

import argparse
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rich import box
from rich.console import Console
from rich.prompt import IntPrompt, Prompt
from rich.table import Table
from rich.text import Text

from config import DATA_FILE
from src.analysis import analyze_measurements
from src.report import write_excel_report
from src.storage import GlucoseStorage
from src.visualization import dashboard_figure


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.main", description="Registra y explora tu historial de glucosa."
    )
    parser.add_argument("--archivo", type=Path, default=DATA_FILE, help="Archivo Parquet del historial.")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("agregar", help="Registra una medición.")
    add.add_argument("nivel", nargs="?", type=int, help="Glucosa en mg/dL.")
    add.add_argument("etiqueta", nargs="?", help="Momento del día o contexto de la lectura.")
    add.add_argument("--fecha", help="Fecha ISO 8601 con zona horaria. Por defecto, la hora actual.")
    commands.add_parser("listar", help="Muestra el historial de mediciones.")
    delete = commands.add_parser("eliminar", help="Elimina una medición por ID.")
    delete.add_argument("id")

    dashboard = commands.add_parser("tablero", help="Genera un tablero interactivo en HTML.")
    dashboard.add_argument(
        "--salida", type=Path, default=DATA_FILE.with_name("tablero.html"),
        help="Ruta del archivo HTML.",
    )
    dashboard.add_argument(
        "--zona-horaria", default="UTC", help="Zona IANA del mapa de calor, por defecto UTC."
    )
    report = commands.add_parser("exportar", help="Genera un reporte de Excel.")
    report.add_argument(
        "--salida", type=Path, default=DATA_FILE.with_name("reporte.xlsx"),
        help="Ruta del archivo XLSX.",
    )
    return parser.parse_args(argv)


def _add_measurement(args: argparse.Namespace, storage: GlucoseStorage, console: Console) -> str:
    timestamp = datetime.now(UTC)
    if args.fecha is not None:
        try:
            timestamp = datetime.fromisoformat(args.fecha)
        except ValueError as exc:
            raise ValueError("Usa una fecha ISO 8601 como 2026-11-29T08:30:00-06:00.") from exc

    nivel, etiqueta = args.nivel, args.etiqueta
    if nivel is None or etiqueta is None:
        if not sys.stdin.isatty():
            raise ValueError("Indica el nivel y la etiqueta al ejecutar agregar sin una terminal interactiva.")
        if nivel is None:
            nivel = IntPrompt.ask("Glucosa (mg/dL)", console=console)
        if etiqueta is None:
            etiqueta = Prompt.ask("Momento del día", console=console)

    return storage.add_measurement(timestamp, nivel, etiqueta)


def _list_measurements(storage: GlucoseStorage, console: Console) -> None:
    history = storage.list_measurements()
    if history.empty:
        console.print("Todavía no hay mediciones.")
        return

    table = Table(title="Historial de glucosa", box=box.SIMPLE, pad_edge=False)
    table.add_column("Fecha (UTC)", no_wrap=True)
    table.add_column("mg/dL", justify="right", no_wrap=True)
    table.add_column("Etiqueta")
    table.add_column("ID", no_wrap=True, overflow="fold")
    for row in history.itertuples(index=False):
        table.add_row(
            row.timestamp.isoformat(sep=" ").removesuffix("+00:00"),
            str(row.nivel),
            Text(row.etiqueta),
            row.id,
        )
    console.print(table)


@contextmanager
def _new_output(path: Path, suffix: str) -> Iterator[BinaryIO]:
    if path.suffix.lower() != suffix:
        raise ValueError(f"La ruta de salida debe terminar en {suffix}.")
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Ya existe un archivo en {path}.")

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary_path = Path(output.name)
        try:
            yield output
            output.flush()
            os.link(temporary_path, path)
        finally:
            temporary_path.unlink()


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    console = Console()
    errors = Console(stderr=True)
    storage = GlucoseStorage(args.archivo)

    try:
        if args.command == "agregar":
            measurement_id = _add_measurement(args, storage, console)
            console.print(f"[green]Medición guardada.[/] ID {measurement_id}")
        elif args.command == "listar":
            _list_measurements(storage, console)
        elif args.command == "eliminar":
            if not storage.delete_measurement(args.id):
                errors.print("No se encontró una medición con ese ID.", style="red")
                return 1
            console.print("Medición eliminada.", style="green")
        elif args.command == "tablero":
            try:
                timezone = ZoneInfo(args.zona_horaria)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f"Zona horaria IANA inválida: {args.zona_horaria}") from exc

            history = storage.list_measurements()
            if history.empty:
                console.print("Agrega una medición para generar el tablero.")
                return 0

            with _new_output(args.salida, ".html") as output:
                figure = dashboard_figure(analyze_measurements(history), timezone)
                output.write(figure.to_html(include_plotlyjs=True).encode("utf-8"))
            console.print(f"Tablero guardado en {args.salida}", markup=False)
        else:
            with _new_output(args.salida, ".xlsx") as output:
                analysis = analyze_measurements(storage.list_measurements())
                write_excel_report(analysis, output)
            console.print(f"Reporte guardado en {args.salida}", markup=False)
    except (OSError, ValueError) as exc:
        errors.print(f"Error: {exc}", style="red", markup=False)
        return 1
    except (EOFError, KeyboardInterrupt):
        errors.print("Operación cancelada.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
