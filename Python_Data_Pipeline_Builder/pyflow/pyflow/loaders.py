"""Data loading and multi-format export module for PyFlow (Q30, Q33, Q40)."""

from __future__ import annotations

from abc import ABC, abstractmethod
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from .utils import DatabaseConnection, LoadError, retry, timer
from .validators import DataValidator

logger = logging.getLogger("pyflow.loaders")


class BaseLoader(ABC):
    """Abstract base class for PyFlow data loaders."""

    @abstractmethod
    def load(self, df: pd.DataFrame, **kwargs: Any) -> Any:
        """Persist a DataFrame to a target destination."""


class FileLoader(BaseLoader):
    """Q30 & Q33: Export DataFrames to CSV, JSON, Parquet, or Excel."""

    SUPPORTED_FORMATS = {"csv", "json", "parquet", "paraquet", "excel", "xlsx"}

    def __init__(
        self,
        output_dir: str | Path = "output",
        validator: DataValidator | None = None,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.validator = validator

    @timer
    @retry(max_attempts=3, backoff_factor=1.5, exceptions=(OSError,))
    def load(
        self,
        df: pd.DataFrame,
        filename: str = "output",
        file_format: str = "parquet",
        **kwargs: Any,
    ) -> Path:
        """Validate (if configured) and export *df* to the requested format."""
        fmt = file_format.lower().lstrip(".")
        if fmt not in self.SUPPORTED_FORMATS:
            raise LoadError(f"Unsupported export format: '{file_format}'")

        if self.validator is not None:
            self.validator.validate(df, raise_on_error=True)

        ext = "xlsx" if fmt == "excel" else fmt
        target_path = self.output_dir / f"{filename}.{ext}"
        target_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            if fmt == "csv":
                df.to_csv(target_path, index=False, **kwargs)
            elif fmt == "json":
                orient = kwargs.pop("orient", "records")
                indent = kwargs.pop("indent", 2)
                df.to_json(target_path, orient=orient, indent=indent, **kwargs)
            elif fmt in {"parquet", "paraquet"}:
                df.to_parquet(target_path, index=False, **kwargs)
            elif fmt in {"excel", "xlsx"}:
                df.to_excel(target_path, index=False, **kwargs)
        except Exception as exc:
            raise LoadError(f"Failed to export DataFrame to '{target_path}': {exc}") from exc

        logger.info("Exported %d rows to '%s' (%s)", len(df), target_path, fmt)
        return target_path

    def export_multiple(
        self,
        df: pd.DataFrame,
        base_name: str,
        formats: list[str],
    ) -> list[Path]:
        """Export a single DataFrame into multiple file formats."""
        return [
            self.load(df, filename=base_name, file_format=fmt) for fmt in formats
        ]


class SQLiteLoader(BaseLoader):
    """Q33: Load validated DataFrames into a SQLite database using DatabaseConnection."""

    def __init__(
        self,
        db_path: str | Path = "output/pyflow_warehouse.db",
        validator: DataValidator | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.validator = validator

    @timer
    @retry(max_attempts=3, backoff_factor=1.5, exceptions=(OSError,))
    def load(
        self,
        df: pd.DataFrame,
        table_name: str = "pyflow_table",
        if_exists: str = "replace",
        **kwargs: Any,
    ) -> int:
        """Validate and write *df* into a SQLite table, returning the number of rows loaded."""
        if self.validator is not None:
            self.validator.validate(df, raise_on_error=True)

        try:
            with DatabaseConnection(self.db_path) as conn:
                df.to_sql(
                    table_name,
                    conn,
                    if_exists=if_exists,  # type: ignore[arg-type]
                    index=False,
                    **kwargs,
                )
            logger.info(
                "Loaded %d rows into SQLite table '%s' (%s)",
                len(df),
                table_name,
                self.db_path,
            )
            return len(df)
        except Exception as exc:
            raise LoadError(
                f"Failed to load table '{table_name}' into '{self.db_path}': {exc}"
            ) from exc
