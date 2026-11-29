from datetime import UTC, datetime
from xml.etree import ElementTree
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from src.analysis import analyze_measurements
from src.main import main
from src.storage import GlucoseStorage
from src.visualization import dashboard_figure


def test_cli_registers_lists_and_deletes_a_measurement(tmp_path, capsys):
    path = tmp_path / "historial.parquet"
    cli = ["--archivo", str(path)]
    assert main([*cli, "agregar", "0", "En ayunas"]) == 1
    assert main([*cli, "agregar", "105", "En ayunas", "--fecha", "2026-11-29T08:30:00"]) == 1
    assert not path.exists()
    assert main([*cli, "listar"]) == 0
    assert "no hay mediciones" in capsys.readouterr().out

    assert main([*cli, "agregar", "105", "En ayunas", "--fecha", "2026-11-29T08:30:00-06:00"]) == 0
    measurement_id = GlucoseStorage(path).list_measurements().loc[0, "id"]
    capsys.readouterr()

    assert main([*cli, "listar"]) == 0
    listing = capsys.readouterr().out
    assert measurement_id in listing
    assert "2026-11-29 14:30:00" in listing

    assert main([*cli, "eliminar", measurement_id]) == 0
    assert main([*cli, "eliminar", measurement_id]) == 1
    assert GlucoseStorage(path).list_measurements().empty


def test_dashboard_groups_by_local_weekday_and_hour(tmp_path):
    storage = GlucoseStorage(tmp_path / "historial.parquet")
    storage.add_measurement(datetime(2026, 11, 23, 2, 5, tzinfo=UTC), 100, "Antes de comer")
    storage.add_measurement(datetime(2026, 11, 23, 2, 25, tzinfo=UTC), 200, "Después de comer")
    storage.add_measurement(datetime(2026, 11, 23, 14, tzinfo=UTC), 180, "En ayunas")
    analysis = analyze_measurements(storage.list_measurements())

    series, trend, peaks, heatmap = dashboard_figure(analysis, ZoneInfo("America/Mexico_City")).data

    assert tuple(series.y) == (100, 200, 180)
    assert tuple(trend.y) == tuple(analysis.measurements["promedio_movil_7d"])
    assert tuple(peaks.y) == (200,)
    assert heatmap.z[6][20] == 150
    assert heatmap.customdata[6][20] == 2
    assert heatmap.z[0][8] == 180
    assert heatmap.z[0][2] is None


def test_cli_exports_excel_without_evaluating_labels_or_overwriting(tmp_path):
    path = tmp_path / "historial.parquet"
    storage = GlucoseStorage(path)
    storage.add_measurement(datetime(2026, 11, 29, 14, 30, tzinfo=UTC), 190, "=1+1")
    original_history = path.read_bytes()
    output = tmp_path / "reporte.xlsx"
    command = ["--archivo", str(path), "exportar", "--salida", str(output)]

    assert main(command) == 0
    ns = {"xlsx": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(output) as workbook:
        summary = ElementTree.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
        assert summary.find(".//xlsx:c[@r='B3']/xlsx:v", ns).text == "1"
        detail = ElementTree.fromstring(workbook.read("xl/worksheets/sheet2.xml"))
        assert detail.find(".//xlsx:c[@r='A2']//xlsx:t", ns).text == "2026-11-29T14:30:00+00:00"
        assert detail.find(".//xlsx:c[@r='B2']/xlsx:v", ns).text == "190"
        assert detail.find(".//xlsx:c[@r='C2']//xlsx:t", ns).text == "=1+1"
        assert detail.find(".//xlsx:c[@r='E2']//xlsx:t", ns).text == "Sí"

    original_report = output.read_bytes()
    assert main(command) == 1
    assert output.read_bytes() == original_report
    assert path.read_bytes() == original_history
