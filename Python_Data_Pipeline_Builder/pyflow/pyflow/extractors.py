"""Data extraction module for PyFlow supporting CSV, JSON, Parquet, Excel, and compressed files."""

from __future__ import annotations

from abc import ABC, abstractmethod
import gzip
import json
import logging
from pathlib import Path
import time
from typing import Any, Callable, Iterator
import zipfile

import pandas as pd
import pyarrow.parquet as pq

from .utils import (
    ExtractionError,
    FileFormatError,
    ensure_not_lfs_pointer,
    retry,
    timer,
)

logger = logging.getLogger("pyflow.extractors")


# ---------------------------------------------------------------------------
# Q14: Automatic File Encoding Detection
# ---------------------------------------------------------------------------
def detect_file_encoding(file_path: str | Path, sample_bytes: int = 65536) -> str:
    """Detect the character encoding of a file using BOM, chardet, or UTF-8/Latin-1 probing."""
    path = Path(file_path)
    if not path.is_file():
        raise ExtractionError(f"File not found for encoding detection: {path}")

    raw = path.read_bytes()[:sample_bytes]
    if not raw:
        return "utf-8"

    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"

    try:
        import chardet  # type: ignore[import-untyped]

        detected = chardet.detect(raw)
        encoding = detected.get("encoding")
        if encoding:
            return str(encoding)
    except ImportError:
        pass

    for candidate in ("utf-8", "cp1252", "latin-1"):
        try:
            raw.decode(candidate)
            return candidate
        except UnicodeDecodeError:
            continue
    return "latin-1"


# ---------------------------------------------------------------------------
# Q16: Recursive Nested JSON Flattener
# ---------------------------------------------------------------------------
def flatten_json(
    data: dict[str, Any] | list[Any],
    parent_key: str = "",
    sep: str = ".",
) -> dict[str, Any]:
    """Recursively flatten a nested JSON dictionary/list into a single-level dictionary."""
    items: dict[str, Any] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            new_key = f"{parent_key}{sep}{key}" if parent_key else str(key)
            if isinstance(value, (dict, list)):
                items.update(flatten_json(value, new_key, sep=sep))
            else:
                items[new_key] = value
    elif isinstance(data, list):
        for idx, value in enumerate(data):
            new_key = f"{parent_key}{sep}{idx}" if parent_key else str(idx)
            if isinstance(value, (dict, list)):
                items.update(flatten_json(value, new_key, sep=sep))
            else:
                items[new_key] = value
    else:
        items[parent_key] = data
    return items


