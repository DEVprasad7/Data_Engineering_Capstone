"""Unit tests for pyflow.extractors."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import pandas as pd

from pyflow.extractors import (
    CSVExtractor,
    CompressedExtractor,
    ExtractorFactory,
    FileWatcher,
    JSONExtractor,
    ParquetExtractor,
    convert_parquet_to_csv,
    detect_file_encoding,
    flatten_json,
)


class TestExtractors(unittest.TestCase):
    def test_csv_chunking_and_corrupted_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "data.csv"
            csv_path.write_text(
                "a,b\n1,2\n3,4,extra_col\n5,6\n", encoding="utf-8"
            )
            self.assertEqual(detect_file_encoding(csv_path), "utf-8")
            extractor = CSVExtractor(csv_path, chunk_size=1, on_bad_lines="skip")
            df = extractor.extract()
            self.assertEqual(len(df), 2)
            self.assertEqual(list(df.columns), ["a", "b"])

    def test_flatten_json_and_json_extractor(self) -> None:
        nested = {"user": {"id": 1, "meta": {"tier": "gold"}}, "tags": ["a", "b"]}
        flat = flatten_json(nested)
        self.assertEqual(flat["user.meta.tier"], "gold")
        self.assertEqual(flat["tags.1"], "b")

        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "nested.json"
            json_path.write_text(json.dumps([{"id": 1, "geo": {"city": "NYC"}}]))
            df = JSONExtractor(json_path, flatten=True).extract()
            self.assertIn("geo.city", df.columns)
            self.assertEqual(df.loc[0, "geo.city"], "NYC")

    def test_parquet_extractor_and_convert_to_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pq_path = Path(tmp) / "trips.paraquet"
            csv_out = Path(tmp) / "trips.csv"
            pd.DataFrame({"id": [1, 2], "fare": [10.5, 20.0]}).to_parquet(
                pq_path, index=False
            )
            df = ParquetExtractor(pq_path).extract()
            self.assertEqual(len(df), 2)

            convert_parquet_to_csv(pq_path, csv_out, chunk_size=1)
            df_csv = pd.read_csv(csv_out)
            self.assertEqual(len(df_csv), 2)
            self.assertAlmostEqual(df_csv["fare"].sum(), 30.5)

    def test_compressed_extractor_gz_and_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gz_path = Path(tmp) / "sample.csv.gz"
            with gzip.open(gz_path, "wt", encoding="utf-8") as handle:
                handle.write("x,y\n10,20\n")
            df_gz = CompressedExtractor(gz_path).extract()
            self.assertEqual(df_gz.shape, (1, 2))

            zip_path = Path(tmp) / "sample.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("inner.csv", "x,y\n30,40\n")
            df_zip = ExtractorFactory.create(zip_path).extract()
            self.assertEqual(df_zip.loc[0, "x"], 30)

    def test_file_watcher_scan_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            watcher = FileWatcher(tmp, pattern="*.csv")
            self.assertEqual(watcher.scan_once(), [])
            new_file = Path(tmp) / "arrived.csv"
            new_file.write_text("col\n1\n")
            found = watcher.scan_once()
            self.assertEqual(found, [new_file])
            self.assertEqual(watcher.scan_once(), [])


if __name__ == "__main__":
    unittest.main()
