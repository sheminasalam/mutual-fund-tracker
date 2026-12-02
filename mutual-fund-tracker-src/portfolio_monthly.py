"""Pure calculations for portfolio-level monthly performance.

Cashflows use the sign convention stored by Mutual Fund Tracker:
negative = investor contribution; positive = withdrawal/redemption.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Iterable


_CASHFLOW_EPSILON = 1e-12
_PURCHASE_TYPES = {"initial", "sip", "buy", "lumpsum"}
_INTERNAL_TRANSFER_TYPES = {"switch_in", "switch_out"}
_EXTERNAL_CASHFLOW_TYPES = _PURCHASE_TYPES | {"sell", "adjustment", "fee"}



# Suppress low-impact unit reconciliation warnings by estimated market value.
# The threshold affects warning visibility only; it never changes ledger math.
RECONCILIATION_WARNING_THRESHOLD_VALUE = 1000.0


def reconciliation_value_difference(unit_difference, nav):
    """Return the estimated rupee impact of a unit mismatch, or None if unpriceable."""
    try:
        units = abs(float(unit_difference))
        price = float(nav)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(units) or not math.isfinite(price) or price <= 0:
        return None
    value = units * price
    return value if math.isfinite(value) else None

def position_unit_delta(txn_type, units) -> float:
    """Return a signed holding-unit change, tolerating legacy import signs.

    Purchases and switch-ins add units; sales and switch-outs remove units.
    Adjustment rows retain their explicitly signed unit delta.
    """
    kind = str(txn_type or "").strip().lower()
    value = float(units or 0.0)
    if kind in _PURCHASE_TYPES | {"switch_in"}:
        return abs(value)
    if kind in {"sell", "switch_out"}:
        return -abs(value)
    if kind == "adjustment":
        return value
    return 0.0


def normalize_imported_cashflow(txn_type, amount, charges=0.0, raw_cashflow=None) -> float:
    """Return a normalized external cashflow or reject an ambiguous import row.

    Purchase/SIP, sale and fee rows have deterministic default cashflows matching
    Database.add_transaction(). An adjustment is intentionally ambiguous, so it
    must carry an explicit cashflow (zero is valid only when explicitly supplied).
    Internal switches are always zero external portfolio cashflow.
    """
    kind = str(txn_type or "").strip().lower()
    if kind in _INTERNAL_TRANSFER_TYPES:
        return 0.0
    if kind not in _EXTERNAL_CASHFLOW_TYPES:
        raise ValueError(f"unsupported transaction type {kind or '(missing)'}")

    try:
        amount_value = float(amount or 0.0)
        charges_value = float(charges or 0.0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("transaction amount and charges must be numeric") from exc
    if not math.isfinite(amount_value) or not math.isfinite(charges_value):
        raise ValueError("transaction amount and charges must be finite")
    if charges_value < -_CASHFLOW_EPSILON:
        raise ValueError("transaction charges cannot be negative")

    provided = raw_cashflow is not None and not (
        isinstance(raw_cashflow, str) and not raw_cashflow.strip()
    )
    if not provided:
        if kind == "adjustment":
            raise ValueError("adjustment transactions require an explicit cashflow; use 0 only when it is intentionally non-cash")
        if kind in _PURCHASE_TYPES:
            cashflow = -(abs(amount_value) + charges_value)
        elif kind == "sell":
            cashflow = abs(amount_value) - charges_value
        elif kind == "fee":
            cashflow = -abs(amount_value)
        else:  # guarded above; kept defensive for future transaction types
            raise ValueError(f"no safe default cashflow for transaction type {kind}")
    else:
        try:
            cashflow = float(raw_cashflow)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("cashflow must be numeric") from exc

    if not math.isfinite(cashflow):
        raise ValueError("cashflow must be finite")
    if kind in _PURCHASE_TYPES:
        expected_outflow = abs(amount_value) + charges_value
        if cashflow > _CASHFLOW_EPSILON or (
            expected_outflow > _CASHFLOW_EPSILON and cashflow >= -_CASHFLOW_EPSILON
        ):
            raise ValueError("purchase/SIP cashflow must be negative when principal or charges are non-zero")
    if kind == "sell":
        expected_proceeds = abs(amount_value) - charges_value
        if cashflow < -_CASHFLOW_EPSILON or (
            expected_proceeds > _CASHFLOW_EPSILON and cashflow <= _CASHFLOW_EPSILON
        ):
            raise ValueError("sale/redemption cashflow must be positive when net proceeds are non-zero")
    if kind == "fee":
        if cashflow > _CASHFLOW_EPSILON or (
            abs(amount_value) > _CASHFLOW_EPSILON and cashflow >= -_CASHFLOW_EPSILON
        ):
            raise ValueError("fee cashflow must be negative when the fee amount is non-zero")
    return cashflow


def validate_recorded_cashflow(txn_type, amount, charges=0.0, raw_cashflow=None) -> float:
    """Validate an already-persisted ledger cashflow without inventing a default."""
    if raw_cashflow is None or (isinstance(raw_cashflow, str) and not raw_cashflow.strip()):
        raise ValueError("cashflow is missing")
    return normalize_imported_cashflow(txn_type, amount, charges, raw_cashflow)


def modified_dietz_metrics(
    opening_value: float,
    closing_value: float,
    cashflows: Iterable[tuple[date, float]],
    period_start: date,
    period_end: date,
) -> dict[str, float | None]:
    """Calculate cashflow-adjusted profit and Modified Dietz return.

    The weights are calendar-day weights. A flow on the first day has weight
    1.0; a flow on the ending valuation day has weight 0.0. This function does
    not decide whether historical valuations are complete; callers must only
    invoke it when both portfolio values are reliable.
    """
    if not isinstance(period_start, date) or not isinstance(period_end, date):
        raise ValueError("period_start and period_end must be dates")
    if period_end < period_start:
        raise ValueError("period_end must not precede period_start")

    opening = float(opening_value)
    closing = float(closing_value)
    if not math.isfinite(opening) or not math.isfinite(closing):
        raise ValueError("opening and closing values must be finite")
    if opening < -1e-9 or closing < -1e-9:
        raise ValueError("portfolio values cannot be negative")
    opening = max(0.0, opening)
    closing = max(0.0, closing)

    flow_total = 0.0
    weighted_contributions = 0.0
    elapsed_days = (period_end - period_start).days
    for raw_date, raw_cashflow in cashflows:
        if not isinstance(raw_date, date):
            raise ValueError("cashflow dates must be dates")
        amount = float(raw_cashflow)
        if not math.isfinite(amount):
            raise ValueError("cashflows must be finite")
        # Only flows inside this measurement interval are eligible.
        if raw_date < period_start or raw_date > period_end:
            continue
        flow_total += amount
        if elapsed_days > 0:
            weight = (period_end - raw_date).days / elapsed_days
        else:
            # A zero-length interval has no elapsed investment time.
            weight = 0.0
        weight = min(1.0, max(0.0, weight))
        weighted_contributions += (-amount) * weight

    net_contributions = -flow_total
    profit = closing - opening - net_contributions
    denominator = opening + weighted_contributions
    return_pct = (profit / denominator * 100.0) if denominator > 1e-12 else None

    if not math.isfinite(profit):
        raise ValueError("calculated profit is not finite")
    if return_pct is not None and not math.isfinite(return_pct):
        return_pct = None

    return {
        "opening_value": opening,
        "closing_value": closing,
        "net_contributions": net_contributions,
        "profit": profit,
        "return_denominator": denominator,
        "return_pct": return_pct,
    }


def _as_date(value) -> date | None:
    if isinstance(value, date):
        return value
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def generate_dataset(tracker, profile_id, period, concurrency: int = 4) -> dict:
    """Build an all-holdings monthly series using the tracker's NAV/snapshot cache.

    The tracker object is intentionally passed in instead of importing ``app``;
    this avoids a circular import and makes the financial/data logic testable.
    """
    from bisect import bisect_right
    from concurrent.futures import ThreadPoolExecutor

    holdings = list(tracker.db.all_funds(profile_id))
    today = tracker.local_today()
    if not holdings:
        return {
            "period": period, "start_date": today.isoformat(),
            "end_date": today.isoformat(), "holding_count": 0,
            "months": [], "warnings": [],
        }

    starts = []
    for fund in holdings:
        try:
            fund_start, _ = tracker.graph_period_range(fund["id"], period)
            starts.append(fund_start)
        except Exception as exc:
            raise RuntimeError(f"Unable to determine history period for {fund['scheme_name']}: {exc}") from exc
    start_date = min(starts) if starts else today
    history_start = start_date - timedelta(days=60)
    warnings = []

    # Fetch once per unique AMFI scheme, with a buffer for previous-month close.
    unique_schemes = {}
    for fund in holdings:
        code = str(fund["scheme_code"] or "").strip()
        if code:
            unique_schemes[code] = code
    if unique_schemes:
        with ThreadPoolExecutor(max_workers=max(1, min(int(concurrency or 4), len(unique_schemes)))) as pool:
            futures = [pool.submit(tracker.ensure_graph_nav_history, code, history_start, today)
                       for code in unique_schemes.values()]
            for future in futures:
                try:
                    future.result()
                except Exception as exc:
                    warnings.append(f"Monthly portfolio NAV history fetch failed: {exc}")

    position_transaction_types = {
        "initial", "sip", "buy", "lumpsum", "sell",
        "switch_in", "switch_out", "adjustment",
    }
    prepared = []
    for fund in holdings:
        name = str(fund["scheme_name"] or f"Holding {fund['id']}")
        code = str(fund["scheme_code"] or "").strip()
        transactions = []
        for raw_tx in tracker.db.transactions(fund["id"]):
            tx = dict(raw_tx)
            tx_date = _as_date(tx.get("txn_date"))
            if tx_date:
                tx["_date"] = tx_date
                transactions.append(tx)
        transactions.sort(key=lambda item: (item["_date"], int(item.get("id") or 0)))
        position_transactions = [
            tx for tx in transactions
            if str(tx.get("txn_type") or "").strip().lower() in position_transaction_types
            and abs(float(tx.get("units") or 0.0)) > 1e-12
        ]
        current_units = float(fund["units"] or 0.0)
        untracked_current_units = (
            abs(current_units) > 1e-9 and not position_transactions
        )
        first_position_transaction_date = min(
            (tx["_date"] for tx in position_transactions), default=None
        )
        ledger_reconciliation_mismatch = False
        history_error = None
        snapshots = []
        try:
            if not code:
                raise RuntimeError("holding has no AMFI scheme code")
            nav_entries = tracker.graph_nav_entries(code, history_start, today)
            expected_dates = [d.isoformat() for d, _ in nav_entries if d]
            snapshots = tracker.graph_snapshots(fund["id"], history_start, today)
            snapshot_dates = [str(row["snapshot_date"]) for row in snapshots]
            # Compare actual market dates, not the calendar-range endpoints.
            if snapshot_dates != expected_dates:
                tracker.build_graph_snapshots(fund["id"], history_start, today)
                snapshots = tracker.graph_snapshots(fund["id"], history_start, today)
                snapshot_dates = [str(row["snapshot_date"]) for row in snapshots]
            if not expected_dates:
                raise RuntimeError("no historical NAV records are available in the requested period")
            if snapshot_dates != expected_dates:
                raise RuntimeError("historical portfolio snapshots are incomplete")
            # Older imported ledgers may store switch-in/out units with either
            # sign. Rebuild once when the cached snapshot does not reconcile so
            # snapshots created by pre-fix transition logic are refreshed.
            def expected_units_from_latest_snapshot(snapshot_rows):
                latest_units = float(snapshot_rows[-1]["units_held"] or 0.0)
                latest_date = date.fromisoformat(str(snapshot_rows[-1]["snapshot_date"]))
                expected_units = latest_units
                for transaction in position_transactions:
                    if not latest_date < transaction["_date"] <= today:
                        continue
                    kind = str(transaction.get("txn_type") or "").strip().lower()
                    delta = float(transaction.get("units") or 0.0)
                    expected_units += position_unit_delta(kind, delta)
                return expected_units

            current_holding_units = float(fund["units"] or 0.0)
            units_tolerance = max(1e-5, abs(current_holding_units) * 1e-6)
            expected_current_units = expected_units_from_latest_snapshot(snapshots)
            if abs(expected_current_units - current_holding_units) > units_tolerance:
                # The existing cache may have been produced by the older switch
                # sign handling. Rebuild derived snapshots once from the ledger.
                tracker.build_graph_snapshots(fund["id"], history_start, today)
                refreshed_snapshots = tracker.graph_snapshots(fund["id"], history_start, today)
                refreshed_dates = [str(row["snapshot_date"]) for row in refreshed_snapshots]
                if refreshed_dates != expected_dates:
                    raise RuntimeError("historical portfolio snapshots are incomplete after refresh")
                snapshots = refreshed_snapshots
                expected_current_units = expected_units_from_latest_snapshot(snapshots)

            if abs(expected_current_units - current_holding_units) > units_tolerance:
                # A current holding can be corrected from an external statement
                # without a matching historic transaction. That discrepancy is
                # diagnostic, but it must not erase valuations after known ledger
                # history begins. Months before the first known position record
                # remain incomplete because the opening position is unknown.
                ledger_reconciliation_mismatch = True
                reconciliation_difference = abs(expected_current_units - current_holding_units)
                # Keep the internal mismatch flag for historical completeness checks, but
                # base the user-facing warning threshold on estimated rupee impact. The
                # latest NAV prices the difference; it does not alter ledger calculations.
                latest_nav_entry = None
                for nav_date, nav_value in reversed(nav_entries):
                    try:
                        candidate_nav = float(nav_value)
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if math.isfinite(candidate_nav) and candidate_nav > 0:
                        latest_nav_entry = (nav_date, candidate_nav)
                        break
                reconciliation_nav = latest_nav_entry[1] if latest_nav_entry else None
                reconciliation_nav_date = (
                    str(latest_nav_entry[0]) if latest_nav_entry and latest_nav_entry[0]
                    else None
                )
                reconciliation_value = reconciliation_value_difference(
                    reconciliation_difference, reconciliation_nav
                )
                if (reconciliation_value is None
                        or reconciliation_value > RECONCILIATION_WARNING_THRESHOLD_VALUE):
                    value_detail = (
                        f"estimated value difference ₹{reconciliation_value:,.2f} "
                        f"at NAV ₹{reconciliation_nav:,.4f}"
                        + (f" dated {reconciliation_nav_date}" if reconciliation_nav_date else "")
                        if reconciliation_value is not None
                        else "estimated value difference unavailable because a valid latest NAV is unavailable"
                    )
                    warnings.append(
                        f"{name}: current holding units differ from transaction-ledger reconstruction "
                        f"({expected_current_units:.6f} ledger vs {current_holding_units:.6f} recorded; "
                        f"difference {reconciliation_difference:.6f} units; {value_detail}); "
                        "historical monthly values use the transaction ledger"
                    )
        except Exception as exc:
            history_error = str(exc)
            warnings.append(f"{name}: monthly valuation history unavailable ({history_error})")
            snapshots = []

        snapshot_dates = [str(row["snapshot_date"]) for row in snapshots]
        prepared.append({
            "id": int(fund["id"]), "name": name,
            "transactions": transactions,
            "position_transactions": position_transactions,
            "untracked_current_units": untracked_current_units,
            "current_units": current_units,
            "ledger_reconciliation_mismatch": ledger_reconciliation_mismatch,
            "first_position_transaction_date": first_position_transaction_date,
            # Match build_portfolio(): an initial transaction without an
            # initial_date is a synthetic opening-balance record, not a dated
            # external investor cashflow.
            "has_initial_date": bool(fund["initial_date"]),
            "snapshot_dates": snapshot_dates,
            "snapshots": snapshots,
            "history_error": history_error,
        })

    def portfolio_value_as_of(cutoff_date):
        """Return complete portfolio value as of cutoff, or None if incomplete."""
        cutoff_key = cutoff_date.isoformat()
        total_value = 0.0
        missing = []
        for item in prepared:
            if item["untracked_current_units"]:
                missing.append(item["name"])
                continue
            prior_position_transactions = [
                tx for tx in item["position_transactions"] if tx["_date"] <= cutoff_date
            ]
            if (item["ledger_reconciliation_mismatch"]
                    and item["first_position_transaction_date"] is not None
                    and cutoff_date < item["first_position_transaction_date"]):
                missing.append(item["name"])
                continue
            if item["history_error"]:
                # A failed ledger reconciliation makes every period unsafe when
                # the holding has an active position or any recorded position
                # history. Do not silently treat pre-first-record months as zero.
                if abs(item["current_units"]) > 1e-9 or item["position_transactions"]:
                    missing.append(item["name"])
                continue
            dates = item["snapshot_dates"]
            index = bisect_right(dates, cutoff_key) - 1
            if index < 0:
                if prior_position_transactions:
                    missing.append(item["name"])
                continue
            snapshot_date = date.fromisoformat(dates[index])
            snapshot = item["snapshots"][index]
            snapshot_units = float(snapshot["units_held"] or 0.0)
            # A position with no recent NAV cannot safely be valued. Ordinary
            # weekends/holidays remain inside this conservative ten-day limit.
            if snapshot_units > 1e-9 and (cutoff_date - snapshot_date).days > 10:
                missing.append(item["name"])
                continue
            # A transaction after the last available NAV is not reflected in this
            # snapshot; do not silently value the position using stale units.
            changed_after_snapshot = any(
                tx["_date"] > snapshot_date and tx["_date"] <= cutoff_date
                for tx in item["position_transactions"]
            )
            if changed_after_snapshot:
                missing.append(item["name"])
                continue
            try:
                value = float(snapshot["value"])
            except (TypeError, ValueError, KeyError, IndexError):
                missing.append(item["name"])
                continue
            if not math.isfinite(value) or value < -1e-8:
                missing.append(item["name"])
                continue
            total_value += max(0.0, value)
        return (None if missing else total_value), missing

    months = []
    month_cursor = date(start_date.year, start_date.month, 1)
    while month_cursor <= today:
        if month_cursor.month == 12:
            next_month = date(month_cursor.year + 1, 1, 1)
        else:
            next_month = date(month_cursor.year, month_cursor.month + 1, 1)
        month_end = next_month - timedelta(days=1)
        period_start = max(start_date, month_cursor)
        period_end = min(month_end, today)

        opening_value, opening_missing = portfolio_value_as_of(period_start - timedelta(days=1))
        closing_value, closing_missing = portfolio_value_as_of(period_end)
        flows = []
        synthetic_initial_names = []
        invalid_cashflow_records = []
        external_cashflow_types = {"initial", "sip", "buy", "lumpsum", "sell", "adjustment", "fee"}
        for item in prepared:
            for tx in item["transactions"]:
                if not (period_start <= tx["_date"] <= period_end):
                    continue
                txn_type = str(tx.get("txn_type") or "").strip().lower()
                if txn_type == "initial" and not item["has_initial_date"]:
                    # This synthetic opening balance still participates in unit
                    # reconstruction, but build_portfolio deliberately excludes
                    # it from dated XIRR cashflows. It cannot safely be treated
                    # as either profit or a weighted investor contribution here.
                    synthetic_initial_names.append(item["name"])
                    continue
                if txn_type in {"switch_in", "switch_out"}:
                    # Fund-to-fund switches are transfers within the portfolio,
                    # never external investor cashflows; ledger cashflow values
                    # on these rows are deliberately ignored.
                    continue
                if txn_type not in external_cashflow_types:
                    invalid_cashflow_records.append(
                        f"{item['name']} (unsupported transaction type {txn_type or 'missing'})"
                    )
                    continue

                raw_cashflow = tx.get("cashflow")
                # Before v1.0.3, imported adjustment rows without a supplied
                # cashflow were silently stored as zero and their raw source type
                # was discarded. A non-zero adjustment amount with no preserved
                # source-type metadata cannot be distinguished from that legacy
                # default, so suppress rather than treating it as an intentional
                # non-cash adjustment.
                legacy_import_adjustment_without_type = (
                    txn_type == "adjustment"
                    and str(tx.get("source") or "").strip().lower() == "import"
                    and not str(tx.get("raw_type_text") or "").strip()
                )
                try:
                    cashflow = validate_recorded_cashflow(
                        txn_type, tx.get("amount", 0.0), tx.get("charges", 0.0), raw_cashflow
                    )
                except ValueError as exc:
                    invalid_cashflow_records.append(
                        f"{item['name']} ({txn_type} transaction #{tx.get('id') or '?'}: {exc})"
                    )
                    continue
                # Amount parsing above has succeeded before this legacy amount check.
                if (legacy_import_adjustment_without_type
                        and abs(float(tx.get("amount") or 0.0)) > _CASHFLOW_EPSILON
                        and abs(cashflow) <= _CASHFLOW_EPSILON):
                    invalid_cashflow_records.append(
                        f"{item['name']} (legacy imported adjustment transaction #{tx.get('id') or '?'})"
                    )
                    continue
                if abs(cashflow) > _CASHFLOW_EPSILON:
                    flows.append((tx["_date"], cashflow))

        # Never publish a partial contribution total if one or more external
        # ledger cashflows could not be parsed and reconciled.
        cashflow_complete = not invalid_cashflow_records and not synthetic_initial_names
        net_contributions = (
            -sum(amount for _, amount in flows) if cashflow_complete else None
        )
        # A synthetic initial transaction inside the measurement interval has no
        # reliable investor-flow date. Suppress that month's result rather than
        # turning the entire seeded position into artificial investment profit.
        valuation_complete = opening_value is not None and closing_value is not None
        complete = valuation_complete and cashflow_complete
        if complete:
            metrics = modified_dietz_metrics(
                opening_value, closing_value, flows, period_start, period_end
            )
        else:
            metrics = {
                "opening_value": None, "closing_value": None,
                "net_contributions": net_contributions,
                "profit": None, "return_pct": None,
            }
            missing_names = sorted(set(opening_missing + closing_missing))
            reasons = []
            if missing_names:
                reasons.append(f"historical valuation is incomplete for {', '.join(missing_names[:5])}")
            if synthetic_initial_names:
                reasons.append(
                    "a synthetic initial holding record has no reliable investment date for "
                    + ", ".join(sorted(set(synthetic_initial_names))[:5])
                )
            if invalid_cashflow_records:
                reasons.append(
                    "external transaction cashflow is missing, invalid, non-finite or inconsistent for "
                    + ", ".join(sorted(set(invalid_cashflow_records))[:5])
                )
            if reasons:
                warnings.append(
                    f"{month_cursor.strftime('%b %Y')}: monthly portfolio result suppressed; "
                    + "; ".join(reasons)
                )

        current_month = month_cursor.year == today.year and month_cursor.month == today.month
        partial_month = period_start > month_cursor
        tag = "MTD" if current_month else ("Partial" if partial_month else None)
        months.append({
            "month_key": month_cursor.strftime("%Y-%m"),
            "label": month_cursor.strftime("%b %Y"),
            "tag": tag,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
            "opening_value": metrics["opening_value"],
            "closing_value": metrics["closing_value"],
            "net_contributions": metrics["net_contributions"],
            "profit": metrics["profit"],
            "return_pct": metrics["return_pct"],
            "cashflow_complete": bool(cashflow_complete),
            "valuation_complete": bool(valuation_complete),
            "data_complete": bool(complete),
        })
        month_cursor = next_month

    # A portfolio-level value is shown above the chart. Use one common cutoff:
    # the oldest latest-snapshot date among the included holdings. Each holding
    # is valued at its last available NAV on or before that cutoff. This prevents
    # a total labelled "as of 30-Nov" from silently mixing a 2-Dec value for one
    # fund with a 30-Nov value for another. If any holding has no snapshot history,
    # suppress the total rather than quietly omit it.
    all_holdings_have_latest_snapshot = all(item["snapshot_dates"] for item in prepared)
    latest_snapshot_dates = [
        date.fromisoformat(item["snapshot_dates"][-1])
        for item in prepared if item["snapshot_dates"]
    ]
    common_valuation_date = min(latest_snapshot_dates) if (
        all_holdings_have_latest_snapshot and latest_snapshot_dates
    ) else None
    if common_valuation_date is not None:
        latest_portfolio_value, _latest_missing = portfolio_value_as_of(common_valuation_date)
    else:
        latest_portfolio_value = None
    latest_valuation_date = (
        common_valuation_date.isoformat()
        if common_valuation_date is not None and latest_portfolio_value is not None
        else None
    )

    warnings = list(dict.fromkeys(warnings))
    return {
        "period": period,
        "start_date": start_date.isoformat(),
        "end_date": today.isoformat(),
        "latest_portfolio_value": latest_portfolio_value,
        "latest_valuation_date": latest_valuation_date,
        "holding_count": len(holdings),
        "months": months,
        "warnings": warnings,
    }
