"""Unit tests for validators, loaders, profiler, pipeline, and CLI."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import pandas as pd

from pyflow.cli import main as cli_main
from pyflow.loaders import FileLoader, SQLiteLoader
from pyflow.pipeline import PyFlowPipeline
from pyflow.profiler import DataProfiler
from pyflow.utils import ValidationError
from pyflow.validators import DataValidator


class TestValidatorsLoadersAndPipeline(unittest.TestCase):
    def test_validator_rules(self) -> None:
        df_bad = pd.DataFrame({"fare_amount": [-5.0, 10.0]})
        validator = DataValidator(
            required_columns=["fare_amount", "PULocationID"],
            non_negative_columns=["fare_amount"],
        )
        report = validator.validate(df_bad)
        self.assertFalse(report.passed)
        self.assertEqual(len(report.errors), 2)
        with self.assertRaises(ValidationError):
            report.raise_if_failed()

    def test_file_and_sqlite_loaders(self) -> None:
        df = pd.DataFrame({"id": [1, 2], "fare_amount": [12.5, 25.0]})
        validator = DataValidator(
            required_columns=["id", "fare_amount"],
            non_negative_columns=["fare_amount"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fl = FileLoader(output_dir=tmp_path / "out", validator=validator)
            paths = fl.export_multiple(df, base_name="trips", formats=["csv", "json", "parquet"])
            self.assertTrue(all(p.is_file() for p in paths))

            db_path = tmp_path / "warehouse.db"
            sl = SQLiteLoader(db_path=db_path, validator=validator)
            loaded = sl.load(df, table_name="trips")
            self.assertEqual(loaded, 2)
            with sqlite3.connect(db_path) as conn:
                count = conn.execute("SELECT COUNT(*) FROM trips").fetchone()[0]
                self.assertEqual(count, 2)

    def test_pipeline_profiler_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exports = root / "Exports"
            exports.mkdir()
            (exports / "cleaned_gdp.csv").write_text(
                "Country Name,Year,Value\nIndia,2020,2.6\nIndia,2021,3.1\n",
                encoding="utf-8",
            )
            cfg_dir = root / "config"
            cfg_dir.mkdir()
            cfg_path = cfg_dir / "pipeline_config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "pipeline_name": "test_etl",
                        "output_dir": "output",
                        "log_dir": "logs",
                        "database": {"sqlite_path": "output/test.db"},
                        "datasets": {
                            "gdp": {
                                "path": "Exports/cleaned_gdp.csv",
                                "required_columns": ["Country Name", "Year", "Value"],
                                "rolling_window": {
                                    "column": "Value",
                                    "window": 2,
                                    "group_by": "Country Name",
                                },
                                "export_formats": ["csv", "parquet"],
                            }
                        },
                    }
                )
            )

            pipeline = PyFlowPipeline(cfg_path)
            summary = pipeline.run_all(fail_fast=True)
            self.assertEqual(len(summary["succeeded"]), 1)
            self.assertEqual(summary["succeeded"][0]["sqlite_rows"], 2)

            rc = cli_main(
                [
                    "profile",
                    str(exports / "cleaned_gdp.csv"),
                    "--output-dir",
                    str(root / "profiles"),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((root / "profiles" / "cleaned_gdp_profile.md").is_file())
            self.assertTrue((root / "profiles" / "cleaned_gdp_profile.json").is_file())


if __name__ == "__main__":
    unittest.main()
