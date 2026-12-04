"""Command-line interface for PyFlow (Bonus Q41)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from .extractors import ExtractorFactory, convert_parquet_to_csv
from .pipeline import PyFlowPipeline
from .profiler import DataProfiler


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the PyFlow CLI."""
    parser = argparse.ArgumentParser(
        prog="pyflow",
        description="PyFlow: Production-Grade Python ETL Framework CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_cmd = subparsers.add_parser("run", help="Run the configured ETL pipeline")
    run_cmd.add_argument(
        "--config",
        default="config/pipeline_config.json",
        help="Path to YAML or JSON pipeline configuration file",
    )
    run_cmd.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop immediately if any dataset fails",
    )

    profile_cmd = subparsers.add_parser("profile", help="Generate a data profiling report")
    profile_cmd.add_argument("input_file", help="Path to CSV, JSON, Parquet, or Excel file")
    profile_cmd.add_argument(
        "--output-dir",
        default="output/profiles",
        help="Directory to write JSON and Markdown profile reports",
    )

    convert_cmd = subparsers.add_parser(
        "parquet-to-csv", help="Convert a Parquet file to CSV in streaming batches"
    )
    convert_cmd.add_argument("source", help="Source .parquet / .paraquet file")
    convert_cmd.add_argument("destination", help="Destination .csv file")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the PyFlow CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        pipeline = PyFlowPipeline(args.config)
        summary = pipeline.run_all(fail_fast=args.fail_fast)
        print(json.dumps(summary, indent=2))
        return 0 if not summary["failed"] else 1

    if args.command == "profile":
        src = Path(args.input_file)
        df = ExtractorFactory.create(src).extract()
        json_path, md_path = DataProfiler.save_reports(
            df, output_dir=args.output_dir, dataset_name=src.stem
        )
        print(f"Profile written to:\n  - {json_path}\n  - {md_path}")
        return 0

    if args.command == "parquet-to-csv":
        out = convert_parquet_to_csv(args.source, args.destination)
        print(f"Converted to {out}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
