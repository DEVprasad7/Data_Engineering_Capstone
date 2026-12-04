"""Core utilities, exceptions, logging, decorators, and configuration management for PyFlow."""

from __future__ import annotations

import csv
import functools
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import pdb
import sqlite3
import sys
import time
from typing import Any, Callable, Iterable, Iterator, TypeVar

F = TypeVar("F", bound=Callable[..., Any])
T = TypeVar("T")

LFS_POINTER_PREFIX = "version https://git-lfs.github.com/spec/v1"


# ---------------------------------------------------------------------------
# Q2: Custom Exception Hierarchy
# ---------------------------------------------------------------------------
class PyFlowError(Exception):
    """Base exception for all PyFlow framework errors."""


class ConfigError(PyFlowError):
    """Raised when configuration loading or validation fails."""


class ExtractionError(PyFlowError):
    """Raised when data extraction from a source fails."""


class FileFormatError(ExtractionError):
    """Raised when an input file has an unsupported or corrupted format."""


class GitLFSPointerError(ExtractionError):
    """Raised when a target dataset file is an unhydrated Git LFS pointer."""


class TransformationError(PyFlowError):
    """Raised when a data transformation step fails."""


class ValidationError(PyFlowError):
    """Raised when dataset validation rules fail."""


class LoadError(PyFlowError):
    """Raised when loading data to a sink or database fails."""


class DatabaseConnectionError(LoadError):
    """Raised when opening, committing, or closing a database connection fails."""


# ---------------------------------------------------------------------------
# Git LFS Pointer Helper
# ---------------------------------------------------------------------------
def is_git_lfs_pointer(file_path: str | Path) -> bool:
    """Return True if *file_path* is a Git LFS pointer file instead of real data."""
    path = Path(file_path)
    if not path.is_file() or path.stat().st_size > 1024:
        return False
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            first_line = handle.readline().strip()
        return first_line == LFS_POINTER_PREFIX
    except OSError:
        return False


def ensure_not_lfs_pointer(file_path: str | Path) -> None:
    """Raise GitLFSPointerError if *file_path* is an unhydrated Git LFS pointer."""
    if is_git_lfs_pointer(file_path):
        raise GitLFSPointerError(
            f"'{file_path}' is a Git LFS pointer file. "
            "Install git-lfs and run 'git lfs pull' to fetch the actual dataset."
        )


# ---------------------------------------------------------------------------
# Q36: Rotating Logs
# ---------------------------------------------------------------------------
def setup_logger(
    name: str = "pyflow",
    log_dir: str | Path = "logs",
    log_file: str = "pyflow.log",
    level: int | str = logging.INFO,
    max_bytes: int = 5 * 1024 * 1024,
    backup_count: int = 3,
) -> logging.Logger:
    """Configure and return a logger with rotating file and console handlers."""
    logger = logging.getLogger(name)
    resolved_level = (
        getattr(logging, level.upper(), logging.INFO)
        if isinstance(level, str)
        else level
    )
    logger.setLevel(resolved_level)

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s"
    )

    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_path / log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger


