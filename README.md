# DataEngineering Capstone

Repository containing Data Engineering assignments and the **PyFlow** Python ETL framework.

## Projects

- **[PyFlow — Production-Grade Python ETL Framework](Python_Data_Pipeline_Builder/pyflow/README.md)**: Modular ETL pipeline (`extractors`, `transformers`, `validators`, `loaders`, `utils`, `pipeline`, `profiler`, `cli`) built on the datasets in `Python_Data_Pipeline_Builder/pyflow/Exports/`.
- **SQL Mastery Assignment 1**: [`SQL_Mastery_Assignment_1/`](SQL_Mastery_Assignment_1/)
- **Day 1 Notes**: [`DAY 1/`](DAY%201/)

## Quick Start

```bash
source .venv/bin/activate
cd Python_Data_Pipeline_Builder/pyflow
PYTHONPATH=. ../../.venv/bin/python -m unittest discover -s tests -v
```
