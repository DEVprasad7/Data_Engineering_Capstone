"""Unit tests for pyflow.transformers."""

from __future__ import annotations

import unittest

import pandas as pd

from pyflow.transformers import (
    DataTransformer,
    RollingBuffer,
    TripRecord,
    benchmark_list_vs_set,
    deduplicate_trip_records,
    hourly_fare_analysis,
    pickup_location_frequency,
)


class TestTransformers(unittest.TestCase):
    def test_collections_helpers(self) -> None:
        top = pickup_location_frequency([237, 237, 161, 161, 161, 10], top_n=2)
        self.assertEqual(top, [(161, 3), (237, 2)])

        hourly = hourly_fare_analysis([(8, 10.0), (8, 20.0), (9, 15.0)])
        self.assertEqual(hourly[8]["avg_fare"], 15.0)
        self.assertEqual(hourly[9]["count"], 1.0)

        buf = RollingBuffer(maxlen=3)
        buf.extend([10, 20, 30, 40])
        self.assertEqual(buf.values, [20.0, 30.0, 40.0])
        self.assertEqual(buf.rolling_sum, 90.0)

        bench = benchmark_list_vs_set(n_items=5_000, n_lookups=500)
        self.assertEqual(bench["hits"], 1.0)

        r1 = TripRecord("2026-01-01 08:00", "2026-01-01 08:15", 237, 161, 12.5)
        r2 = TripRecord("2026-01-01 08:00", "2026-01-01 08:15", 237, 161, 12.5)
        r3 = TripRecord("2026-01-01 09:00", "2026-01-01 09:20", 100, 200, 18.0)
        self.assertEqual(len(deduplicate_trip_records([r1, r2, r3])), 2)

    def test_pandas_transformations(self) -> None:
        df = pd.DataFrame(
            {
                "country": ["India", "India", "India", "India", "USA", "USA"],
                "dt": [
                    "2026-01-01",
                    "2026-01-02",
                    "2026-01-03",
                    "2026-01-03",
                    "2026-01-01",
                    "2026-01-02",
                ],
                "fare": [10.0, 20.0, None, None, 5000.0, 30.0],
            }
        )

        df = DataTransformer.remove_duplicates(df)
        self.assertEqual(len(df), 5)

        df = DataTransformer.handle_missing_values(df, strategy={"fare": "median"})
        self.assertFalse(df["fare"].isna().any())

        df_no_outliers = DataTransformer.remove_outliers(df, columns=["fare"], method="iqr")
        self.assertNotIn(5000.0, df_no_outliers["fare"].tolist())

        df_dt = DataTransformer.transform_datetime(df_no_outliers, column="dt")
        self.assertIn("dt_year", df_dt.columns)

        df_roll = DataTransformer.rolling_window_analytics(
            df_dt, column="fare", window=2, group_by="country"
        )
        self.assertIn("fare_rolling_2", df_roll.columns)

        filtered = DataTransformer.query_filter(df_roll, "fare >= 15")
        self.assertTrue((filtered["fare"] >= 15).all())

        agg = DataTransformer.aggregate_data(
            df_roll, group_by=["country"], aggregations={"fare": ["mean", "max"]}
        )
        self.assertIn("fare_mean", agg.columns)

        opt = DataTransformer.optimize_memory(df_roll)
        self.assertEqual(len(opt), len(df_roll))


if __name__ == "__main__":
    unittest.main()