# ---------------------------------------------------------------------------
# Q1 & Q34: Config Parser & Configuration Management (YAML / JSON)
# ---------------------------------------------------------------------------
def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Minimal indentation-based YAML parser fallback when PyYAML is unavailable."""
    lines = [
        line.split("#", 1)[0].rstrip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    def _cast(val: str) -> Any:
        v = val.strip()
        if (v.startswith('"') and v.endswith('"')) or (
            v.startswith("'") and v.endswith("'")
        ):
            return v[1:-1]
        if v.lower() == "true":
            return True
        if v.lower() == "false":
            return False
        if v.lower() in ("null", "none", "~"):
            return None
        try:
            return int(v)
        except ValueError:
            pass
        try:
            return float(v)
        except ValueError:
            pass
        return v

    def _parse_block(idx: int, indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        stripped = lines[idx].lstrip()
        if stripped.startswith("- "):
            items: list[Any] = []
            while idx < len(lines):
                cur_indent = len(lines[idx]) - len(lines[idx].lstrip())
                cur_str = lines[idx].lstrip()
                if cur_indent < indent or not cur_str.startswith("- "):
                    break
                items.append(_cast(cur_str[2:]))
                idx += 1
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines):
            cur_indent = len(lines[idx]) - len(lines[idx].lstrip())
            if cur_indent < indent:
                break
            cur_str = lines[idx].lstrip()
            if cur_str.startswith("- "):
                break
            if ":" not in cur_str:
                idx += 1
                continue
            key, rest = cur_str.split(":", 1)
            key = key.strip().strip('"').strip("'")
            rest = rest.strip()
            idx += 1
            if rest:
                mapping[key] = _cast(rest)
            else:
                if idx < len(lines):
                    next_indent = len(lines[idx]) - len(lines[idx].lstrip())
                    if next_indent > cur_indent:
                        child, idx = _parse_block(idx, next_indent)
                        mapping[key] = child
                    else:
                        mapping[key] = {}
                else:
                    mapping[key] = {}
        return mapping, idx

    result, _ = _parse_block(0, 0)
    if not isinstance(result, dict):
        raise ConfigError("Top-level YAML configuration must be a mapping.")
    return result


class ConfigParser:
    """Parse YAML and JSON configuration files into Python dictionaries."""

    @staticmethod
    def load(config_path: str | Path) -> dict[str, Any]:
        """Load a .json, .yaml, or .yml configuration file."""
        path = Path(config_path)
        if not path.is_file():
            raise ConfigError(f"Configuration file not found: {path}")

        suffix = path.suffix.lower()
        raw_text = path.read_text(encoding="utf-8")

        try:
            if suffix == ".json":
                data = json.loads(raw_text)
            elif suffix in {".yaml", ".yml"}:
                try:
                    import yaml  # type: ignore[import-untyped]

                    data = yaml.safe_load(raw_text)
                except ImportError:
                    data = _parse_simple_yaml(raw_text)
            else:
                raise ConfigError(f"Unsupported configuration format: '{suffix}'")
        except ConfigError:
            raise
        except Exception as exc:
            raise ConfigError(f"Failed to parse config '{path}': {exc}") from exc

        if not isinstance(data, dict):
            raise ConfigError(f"Config '{path}' must deserialize to a dictionary.")
        return data


class ConfigManager:
    """Manage pipeline configuration with defaults, env overrides, and dot-key access."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self._config: dict[str, Any] = (
            ConfigParser.load(config_path) if config_path else {}
        )
        self.base_dir = Path(config_path).resolve().parent.parent if config_path else Path.cwd()

    @property
    def data(self) -> dict[str, Any]:
        """Return the raw configuration dictionary."""
        return self._config

    def get(self, key: str, default: Any = None) -> Any:
        """Retrieve a nested configuration value using dot notation (e.g. 'retry.max_attempts')."""
        env_key = f"PYFLOW_{key.upper().replace('.', '_')}"
        if env_key in os.environ:
            return os.environ[env_key]

        node: Any = self._config
        for part in key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    def resolve_path(self, relative_or_abs: str | Path) -> Path:
        """Resolve a configured path relative to the project base_dir if not absolute."""
        p = Path(relative_or_abs)
        if p.is_absolute():
            return p
        return (self.base_dir / p).resolve()