# ---------------------------------------------------------------------------
# Q19: Convert Parquet to CSV
# ---------------------------------------------------------------------------
@timer
def convert_parquet_to_csv(
    parquet_path: str | Path,
    csv_path: str | Path,
    columns: list[str] | None = None,
    chunk_size: int = 100_000,
) -> Path:
    """Convert a Parquet file to CSV in streaming batches to keep memory bounded."""
    src = Path(parquet_path)
    dst = Path(csv_path)
    if not src.is_file():
        raise ExtractionError(f"Parquet file not found: {src}")
    ensure_not_lfs_pointer(src)

    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        parquet_file = pq.ParquetFile(src)
        first_chunk = True
        for batch in parquet_file.iter_batches(batch_size=chunk_size, columns=columns):
            df_batch = batch.to_pandas()
            df_batch.to_csv(
                dst,
                mode="w" if first_chunk else "a",
                header=first_chunk,
                index=False,
            )
            first_chunk = False
        if first_chunk:
            pd.DataFrame().to_csv(dst, index=False)
        logger.info("Converted Parquet '%s' -> CSV '%s'", src, dst)
        return dst
    except Exception as exc:
        raise FileFormatError(
            f"Failed to convert Parquet '{src}' to CSV '{dst}': {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Base & Concrete Extractors (Q31, Q13, Q15, Q17, Q18)
# ---------------------------------------------------------------------------
class BaseExtractor(ABC):
    """Abstract base class for all PyFlow data extractors."""

    def __init__(self, file_path: str | Path) -> None:
        self.file_path = Path(file_path)
        if not self.file_path.is_file():
            raise ExtractionError(f"Source file does not exist: {self.file_path}")
        ensure_not_lfs_pointer(self.file_path)

    @abstractmethod
    def extract(self) -> pd.DataFrame:
        """Extract data from the source into a Pandas DataFrame."""


class CSVExtractor(BaseExtractor):
    """Extract CSV files with automatic encoding detection, chunking, and corruption safety."""

    def __init__(
        self,
        file_path: str | Path,
        chunk_size: int | None = None,
        encoding: str | None = None,
        on_bad_lines: str = "skip",
    ) -> None:
        super().__init__(file_path)
        if chunk_size is not None and chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer or None.")
        self.chunk_size = chunk_size
        self.encoding = encoding or detect_file_encoding(self.file_path)
        self.on_bad_lines = on_bad_lines

    @timer
    @retry(max_attempts=3, backoff_factor=1.5, exceptions=(OSError,))
    def extract(self) -> pd.DataFrame:
        """Read the CSV file into a DataFrame, handling malformed rows gracefully."""
        try:
            if self.chunk_size is not None:
                chunks = list(self.extract_chunks())
                return pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
            return pd.read_csv(
                self.file_path,
                encoding=self.encoding,
                on_bad_lines=self.on_bad_lines,
                engine="python" if self.on_bad_lines == "skip" else "c",
            )
        except pd.errors.EmptyDataError:
            logger.warning("CSV file '%s' is empty; returning empty DataFrame.", self.file_path)
            return pd.DataFrame()
        except Exception as exc:
            raise FileFormatError(
                f"Failed to parse CSV '{self.file_path}': {exc}"
            ) from exc

    def extract_chunks(self) -> Iterator[pd.DataFrame]:
        """Yield DataFrame chunks for large CSV files."""
        size = self.chunk_size or 50_000
        try:
            reader = pd.read_csv(
                self.file_path,
                encoding=self.encoding,
                chunksize=size,
                on_bad_lines=self.on_bad_lines,
            )
            yield from reader
        except pd.errors.EmptyDataError:
            return
        except Exception as exc:
            raise FileFormatError(
                f"Failed to stream CSV chunks from '{self.file_path}': {exc}"
            ) from exc


class JSONExtractor(BaseExtractor):
    """Extract flat or nested JSON and JSON-Lines files into DataFrames."""

    def __init__(
        self,
        file_path: str | Path,
        lines: bool = False,
        flatten: bool = True,
    ) -> None:
        super().__init__(file_path)
        self.lines = lines
        self.flatten = flatten

    @timer
    def extract(self) -> pd.DataFrame:
        """Read JSON/JSONL and optionally flatten nested structures."""
        encoding = detect_file_encoding(self.file_path)
        try:
            if self.lines:
                return pd.read_json(self.file_path, lines=True, encoding=encoding)

            raw = json.loads(self.file_path.read_text(encoding=encoding))
            if isinstance(raw, list):
                if self.flatten:
                    return pd.json_normalize(raw)
                return pd.DataFrame(raw)
            if isinstance(raw, dict):
                # Support column-oriented pandas JSON exports as well as nested records
                if all(isinstance(v, dict) for v in raw.values()) and raw:
                    try:
                        return pd.DataFrame(raw)
                    except Exception:
                        pass
                if self.flatten:
                    return pd.DataFrame([flatten_json(raw)])
                return pd.json_normalize(raw)
            raise FileFormatError(f"Unsupported JSON root type in '{self.file_path}'.")
        except FileFormatError:
            raise
        except Exception as exc:
            raise FileFormatError(
                f"Failed to parse JSON '{self.file_path}': {exc}"
            ) from exc


class ParquetExtractor(BaseExtractor):
    """Extract Apache Parquet files (.parquet / .paraquet) using PyArrow."""

    def __init__(
        self,
        file_path: str | Path,
        columns: list[str] | None = None,
    ) -> None:
        super().__init__(file_path)
        self.columns = columns

    @timer
    def extract(self) -> pd.DataFrame:
        """Read Parquet file into a Pandas DataFrame."""
        try:
            table = pq.read_table(self.file_path, columns=self.columns)
            return table.to_pandas()
        except Exception as exc:
            raise FileFormatError(
                f"Failed to read Parquet '{self.file_path}': {exc}"
            ) from exc


class ExcelExtractor(BaseExtractor):
    """Extract and merge sheets from Excel workbooks (.xlsx / .xls)."""

    def __init__(
        self,
        file_path: str | Path,
        sheet_names: list[str] | None = None,
    ) -> None:
        super().__init__(file_path)
        self.sheet_names = sheet_names

    @timer
    def extract(self) -> pd.DataFrame:
        """Read and concatenate all (or selected) Excel sheets with a source_sheet column."""
        try:
            sheets = pd.read_excel(
                self.file_path,
                sheet_name=self.sheet_names if self.sheet_names is not None else None,
            )
            if isinstance(sheets, pd.DataFrame):
                return sheets
            frames: list[pd.DataFrame] = []
            for sheet_name, df_sheet in sheets.items():
                df_copy = df_sheet.copy()
                df_copy["source_sheet"] = str(sheet_name)
                frames.append(df_copy)
            return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        except Exception as exc:
            raise FileFormatError(
                f"Failed to read Excel workbook '{self.file_path}': {exc}"
            ) from exc


class CompressedExtractor(BaseExtractor):
    """Extract data from .gz and .zip compressed files."""

    @timer
    def extract(self) -> pd.DataFrame:
        """Decompress and parse supported inner files (.csv, .json, .parquet)."""
        suffixes = [s.lower() for s in self.file_path.suffixes]
        try:
            if suffixes[-1] == ".gz":
                inner_suffix = suffixes[-2] if len(suffixes) >= 2 else ".csv"
                with gzip.open(self.file_path, "rt", encoding="utf-8", errors="replace") as handle:
                    if inner_suffix == ".json":
                        return pd.read_json(handle)
                    return pd.read_csv(handle)

            if suffixes[-1] == ".zip":
                frames: list[pd.DataFrame] = []
                with zipfile.ZipFile(self.file_path, "r") as zf:
                    for member in zf.namelist():
                        if member.endswith("/"):
                            continue
                        ext = Path(member).suffix.lower()
                        with zf.open(member) as handle:
                            if ext == ".csv":
                                frames.append(pd.read_csv(handle))
                            elif ext == ".json":
                                frames.append(pd.read_json(handle))
                            elif ext in {".parquet", ".paraquet"}:
                                frames.append(pq.read_table(handle).to_pandas())
                return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

            raise FileFormatError(f"Unsupported compressed format: {self.file_path}")
        except FileFormatError:
            raise
        except Exception as exc:
            raise FileFormatError(
                f"Failed to extract compressed file '{self.file_path}': {exc}"
            ) from exc


class ExtractorFactory:
    """Factory that selects the appropriate extractor based on file extension."""

    @staticmethod
    def create(file_path: str | Path, **kwargs: Any) -> BaseExtractor:
        """Instantiate the right BaseExtractor subclass for *file_path*."""
        path = Path(file_path)
        suffix = path.suffix.lower()
        if suffix in {".gz", ".zip"}:
            return CompressedExtractor(path)
        if suffix == ".csv":
            return CSVExtractor(path, **kwargs)
        if suffix in {".json", ".jsonl"}:
            return JSONExtractor(path, lines=(suffix == ".jsonl"), **kwargs)
        if suffix in {".parquet", ".paraquet"}:
            return ParquetExtractor(path, **kwargs)
        if suffix in {".xlsx", ".xls"}:
            return ExcelExtractor(path, **kwargs)
        raise FileFormatError(f"Unsupported file extension '{suffix}' for '{path}'")


# ---------------------------------------------------------------------------
# Q20: File Watcher Automation
# ---------------------------------------------------------------------------
class FileWatcher:
    """Poll a directory for new or modified files and invoke a callback."""

    def __init__(
        self,
        watch_dir: str | Path,
        pattern: str = "*",
        poll_interval: float = 1.0,
    ) -> None:
        self.watch_dir = Path(watch_dir)
        self.pattern = pattern
        self.poll_interval = poll_interval
        self._seen: dict[Path, float] = {}

    def scan_once(self, callback: Callable[[Path], Any] | None = None) -> list[Path]:
        """Scan watch_dir once and return newly added or modified files."""
        if not self.watch_dir.is_dir():
            raise ExtractionError(f"Watch directory does not exist: {self.watch_dir}")

        triggered: list[Path] = []
        for path in sorted(self.watch_dir.glob(self.pattern)):
            if not path.is_file():
                continue
            mtime = path.stat().st_mtime
            if path not in self._seen or self._seen[path] < mtime:
                self._seen[path] = mtime
                triggered.append(path)
                if callback is not None:
                    callback(path)
        return triggered

    def watch(
        self,
        callback: Callable[[Path], Any],
        max_iterations: int | None = None,
    ) -> None:
        """Continuously watch the directory until max_iterations or KeyboardInterrupt."""
        iteration = 0
        while max_iterations is None or iteration < max_iterations:
            self.scan_once(callback=callback)
            iteration += 1
            if max_iterations is not None and iteration >= max_iterations:
                break
            time.sleep(self.poll_interval)
