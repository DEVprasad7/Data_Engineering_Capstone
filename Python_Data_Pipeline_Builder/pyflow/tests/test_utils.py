"""Unit tests for pyflow.utils."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from pyflow.utils import (
    ConfigError,
    ConfigManager,
    ConfigParser,
    DatabaseConnection,
    GitLFSPointerError,
    PyFlowError,
    analyze_email_domains,
    ensure_not_lfs_pointer,
    is_git_lfs_pointer,
    retry,
    setup_logger,
    stream_csv_rows,
    timer,
)


class TestUtils(unittest.TestCase):
    def test_config_parser_json_and_yaml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            json_cfg = tmp_path / "cfg.json"
            json_cfg.write_text(json.dumps({"pipeline_name": "demo", "chunk_size": 100}))
            self.assertEqual(ConfigParser.load(json_cfg)["chunk_size"], 100)

            yaml_cfg = tmp_path / "cfg.yaml"
            yaml_cfg.write_text("pipeline_name: demo\nretry:\n  max_attempts: 4\n")
            parsed = ConfigParser.load(yaml_cfg)
            self.assertEqual(parsed["pipeline_name"], "demo")
            self.assertEqual(parsed["retry"]["max_attempts"], 4)

            mgr = ConfigManager(yaml_cfg)
            self.assertEqual(mgr.get("retry.max_attempts"), 4)
            self.assertEqual(mgr.get("missing.key", "fallback"), "fallback")

    def test_config_parser_missing_file_raises(self) -> None:
        with self.assertRaises(ConfigError):
            ConfigParser.load("/nonexistent/path/config.json")

    def test_timer_and_retry_decorators(self) -> None:
        @timer
        def add(a: int, b: int) -> int:
            return a + b

        self.assertEqual(add(2, 3), 5)

        attempts = {"count": 0}

        @retry(max_attempts=3, backoff_factor=1.0, initial_delay=0.01, exceptions=(ValueError,))
        def flaky() -> str:
            attempts["count"] += 1
            if attempts["count"] < 2:
                raise ValueError("transient")
            return "ok"

        self.assertEqual(flaky(), "ok")
        self.assertEqual(attempts["count"], 2)

    def test_stream_csv_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_file = Path(tmp) / "sample.csv"
            csv_file.write_text("id,name\n1,Alice\n2,Bob\n", encoding="utf-8")
            rows = list(stream_csv_rows(csv_file))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["name"], "Alice")

    def test_analyze_email_domains(self) -> None:
        result = analyze_email_domains(
            ["Alice@Example.com", "bob@example.com", "carol@corp.io", "invalid-email"]
        )
        self.assertEqual(result["total_valid"], 3)
        self.assertEqual(result["unique_domains"], ["corp.io", "example.com"])
        self.assertEqual(result["domain_counts"]["example.com"], 2)

    def test_database_connection_context_manager(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            with DatabaseConnection(db_path) as conn:
                conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
                conn.execute("INSERT INTO items (name) VALUES ('widget')")

            with DatabaseConnection(db_path) as conn:
                rows = conn.execute("SELECT name FROM items").fetchall()
                self.assertEqual(rows, [("widget",)])

    def test_lfs_pointer_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ptr = Path(tmp) / "pointer.csv"
            ptr.write_text(
                "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 123\n"
            )
            self.assertTrue(is_git_lfs_pointer(ptr))
            with self.assertRaises(GitLFSPointerError):
                ensure_not_lfs_pointer(ptr)
            self.assertTrue(issubclass(GitLFSPointerError, PyFlowError))

    def test_setup_logger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logger = setup_logger("pyflow_test_logger", log_dir=tmp)
            logger.info("test message")
            self.assertTrue((Path(tmp) / "pyflow.log").is_file())


if __name__ == "__main__":
    unittest.main()