# ---------------------------------------------------------------------------
# Q3: Timing Decorator
# ---------------------------------------------------------------------------
def timer(func: F) -> F:
    """Decorator that logs and records the execution time of a function."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        logger = logging.getLogger("pyflow")
        start = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - start
            logger.info("Function '%s' executed in %.4fs", func.__qualname__, elapsed)

    return wrapper  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Q37: Retry Decorator with Exponential Backoff
# ---------------------------------------------------------------------------
def retry(
    max_attempts: int = 3,
    backoff_factor: float = 2.0,
    initial_delay: float = 0.5,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[F], F]:
    """Retry a function call on specified exceptions using exponential backoff."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            logger = logging.getLogger("pyflow")
            delay = initial_delay
            last_exc: Exception | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    if attempt == max_attempts:
                        logger.error(
                            "Function '%s' failed after %d attempts: %s",
                            func.__qualname__,
                            max_attempts,
                            exc,
                        )
                        raise
                    logger.warning(
                        "Attempt %d/%d for '%s' failed (%s). Retrying in %.2fs...",
                        attempt,
                        max_attempts,
                        func.__qualname__,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
                    delay *= backoff_factor
            if last_exc is not None:
                raise last_exc
            return None

        return wrapper  # type: ignore[return-value]

    return decorator


# ---------------------------------------------------------------------------
# Q39: PDB Debug Helper
# ---------------------------------------------------------------------------
def debug_on_error(enabled: bool = False) -> Callable[[F], F]:
    """Decorator that drops into pdb post-mortem on unhandled errors when enabled."""

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception:
                if enabled:
                    pdb.post_mortem()
                raise

        return wrapper  # type: ignore[return-value]

    return decorator


# ---------------------------------------------------------------------------
# Q4: Generator for Large CSV Processing
# ---------------------------------------------------------------------------
def stream_csv_rows(
    file_path: str | Path,
    encoding: str = "utf-8",
    skip_malformed: bool = True,
) -> Iterator[dict[str, str]]:
    """Yield rows from a CSV file one dictionary at a time using minimal memory."""
    path = Path(file_path)
    if not path.is_file():
        raise ExtractionError(f"CSV file not found: {path}")
    ensure_not_lfs_pointer(path)

    with path.open("r", encoding=encoding, errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if skip_malformed and None in row:
                continue
            yield row


# ---------------------------------------------------------------------------
# Q5: Comprehensions for Email Domain Analysis
# ---------------------------------------------------------------------------
def analyze_email_domains(emails: Iterable[str]) -> dict[str, Any]:
    """Analyze email addresses using Python comprehensions.

    Returns unique domains, per-domain counts, and valid normalized addresses.
    """
    valid_emails = [
        email.strip().lower()
        for email in emails
        if isinstance(email, str) and "@" in email and "." in email.split("@", 1)[1]
    ]
    domains = [email.split("@", 1)[1] for email in valid_emails]
    unique_domains = {domain for domain in domains}
    domain_counts = {
        domain: sum(1 for d in domains if d == domain) for domain in sorted(unique_domains)
    }
    return {
        "total_valid": len(valid_emails),
        "unique_domains": sorted(unique_domains),
        "domain_counts": domain_counts,
    }


# ---------------------------------------------------------------------------
# Q6: Database Connection Context Manager
# ---------------------------------------------------------------------------
class DatabaseConnection:
    """Context manager for safe SQLite database connections with auto-commit/rollback."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.conn: sqlite3.Connection | None = None

    def __enter__(self) -> sqlite3.Connection:
        try:
            if str(self.db_path) != ":memory:":
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(str(self.db_path))
            return self.conn
        except sqlite3.Error as exc:
            raise DatabaseConnectionError(
                f"Failed to connect to SQLite database '{self.db_path}': {exc}"
            ) from exc

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self.conn is None:
            return
        try:
            if exc_type is not None:
                self.conn.rollback()
            else:
                self.conn.commit()
        except sqlite3.Error as exc:
            raise DatabaseConnectionError(
                f"Error finalizing transaction on '{self.db_path}': {exc}"
            ) from exc
        finally:
            self.conn.close()
            self.conn = None


# ---------------------------------------------------------------------------
# Q43 (Bonus): Progress Bar Wrapper (tqdm with stdlib fallback)
# ---------------------------------------------------------------------------
def progress_iter(
    iterable: Iterable[T],
    desc: str = "Processing",
    total: int | None = None,
    disable: bool = False,
) -> Iterator[T]:
    """Iterate with a tqdm progress bar if available, otherwise a lightweight fallback."""
    if disable:
        yield from iterable
        return

    try:
        from tqdm import tqdm  # type: ignore[import-untyped]

        yield from tqdm(iterable, desc=desc, total=total)
        return
    except ImportError:
        pass

    logger = logging.getLogger("pyflow")
    for idx, item in enumerate(iterable, start=1):
        if total and (idx == 1 or idx == total or idx % max(1, total // 5) == 0):
            logger.info("%s: %d/%d", desc, idx, total)
        yield item
