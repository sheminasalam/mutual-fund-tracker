#!/usr/bin/env python3
import math
import unittest
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from portfolio_monthly import (generate_dataset, modified_dietz_metrics, normalize_imported_cashflow,
                                reconciliation_value_difference)


class ReconciliationValueTests(unittest.TestCase):
    def test_unit_difference_is_valued_at_nav(self):
        self.assertAlmostEqual(1000.0, reconciliation_value_difference(10, 100))
        self.assertAlmostEqual(1250.0, reconciliation_value_difference(25, 50))

    def test_invalid_or_missing_nav_returns_unknown_value(self):
        self.assertIsNone(reconciliation_value_difference(10, None))
        self.assertIsNone(reconciliation_value_difference(10, 0))
        self.assertIsNone(reconciliation_value_difference(10, float('nan')))


class ModifiedDietzTests(unittest.TestCase):
    def test_mid_period_contribution_is_not_counted_as_profit(self):
        result = modified_dietz_metrics(
            1000, 1150,
            [(date(2026, 1, 16), -100)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        self.assertAlmostEqual(100, result["net_contributions"])
        self.assertAlmostEqual(50, result["profit"])
        self.assertAlmostEqual(1050, result["return_denominator"])
        self.assertAlmostEqual(50 / 1050 * 100, result["return_pct"])

    def test_mid_period_withdrawal_is_not_counted_as_loss(self):
        result = modified_dietz_metrics(
            1000, 850,
            [(date(2026, 1, 16), 200)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        self.assertAlmostEqual(-200, result["net_contributions"])
        self.assertAlmostEqual(50, result["profit"])
        self.assertAlmostEqual(900, result["return_denominator"])
        self.assertAlmostEqual(50 / 900 * 100, result["return_pct"])

    def test_internal_switches_are_zero_external_cashflow(self):
        result = modified_dietz_metrics(
            5000, 5250, [(date(2026, 1, 15), 0.0)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        self.assertEqual(0.0, result["net_contributions"])
        self.assertEqual(250.0, result["profit"])
        self.assertEqual(5.0, result["return_pct"])

    def test_flow_on_first_day_gets_full_weight_and_end_day_zero_weight(self):
        first = modified_dietz_metrics(
            1000, 1100, [(date(2026, 1, 1), -100)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        last = modified_dietz_metrics(
            1000, 1100, [(date(2026, 1, 31), -100)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        self.assertAlmostEqual(1100, first["return_denominator"])
        self.assertAlmostEqual(1000, last["return_denominator"])

    def test_non_positive_denominator_has_no_percentage(self):
        result = modified_dietz_metrics(
            0, 100, [(date(2026, 1, 31), -100)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        self.assertAlmostEqual(0, result["return_denominator"])
        self.assertIsNone(result["return_pct"])

    def test_non_finite_inputs_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            modified_dietz_metrics(math.nan, 10, [], date(2026, 1, 1), date(2026, 1, 31))
        with self.assertRaisesRegex(ValueError, "finite"):
            modified_dietz_metrics(10, 10, [(date(2026, 1, 2), math.inf)], date(2026, 1, 1), date(2026, 1, 31))

    def test_out_of_period_flows_are_ignored(self):
        result = modified_dietz_metrics(
            1000, 1100,
            [(date(2025, 12, 31), -500), (date(2026, 2, 1), 500)],
            date(2026, 1, 1), date(2026, 1, 31),
        )
        self.assertEqual(0.0, result["net_contributions"])
        self.assertEqual(100.0, result["profit"])
        self.assertEqual(10.0, result["return_pct"])


class _FakeDB:
    def __init__(self, holdings, transactions):
        self.holdings = holdings
        self.txns = transactions

    def all_funds(self, profile_id=None):
        if profile_id is None:
            return list(self.holdings)
        return [h for h in self.holdings if int(h["profile_id"]) == int(profile_id)]

    def transactions(self, holding_id):
        return list(self.txns.get(int(holding_id), []))


class _FakeTracker:
    def __init__(self, holdings, transactions, today, start, nav_entries, snapshots, fail_build=None):
        self.db = _FakeDB(holdings, transactions)
        self.today = today
        self.start = start
        self.nav_entries = nav_entries
        self.snapshots = snapshots
        self.fail_build = set(fail_build or [])
        self.build_calls = []

    def local_today(self):
        return self.today

    def graph_period_range(self, holding_id, period):
        return self.start, self.today

    def ensure_graph_nav_history(self, code, start, end):
        return None

    def graph_nav_entries(self, code, start, end):
        return list(self.nav_entries.get(str(code), []))

    def graph_snapshots(self, holding_id, start, end):
        return [dict(row) for row in self.snapshots.get(int(holding_id), [])
                if start.isoformat() <= row["snapshot_date"] <= end.isoformat()]

    def build_graph_snapshots(self, holding_id, start, end):
        self.build_calls.append(int(holding_id))
        if int(holding_id) in self.fail_build:
            raise RuntimeError("synthetic snapshot failure")
        # These tests can use the supplied snapshot rows as the rebuilt rows.
        return None


def _fund(holding_id, profile_id, code, units=100):
    return {
        "id": holding_id, "profile_id": profile_id,
        "scheme_code": code, "scheme_name": f"Fund {holding_id}",
        "units": units, "initial_date": None,
    }


def _tx(txn_type, txn_date, cashflow, units, amount=1000, row_id=1):
    return {
        "id": row_id, "txn_type": txn_type, "txn_date": txn_date,
        "amount": amount, "cashflow": cashflow, "units": units,
    }


def _snapshot(day, units, value):
    return {
        "snapshot_date": day, "units_held": units,
        "invested_amount": value, "value": value,
    }


class PositionUnitSignTests(unittest.TestCase):
    def test_legacy_switch_in_and_switch_out_unit_signs_are_normalized(self):
        from portfolio_monthly import position_unit_delta

        self.assertEqual(20.0, position_unit_delta("switch_in", 20.0))
        self.assertEqual(20.0, position_unit_delta("switch_in", -20.0))
        self.assertEqual(-20.0, position_unit_delta("switch_out", 20.0))
        self.assertEqual(-20.0, position_unit_delta("switch_out", -20.0))
        self.assertEqual(-5.0, position_unit_delta("adjustment", -5.0))


class PortfolioMonthlyDatasetTests(unittest.TestCase):
    def test_profile_dataset_aggregates_all_holdings_and_cashflow_adjusts_sip(self):
        holdings = [_fund(1, 1, "100001", 150), _fund(2, 1, "100002", 200), _fund(3, 2, "100003", 900)]
        transactions = {
            1: [_tx("initial", "2025-12-10", -1000, 100, 1000, 1),
                _tx("sip", "2026-01-16", -500, 50, 500, 2)],
            2: [_tx("initial", "2025-12-10", -2000, 200, 2000, 1)],
            3: [_tx("initial", "2025-12-10", -9000, 900, 9000, 1)],
        }
        market_dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {code: [(d, 10.0) for d in market_dates] for code in ("100001", "100002")}
        snapshots = {
            1: [_snapshot("2025-12-31", 100, 1000), _snapshot("2026-01-15", 100, 1100), _snapshot("2026-01-31", 150, 1800)],
            2: [_snapshot("2025-12-31", 200, 2000), _snapshot("2026-01-15", 200, 2000), _snapshot("2026-01-31", 200, 2200)],
        }
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)

        result = generate_dataset(tracker, 1, "1m")
        self.assertEqual(2, result["holding_count"])
        self.assertEqual(1, len(result["months"]))
        month = result["months"][0]
        self.assertTrue(month["data_complete"])
        self.assertEqual("MTD", month["tag"])
        self.assertAlmostEqual(3000, month["opening_value"])
        self.assertAlmostEqual(4000, month["closing_value"])
        self.assertAlmostEqual(500, month["net_contributions"])
        self.assertAlmostEqual(500, month["profit"])
        self.assertAlmostEqual(500 / 3250 * 100, month["return_pct"])
        self.assertAlmostEqual(4000, result["latest_portfolio_value"])
        self.assertEqual("2026-01-31", result["latest_valuation_date"])

    def test_latest_portfolio_value_uses_one_common_cutoff_date(self):
        holdings = [_fund(1, 1, "100001", 100), _fund(2, 1, "100002", 200)]
        transactions = {
            1: [_tx("initial", "2025-12-10", -1000, 100)],
            2: [_tx("initial", "2025-12-10", -2000, 200)],
        }
        market_dates = [date(2025, 12, 31), date(2026, 1, 28), date(2026, 1, 30), date(2026, 1, 31)]
        nav_entries = {
            "100001": [(d, 10.0) for d in market_dates],
            "100002": [(d, 10.0) for d in market_dates if d < date(2026, 1, 31)],
        }
        snapshots = {
            1: [_snapshot("2025-12-31", 100, 1000), _snapshot("2026-01-28", 100, 1050),
                _snapshot("2026-01-30", 100, 1080), _snapshot("2026-01-31", 100, 1100)],
            2: [_snapshot("2025-12-31", 200, 2000), _snapshot("2026-01-28", 200, 2050),
                _snapshot("2026-01-30", 200, 2100)],
        }
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)

        result = generate_dataset(tracker, 1, "1m")
        self.assertEqual("2026-01-30", result["latest_valuation_date"])
        self.assertAlmostEqual(3180, result["latest_portfolio_value"])

    def test_all_investors_mode_includes_other_profiles(self):
        holdings = [_fund(1, 1, "100001"), _fund(2, 2, "100002")]
        transactions = {
            1: [_tx("initial", "2025-12-10", -1000, 100)],
            2: [_tx("initial", "2025-12-10", -2000, 100)],
        }
        dates = [date(2025, 12, 31), date(2026, 1, 31)]
        nav_entries = {code: [(d, 10.0) for d in dates] for code in ("100001", "100002")}
        snapshots = {
            1: [_snapshot("2025-12-31", 100, 1000), _snapshot("2026-01-31", 100, 1100)],
            2: [_snapshot("2025-12-31", 100, 2000), _snapshot("2026-01-31", 100, 2200)],
        }
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)

        result = generate_dataset(tracker, None, "1m")
        self.assertEqual(2, result["holding_count"])
        self.assertEqual(3300, result["months"][0]["closing_value"])

    def test_missing_active_holding_history_suppresses_month_values(self):
        holdings = [_fund(1, 1, "100001")]
        transactions = {1: [_tx("initial", "2025-12-10", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 31)]
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1),
            {"100001": [(d, 10.0) for d in dates]}, {}, fail_build={1},
        )

        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertFalse(month["data_complete"])
        self.assertIsNone(month["opening_value"])
        self.assertIsNone(month["closing_value"])
        self.assertIsNone(month["profit"])
        self.assertIsNone(month["return_pct"])
        self.assertTrue(any("Fund 1" in warning for warning in result["warnings"]))

    def test_current_units_mismatch_does_not_suppress_historical_month(self):
        holdings = [_fund(1, 1, "100001", units=125)]
        transactions = {1: [_tx("initial", "2025-12-10", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 100.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 10000),
            _snapshot("2026-01-31", 100, 11000),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertTrue(month["data_complete"])
        self.assertAlmostEqual(11000, month["closing_value"])
        warning = next(w for w in result["warnings"] if "differ from transaction-ledger reconstruction" in w)
        self.assertIn("estimated value difference ₹2,500.00", warning)

    def test_reconciliation_warning_is_suppressed_at_or_below_1000_rupees(self):
        holdings = [_fund(1, 1, "100001", units=110)]
        transactions = {1: [_tx("initial", "2025-12-10", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 100.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 10000),
            _snapshot("2026-01-31", 100, 11000),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "1m")
        self.assertTrue(result["months"][0]["data_complete"])
        self.assertFalse(any("current holding units differ from transaction-ledger reconstruction" in warning
                             for warning in result["warnings"]))

    def test_reconciliation_warning_is_shown_above_1000_rupees(self):
        holdings = [_fund(1, 1, "100001", units=110.0001)]
        transactions = {1: [_tx("initial", "2025-12-10", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 100.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 10000),
            _snapshot("2026-01-31", 100, 11000),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "1m")
        warning = next(w for w in result["warnings"]
                       if "current holding units differ from transaction-ledger reconstruction" in w)
        self.assertIn("difference 10.000100 units", warning)
        self.assertIn("estimated value difference ₹1,000.01", warning)
        self.assertTrue(result["months"][0]["data_complete"])

    def test_unreconciled_active_ledger_does_not_treat_pre_transaction_months_as_zero(self):
        holdings = [_fund(1, 1, "100001", units=125)]
        transactions = {1: [_tx("sip", "2026-01-15", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 0, 0),
            _snapshot("2026-01-15", 100, 1000),
            _snapshot("2026-01-31", 100, 1100),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2025, 12, 1), nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "inception")
        self.assertTrue(all(not month["data_complete"] for month in result["months"]))
        self.assertTrue(all(month["profit"] is None for month in result["months"]))

    def test_recent_unvalued_transaction_only_suppresses_affected_month(self):
        holdings = [_fund(1, 1, "100001", units=150)]
        holdings[0]["initial_date"] = "2025-12-10"
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            _tx("sip", "2026-01-20", -500, 50, row_id=2),
        ]}
        dates = [date(2025, 11, 28), date(2025, 12, 31), date(2026, 1, 15)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-11-28", 0, 0),
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 100, 1100),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2025, 12, 1), nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "inception")
        december = next(month for month in result["months"] if month["month_key"] == "2025-12")
        january = next(month for month in result["months"] if month["month_key"] == "2026-01")
        self.assertTrue(december["data_complete"])
        self.assertAlmostEqual(0.0, december["profit"])
        self.assertFalse(january["data_complete"])
        self.assertIsNone(january["profit"])
        self.assertTrue(any("Jan 2026" in warning for warning in result["warnings"]))

    def test_first_month_is_partial_and_current_month_is_mtd(self):
        holdings = [_fund(1, 1, "100001")]
        transactions = {1: [_tx("initial", "2025-12-01", -1000, 100)]}
        dates = [date(2026, 1, 14), date(2026, 1, 31), date(2026, 2, 27)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2026-01-14", 100, 1000),
            _snapshot("2026-01-31", 100, 1100),
            _snapshot("2026-02-27", 100, 1200),
        ]}
        tracker = _FakeTracker(holdings, transactions, date(2026, 2, 28), date(2026, 1, 15), nav_entries, snapshots)

        result = generate_dataset(tracker, 1, "30d")
        self.assertEqual(["Partial", "MTD"], [m["tag"] for m in result["months"]])

    def test_synthetic_initial_without_initial_date_suppresses_affected_month(self):
        holdings = [_fund(1, 1, "100001", 100)]
        transactions = {1: [_tx("initial", "2026-01-15", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 0, 0),
            _snapshot("2026-01-15", 100, 1000),
            _snapshot("2026-01-31", 100, 1100),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertFalse(month["data_complete"])
        self.assertIsNone(month["net_contributions"])
        self.assertFalse(month["cashflow_complete"])
        self.assertIsNone(month["profit"])
        self.assertIsNone(month["return_pct"])
        self.assertTrue(any("synthetic initial holding record" in w for w in result["warnings"]))

    def test_initial_with_valid_initial_date_is_counted_as_external_cashflow(self):
        holdings = [_fund(1, 1, "100001", 100)]
        holdings[0]["initial_date"] = "2026-01-15"
        transactions = {1: [_tx("initial", "2026-01-15", -1000, 100)]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 0, 0),
            _snapshot("2026-01-15", 100, 1000),
            _snapshot("2026-01-31", 100, 1100),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots,
        )

        month = generate_dataset(tracker, 1, "1m")["months"][0]
        self.assertTrue(month["data_complete"])
        self.assertAlmostEqual(1000, month["net_contributions"])
        self.assertAlmostEqual(100, month["profit"])
        self.assertIsNotNone(month["return_pct"])

    def test_invalid_external_cashflows_suppress_month_without_partial_return(self):
        invalid_values = [None, "", "not-a-number", float("nan"), float("inf"), float("-inf")]
        for invalid_value in invalid_values:
            with self.subTest(cashflow=invalid_value):
                holdings = [_fund(1, 1, "100001", 110)]
                transactions = {1: [
                    _tx("initial", "2025-12-10", -1000, 100, row_id=1),
                    _tx("buy", "2026-01-15", invalid_value, 10, amount=100, row_id=2),
                ]}
                dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
                nav_entries = {"100001": [(d, 10.0) for d in dates]}
                snapshots = {1: [
                    _snapshot("2025-12-31", 100, 1000),
                    _snapshot("2026-01-15", 110, 1100),
                    _snapshot("2026-01-31", 110, 1100),
                ]}
                tracker = _FakeTracker(
                    holdings, transactions, date(2026, 1, 31), date(2026, 1, 1),
                    nav_entries, snapshots,
                )

                month = generate_dataset(tracker, 1, "1m")["months"][0]
                self.assertFalse(month["data_complete"])
                self.assertIsNone(month["opening_value"])
                self.assertIsNone(month["closing_value"])
                self.assertIsNone(month["net_contributions"])
                self.assertIsNone(month["profit"])
                self.assertIsNone(month["return_pct"])

    def test_missing_external_cashflow_field_suppresses_month(self):
        holdings = [_fund(1, 1, "100001", 110)]
        initial = _tx("initial", "2025-12-10", -1000, 100, row_id=1)
        purchase = _tx("buy", "2026-01-15", -100, 10, amount=100, row_id=2)
        purchase.pop("cashflow")
        transactions = {1: [initial, purchase]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 110, 1100),
            _snapshot("2026-01-31", 110, 1100),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1),
            nav_entries, snapshots,
        )

        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertFalse(month["data_complete"])
        self.assertIsNone(month["net_contributions"])
        self.assertIsNone(month["profit"])
        self.assertTrue(any("cashflow is missing, invalid, non-finite or inconsistent" in w for w in result["warnings"]))

    def test_zero_external_cashflow_is_a_valid_numeric_value(self):
        holdings = [_fund(1, 1, "100001", 110)]
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            _tx("adjustment", "2026-01-15", 0.0, 10, amount=100, row_id=2),
        ]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 110, 1100),
            _snapshot("2026-01-31", 110, 1100),
        ]}
        tracker = _FakeTracker(
            holdings, transactions, date(2026, 1, 31), date(2026, 1, 1),
            nav_entries, snapshots,
        )

        month = generate_dataset(tracker, 1, "1m")["months"][0]
        self.assertTrue(month["data_complete"])
        self.assertEqual(0, month["net_contributions"])
        self.assertAlmostEqual(100, month["profit"])
        self.assertAlmostEqual(10, month["return_pct"])

    def test_zero_purchase_cashflow_suppresses_month_when_principal_is_nonzero(self):
        holdings = [_fund(1, 1, "100001", 110)]
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            _tx("buy", "2026-01-15", 0, 10, amount=100, row_id=2),
        ]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 110, 1100),
            _snapshot("2026-01-31", 110, 1100),
        ]}
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)
        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertFalse(month["data_complete"])
        self.assertIsNone(month["profit"])
        self.assertIsNone(month["net_contributions"])
        self.assertTrue(any("purchase/SIP cashflow must be negative" in w for w in result["warnings"]))

    def test_positive_purchase_cashflow_suppresses_month(self):
        holdings = [_fund(1, 1, "100001", 110)]
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            _tx("buy", "2026-01-15", 100, 10, amount=100, row_id=2),
        ]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 110, 1100),
            _snapshot("2026-01-31", 110, 1100),
        ]}
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)
        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertFalse(month["data_complete"])
        self.assertIsNone(month["profit"])
        self.assertIsNone(month["net_contributions"])
        self.assertTrue(any("purchase/SIP cashflow must be negative when principal or charges are non-zero" in w for w in result["warnings"]))

    def test_legacy_imported_adjustment_zero_without_source_metadata_suppresses_month(self):
        holdings = [_fund(1, 1, "100001", 110)]
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            {**_tx("adjustment", "2026-01-15", 0, 10, amount=100, row_id=2), "source": "import"},
        ]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 110, 1100),
            _snapshot("2026-01-31", 110, 1100),
        ]}
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)
        result = generate_dataset(tracker, 1, "1m")
        month = result["months"][0]
        self.assertFalse(month["data_complete"])
        self.assertIsNone(month["net_contributions"])
        self.assertIsNone(month["profit"])
        self.assertTrue(any("legacy imported adjustment" in w for w in result["warnings"]))

    def test_explicit_imported_zero_adjustment_is_preserved(self):
        holdings = [_fund(1, 1, "100001", 110)]
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            {**_tx("adjustment", "2026-01-15", 0, 10, amount=100, row_id=2), "source": "import", "raw_type_text": "adjustment"},
        ]}
        dates = [date(2025, 12, 31), date(2026, 1, 15), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [
            _snapshot("2025-12-31", 100, 1000),
            _snapshot("2026-01-15", 110, 1100),
            _snapshot("2026-01-31", 110, 1100),
        ]}
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)
        month = generate_dataset(tracker, 1, "1m")["months"][0]
        self.assertTrue(month["data_complete"])
        self.assertEqual(0, month["net_contributions"])
        self.assertAlmostEqual(100, month["profit"])

    def test_internal_switch_rows_do_not_become_external_cashflows(self):
        holdings = [_fund(1, 1, "100001")]
        transactions = {1: [
            _tx("initial", "2025-12-10", -1000, 100, row_id=1),
            # Even malformed imported cashflow values must not make an internal
            # switch look like an investor withdrawal/contribution.
            _tx("switch_out", "2026-01-12", 200, -20, amount=200, row_id=2),
            _tx("switch_in", "2026-01-12", -200, 20, amount=200, row_id=3),
        ]}
        dates = [date(2025, 12, 31), date(2026, 1, 31)]
        nav_entries = {"100001": [(d, 10.0) for d in dates]}
        snapshots = {1: [_snapshot("2025-12-31", 100, 1000), _snapshot("2026-01-31", 100, 1050)]}
        tracker = _FakeTracker(holdings, transactions, date(2026, 1, 31), date(2026, 1, 1), nav_entries, snapshots)

        month = generate_dataset(tracker, 1, "1m")["months"][0]
        self.assertEqual(0, month["net_contributions"])
        self.assertEqual(50, month["profit"])
        self.assertEqual(5, month["return_pct"])



