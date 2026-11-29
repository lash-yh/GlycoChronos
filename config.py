from pathlib import Path


DATA_FILE = Path(__file__).resolve().parent / "data" / "registros.parquet"
MIN_GLUCOSE = 1
MAX_GLUCOSE = 65535
GLUCOSE_PEAK_THRESHOLD = 180
