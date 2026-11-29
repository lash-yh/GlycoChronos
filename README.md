# GlycoChronos

GlycoChronos guarda mediciones de glucosa en un archivo Parquet local. La interfaz de terminal permite registrar mediciones, consultar el historial, generar un tablero interactivo y exportar un reporte para consulta médica.

## Instalación en Linux

Desde la raíz del repositorio, usa uv para instalar Python 3.13 y las dependencias fijadas en `uv.lock`.

```bash
uv python install 3.13
uv sync --locked
```

## Interfaz de terminal

Ejecuta los comandos desde la raíz del repositorio.

```bash
uv run --locked python -m src.main --help
uv run --locked python -m src.main agregar 105 "Antes de comer"
uv run --locked python -m src.main listar
uv run --locked python -m src.main tablero --zona-horaria America/Mexico_City
uv run --locked python -m src.main exportar
```

- `agregar` pide el nivel y la etiqueta si los omites en una terminal interactiva. Guarda la hora actual por defecto. Para registrar una lectura anterior, usa `--fecha 2026-11-29T08:30:00-06:00`.
- `listar` muestra las fechas en UTC y el ID de cada medición. Para borrar una lectura, ejecuta `eliminar ID` con el identificador correspondiente.
- `tablero` guarda `data/tablero.html`. Ábrelo en el navegador para explorar las lecturas, el promedio móvil de siete días y los picos. El mapa de calor promedia las lecturas de cada combinación de día y hora y deja las celdas sin mediciones vacías. La serie temporal usa UTC. El mapa de calor usa UTC por defecto y acepta una zona IANA con `--zona-horaria`.
- `exportar` guarda `data/reporte.xlsx` con un resumen de la HbA1c estimada y los picos, además de la tabla de mediciones en UTC.

El tablero funciona sin conexión. Usa `--salida` después de `tablero` o `exportar` para guardar en otro archivo. Para usar otro historial, coloca `--archivo ruta.parquet` antes del subcomando. Ambos archivos de salida contienen las lecturas del historial elegido.

## API de Python

Ejecuta `uv run --locked python` desde la raíz del repositorio. Este ejemplo usa una ruta temporal y una medición sintética.

```python
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from src.analysis import analyze_measurements
from src.storage import GlucoseStorage

with TemporaryDirectory() as directory:
    storage = GlucoseStorage(Path(directory) / "registros.parquet")
    measurement_id = storage.add_measurement(
        datetime(2026, 11, 29, 14, 30, tzinfo=UTC), 105, "Antes de comer"
    )
    result = analyze_measurements(storage.list_measurements())
    print(result.measurements)
    print(result.peaks)
    print(result.estimated_hba1c)
    storage.delete_measurement(measurement_id)
```

Sin una ruta explícita, `GlucoseStorage()` crea `data/registros.parquet` al agregar la primera medición. El historial se ordena por fecha y luego por ID. Cada medición recibe un ID propio, incluso cuando coincide en fecha y hora con otra. Git excluye el directorio `data/`.

| Campo | Tipo | Significado |
| --- | --- | --- |
| `id` | `string` | UUID de la medición |
| `timestamp` | `datetime64[us, UTC]` | Fecha con zona horaria convertida a UTC |
| `nivel` | `UInt16` | Glucosa en mg/dL, como entero entre 1 y 65 535 |
| `etiqueta` | `category` | Momento del día como texto, por ejemplo `En ayunas` |

## Análisis del historial

`analyze_measurements` calcula con Polars las métricas sobre el historial que recibe. Puedes pasar el resultado de `list_measurements()` completo o filtrarlo por fechas antes del análisis.

- `measurements` incluye `promedio_movil_7d` en mg/dL para cada medición. Si la medición se tomó en `t`, la ventana cubre `(t - 7 días, t]` y promedia las lecturas registradas en ese intervalo. Las mediciones con la misma fecha y hora reciben el mismo promedio.
- `peaks` contiene las lecturas estrictamente superiores a 180 mg/dL. El umbral se define en `config.py`.
- `estimated_hba1c` devuelve un porcentaje calculado como `(promedio de glucosa en mg/dL + 46.7) / 28.7` o `None` si el historial está vacío. La estimación depende de cuán representativas sean las lecturas del periodo. [Estudio ADAG](https://pmc.ncbi.nlm.nih.gov/articles/PMC2742903/)

## Desarrollo

```bash
uv run --locked pytest
```

Al actualizar dependencias, regenera la exportación para pip desde el lockfile.

```bash
uv export --locked --no-dev --no-emit-project --no-header --output-file requirements.txt
```