class ImportedCashflowNormalizationTests(unittest.TestCase):
    def test_purchase_and_sale_defaults_follow_investor_cashflow_sign(self):
        self.assertEqual(-105.0, normalize_imported_cashflow("sip", 100, 5, None))
        self.assertEqual(-105.0, normalize_imported_cashflow("buy", 100, 5, ""))
        self.assertEqual(95.0, normalize_imported_cashflow("sell", 100, 5, None))
        self.assertEqual(-5.0, normalize_imported_cashflow("fee", 5, 0, None))

    def test_adjustment_requires_explicit_cashflow_but_explicit_zero_is_valid(self):
        with self.assertRaisesRegex(ValueError, "require an explicit cashflow"):
            normalize_imported_cashflow("adjustment", 100, 0, None)
        with self.assertRaisesRegex(ValueError, "require an explicit cashflow"):
            normalize_imported_cashflow("adjustment", 100, 0, "   ")
        self.assertEqual(0.0, normalize_imported_cashflow("adjustment", 100, 0, 0))
        self.assertEqual(-100.0, normalize_imported_cashflow("adjustment", 100, 0, -100))
        self.assertEqual(100.0, normalize_imported_cashflow("adjustment", 100, 0, 100))

    def test_explicit_zero_is_rejected_when_transaction_has_nonzero_external_amount(self):
        for kind, amount in (("buy", 100), ("sell", 100), ("fee", 10)):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, "must be"):
                    normalize_imported_cashflow(kind, amount, 0, 0)

    def test_sign_mismatch_is_rejected_for_purchase_sale_and_fee(self):
        cases = [
            ("sip", 100, 0, 100, "purchase/SIP"),
            ("buy", 100, 0, 100, "purchase/SIP"),
            ("sell", 100, 0, -100, "sale/redemption"),
            ("fee", 10, 0, 10, "fee cashflow"),
        ]
        for kind, amount, charges, cashflow, expected in cases:
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, expected):
                    normalize_imported_cashflow(kind, amount, charges, cashflow)

    def test_unknown_transaction_type_is_not_guessed_as_adjustment(self):
        with self.assertRaisesRegex(ValueError, "unsupported transaction type"):
            normalize_imported_cashflow("mystery_type", 100, 0, 0)

    def test_internal_switch_is_always_zero_external_cashflow(self):
        self.assertEqual(0.0, normalize_imported_cashflow("switch_in", 100, 0, 999))
        self.assertEqual(0.0, normalize_imported_cashflow("switch_out", 100, 0, -999))

    def test_non_finite_cashflow_is_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "finite"):
                    normalize_imported_cashflow("buy", 100, 0, value)

if __name__ == "__main__":
    unittest.main()
