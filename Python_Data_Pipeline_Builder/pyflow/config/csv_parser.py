from pathlib import Path
import pandas as pd


class CSVParser:
    """Parse CSV files into Pandas DataFrames."""

    def __init__(self, file_path: str | Path, chunk: int | None = None) -> None:
        if chunk is not None and chunk <= 0:
            raise ValueError("chunk must be a positive integer or None.")

        self.file_path = Path(file_path)

        if not self.file_path.is_file():
            raise FileNotFoundError(f"File does not exist: {self.file_path}")

        self.data = self._load(chunk)

    def _load(self, chunk: int | None) -> pd.DataFrame | pd.io.parsers.TextFileReader:
        """Read a CSV file into a DataFrame or chunked reader."""
        return pd.read_csv(self.file_path, encoding="utf-8", chunksize=chunk)

    def show(self) -> pd.DataFrame | pd.io.parsers.TextFileReader:
        """Return the parsed data."""
        return self.data