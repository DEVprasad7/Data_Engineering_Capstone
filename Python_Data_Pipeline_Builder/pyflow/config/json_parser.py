from pathlib import Path
import pandas as pd
from pandas.io.json._json import JsonReader


class JSONParser:
    """Parse JSON or JSON Lines files into Pandas DataFrames."""

    def __init__(
        self,
        file_path: str | Path,
        chunk: int | None = None,
        lines: bool = False,
    ) -> None:
        if chunk is not None and chunk <= 0:
            raise ValueError("chunk must be a positive integer or None.")
        if chunk is not None and not lines:
            raise ValueError("chunk requires lines=True for JSON Lines files.")

        self.file_path = Path(file_path)
        self.lines = lines

        if not self.file_path.is_file():
            raise FileNotFoundError(f"File does not exist: {self.file_path}")

        self.data = self._load(chunk, lines=self.lines)

    def _load(
        self, chunk: int | None, lines: bool = False
    ) -> pd.DataFrame | JsonReader:
        """Read a JSON file into a DataFrame or a chunked JsonReader."""
        if chunk is not None:
            return pd.read_json(self.file_path, lines=lines, chunksize=chunk)
        return pd.read_json(self.file_path, lines=lines)

    def show(self) -> pd.DataFrame | JsonReader:
        """Return the parsed data."""
        return self.data