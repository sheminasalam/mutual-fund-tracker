#!/usr/bin/env python3
import math
import unittest
from portfolio_monthly import normalize_imported_cashflow


class ImportedCashflowRulesTests(unittest.TestCase):
    def test_safe_defaults(self):
        self.assertEqual(-101.25, normalize_imported_cashflow("sip", 100, 1.25, None))
        self.assertEqual(98.75, normalize_imported_cashflow("sell", 100, 1.25, None))
        self.assertEqual(-1.25, normalize_imported_cashflow("fee", 1.25, 0, None))

    def test_adjustment_needs_explicit_cashflow(self):
        for absent in (None, "", "   "):
            with self.subTest(absent=absent):
                with self.assertRaisesRegex(ValueError, "explicit cashflow"):
                    normalize_imported_cashflow("adjustment", 100, 0, absent)
        self.assertEqual(0.0, normalize_imported_cashflow("adjustment", 100, 0, 0))

    def test_transaction_signs(self):
        invalid = [("buy", 100, "purchase/SIP"), ("sip", 1, "purchase/SIP"),
                   ("sell", -100, "sale/redemption"), ("fee", 1, "fee cashflow")]
        for kind, value, message in invalid:
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, message):
                    normalize_imported_cashflow(kind, 100, 0, value)

    def test_zero_cashflow_is_rejected_for_nonzero_purchases_sales_and_fees(self):
        cases = [
            ("buy", 100, 0),
            ("sip", 0, 5),
            ("sell", 100, 0),
            ("fee", 10, 0),
        ]
        for kind, amount, charges in cases:
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, "must be"):
                    normalize_imported_cashflow(kind, amount, charges, 0)

    def test_zero_cashflow_is_valid_for_zero_amount_transaction(self):
        self.assertEqual(0.0, normalize_imported_cashflow("buy", 0, 0, 0))
        self.assertEqual(0.0, normalize_imported_cashflow("sell", 0, 0, 0))
        self.assertEqual(0.0, normalize_imported_cashflow("fee", 0, 0, 0))

    def test_negative_charges_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "charges cannot be negative"):
            normalize_imported_cashflow("buy", 100, -5, None)

    def test_internal_switches_ignore_external_flow_amounts(self):
        self.assertEqual(0.0, normalize_imported_cashflow("switch_in", 100, 0, 500))
        self.assertEqual(0.0, normalize_imported_cashflow("switch_out", 100, 0, -500))

    def test_unknown_type_and_non_finite_values_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsupported transaction type"):
            normalize_imported_cashflow("unknown", 100, 0, 0)
        for value in (math.nan, math.inf, -math.inf):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "finite"):
                    normalize_imported_cashflow("buy", 100, 0, value)


if __name__ == "__main__":
    unittest.main()
