"""Data validation module for PyFlow (Q40: pre-load validation checks)."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

import pandas as pd

from .utils import ValidationError, timer

logger = logging.getLogger("pyflow.validators")


@dataclass
class ValidationReport:
    """Structured summary of validation checks executed on a DataFrame."""

    passed: bool
    row_count: int
    column_count: int
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)

    def raise_if_failed(self) -> None:
        """Raise ValidationError if any validation rule failed."""
        if not self.passed:
            raise ValidationError("Validation failed: " + "; ".join(self.errors))


class DataValidator:
    """Validate DataFrames before loading into downstream sinks or databases."""

    def __init__(
        self,
        required_columns: list[str] | None = None,
        non_negative_columns: list[str] | None = None,
        max_null_ratio: float = 0.5,
        allow_empty: bool = False,
        max_duplicate_ratio: float | None = None,
        expected_dtypes: dict[str, str] | None = None,
    ) -> None:
        self.required_columns = required_columns or []
        self.non_negative_columns = non_negative_columns or []
        self.max_null_ratio = max_null_ratio
        self.allow_empty = allow_empty
        self.max_duplicate_ratio = max_duplicate_ratio
        self.expected_dtypes = expected_dtypes or {}

    @timer
    def validate(self, df: pd.DataFrame, raise_on_error: bool = False) -> ValidationReport:
        """Run all configured validation checks and return a ValidationReport."""
        errors: list[str] = []
        warnings: list[str] = []
        checks: list[str] = []

        # 1. Empty check
        checks.append("non_empty")
        if df.empty and not self.allow_empty:
            errors.append("DataFrame is empty.")

        # 2. Required columns
        if self.required_columns:
            checks.append("required_columns")
            missing = [col for col in self.required_columns if col not in df.columns]
            if missing:
                errors.append(f"Missing required columns: {missing}")

        # 3. Null ratio check
        if not df.empty:
            checks.append("null_ratio")
            for col in df.columns:
                null_ratio = float(df[col].isna().mean())
                if null_ratio > self.max_null_ratio:
                    errors.append(
                        f"Column '{col}' null ratio {null_ratio:.2%} exceeds limit {self.max_null_ratio:.2%}."
                    )
                elif null_ratio > 0:
                    warnings.append(f"Column '{col}' has {null_ratio:.2%} missing values.")

        # 4. Non-negative numeric columns (e.g., fare_amount, Value)
        for col in self.non_negative_columns:
            if col in df.columns and pd.api.types.is_numeric_dtype(df[col]):
                checks.append(f"non_negative:{col}")
                neg_count = int((df[col] < 0).sum())
                if neg_count > 0:
                    errors.append(f"Column '{col}' contains {neg_count} negative values.")

        # 5. Expected dtypes
        for col, expected in self.expected_dtypes.items():
            if col in df.columns:
                checks.append(f"dtype:{col}")
                actual = str(df[col].dtype)
                if expected not in actual:
                    errors.append(
                        f"Column '{col}' dtype '{actual}' does not match expected '{expected}'."
                    )

        # 6. Duplicate ratio check
        if self.max_duplicate_ratio is not None and not df.empty:
            checks.append("duplicate_ratio")
            dup_ratio = float(df.duplicated().mean())
            if dup_ratio > self.max_duplicate_ratio:
                errors.append(
                    f"Duplicate row ratio {dup_ratio:.2%} exceeds limit {self.max_duplicate_ratio:.2%}."
                )

        report = ValidationReport(
            passed=len(errors) == 0,
            row_count=len(df),
            column_count=len(df.columns),
            errors=errors,
            warnings=warnings,
            checks_run=checks,
        )
        if report.passed:
            logger.info("Validation passed (%d rows, %d checks).", len(df), len(checks))
        else:
            logger.error("Validation failed: %s", report.errors)
            if raise_on_error:
                report.raise_if_failed()
        return report

    @staticmethod
    def summarize_schema(df: pd.DataFrame) -> dict[str, Any]:
        """Return a lightweight schema and null-count summary for a DataFrame."""
        return {
            "rows": len(df),
            "columns": list(df.columns),
            "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
            "null_counts": {col: int(cnt) for col, cnt in df.isna().sum().items()},
        }
