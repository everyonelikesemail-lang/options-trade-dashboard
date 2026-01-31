from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pandas as pd


def _safe_int(x) -> int:
    try:
        return int(x)
    except Exception:
        return 0


def _safe_float(x) -> float:
    try:
        return float(x)
    except Exception:
        return 0.0


def compute_open_positions(option_fills: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Compute open positions using *the same* bottom-to-top (oldest->newest) logic as trade reconstruction.

    Rules (per your spec):
    - Process fills in chronological order from the *oldest* row (bottom of CSV) to newest (top).
    - If we see an STC for a contract BEFORE any BTO for that contract has been seen, ignore that STC.
      (Count it as an 'orphan_stc_before_bto'.)
    - At the end, any contract with net_qty > 0 is an open position.

    Returns:
      (open_positions_df, stats)
      where stats includes orphan STC counts.
    """
    cols = [
        "contract_key", "underlying", "expiration", "option_type", "strike",
        "net_qty", "bto_qty", "stc_qty", "buy_fills", "sell_fills",
        "cashflow_sum", "first_activity_date", "last_activity_date",
    ]

    stats = {"orphan_stc_before_bto": 0}

    if option_fills is None or option_fills.empty:
        return pd.DataFrame(columns=cols), stats

    df = option_fills.copy()

    # Authoritative processing order: _sequence if present, else as-is.
    if "_sequence" in df.columns:
        df = df.sort_values("_sequence", kind="mergesort")
    df = df.reset_index(drop=True)

    # Per-contract running state
    state: Dict[str, Dict[str, Any]] = {}

    for _, r in df.iterrows():
        ck = str(r.get("contract_key", "") or "")
        if not ck:
            continue

        trans = str(r.get("Trans Code", "")).upper()
        qty = _safe_int(r.get("Quantity", 0))
        cash = _safe_float(r.get("cashflow", 0.0))

        if trans not in {"BTO", "STC"} or qty <= 0:
            continue

        s = state.get(ck)
        if s is None:
            s = {
                "underlying": r.get("underlying"),
                "expiration": r.get("expiration"),
                "option_type": r.get("option_type"),
                "strike": r.get("strike"),
                "net_qty": 0,
                "bto_qty": 0,
                "stc_qty": 0,
                "buy_fills": 0,
                "sell_fills": 0,
                "cashflow_sum": 0.0,
                "first_activity_date": r.get("Activity Date"),
                "last_activity_date": r.get("Activity Date"),
                "seen_bto": False,
            }
            state[ck] = s

        # Update last activity date even for ignored sells? We'll update only when applied.
        if trans == "BTO":
            s["seen_bto"] = True
            s["net_qty"] += qty
            s["bto_qty"] += qty
            s["buy_fills"] += 1
            s["cashflow_sum"] += cash
            s["last_activity_date"] = r.get("Activity Date")

        elif trans == "STC":
            # Ignore STC before any BTO for this contract.
            if not s["seen_bto"] or s["net_qty"] <= 0:
                stats["orphan_stc_before_bto"] += 1
                continue

            apply_qty = min(qty, s["net_qty"])
            s["net_qty"] -= apply_qty
            s["stc_qty"] += apply_qty
            s["sell_fills"] += 1
            s["cashflow_sum"] += cash
            s["last_activity_date"] = r.get("Activity Date")

    rows: List[Dict[str, Any]] = []
    for ck, s in state.items():
        if int(s.get("net_qty", 0)) > 0:
            rows.append({
                "contract_key": ck,
                "underlying": s.get("underlying"),
                "expiration": s.get("expiration"),
                "option_type": s.get("option_type"),
                "strike": s.get("strike"),
                "net_qty": int(s.get("net_qty", 0)),
                "bto_qty": int(s.get("bto_qty", 0)),
                "stc_qty": int(s.get("stc_qty", 0)),
                "buy_fills": int(s.get("buy_fills", 0)),
                "sell_fills": int(s.get("sell_fills", 0)),
                "cashflow_sum": float(s.get("cashflow_sum", 0.0)),
                "first_activity_date": s.get("first_activity_date"),
                "last_activity_date": s.get("last_activity_date"),
            })

    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=cols), stats

    # Format dates nicely
    def _fmt_dt(x):
        try:
            dt = pd.to_datetime(x, errors="coerce")
            if pd.isna(dt):
                return "—"
            return dt.date().isoformat()
        except Exception:
            return "—"

    out["first_activity_date"] = out["first_activity_date"].apply(_fmt_dt)
    out["last_activity_date"] = out["last_activity_date"].apply(_fmt_dt)

    # Ensure column order
    for c in cols:
        if c not in out.columns:
            out[c] = None
    out = out[cols]

    # Sort: largest net qty then latest date
    try:
        out = out.sort_values(["net_qty", "last_activity_date", "contract_key"], ascending=[False, False, True], kind="mergesort")
    except Exception:
        pass

    return out.reset_index(drop=True), stats


def reconstruct_trades(option_fills: pd.DataFrame) -> Dict[str, Any]:
    """Reconstruct completed round-trip trades per contract key.

    CRITICAL processing rule (per Robinhood CSV):
    - Process fills from the *oldest* row in the CSV (bottom) to the newest (top).
    - If an STC is encountered before any BTO for a contract has been seen, ignore that STC.
      (Count it in diagnostics as orphan_stc_before_bto.)

    A trade starts when net position becomes > 0 (via BTO) and ends when net returns to 0 (via STC).
    """
    if option_fills is None or option_fills.empty:
        open_df, open_stats = compute_open_positions(option_fills)
        return {"completed_trades": pd.DataFrame(), "open_positions": open_df, "open_position_stats": open_stats, "orphan_stc_before_bto": 0}

    df = option_fills.copy()

    # Authoritative processing order: _sequence if present, else as-is.
    if "_sequence" in df.columns:
        df = df.sort_values("_sequence", kind="mergesort")
    df = df.reset_index(drop=True)

    open_state: Dict[str, Dict[str, Any]] = {}
    completed_rows: List[Dict[str, Any]] = []
    orphan_stc = 0
    trade_id = 0

    for _, r in df.iterrows():
        ck = str(r.get("contract_key", "") or "")
        if not ck:
            continue

        trans = str(r.get("Trans Code", "")).upper()
        qty = _safe_int(r.get("Quantity", 0))
        if qty <= 0 or trans not in {"BTO", "STC"}:
            continue
        cash = _safe_float(r.get("cashflow", 0.0))

        state = open_state.get(ck)

        if trans == "BTO":
            if state is None:
                state = {"net_qty": 0, "fills": []}
                open_state[ck] = state
            state["net_qty"] += qty
            state["fills"].append(r.to_dict())

        elif trans == "STC":
            # Ignore orphan STC before any BTO for this contract
            if state is None or state.get("net_qty", 0) <= 0:
                orphan_stc += 1
                continue

            apply_qty = min(qty, int(state.get("net_qty", 0)))
            state["net_qty"] -= apply_qty
            state["fills"].append(r.to_dict())

            if state["net_qty"] == 0:
                trade_id += 1
                fills = state["fills"]

                total_bto_qty = sum(_safe_int(x.get("Quantity", 0)) for x in fills if str(x.get("Trans Code", "")).upper() == "BTO")
                total_stc_qty = sum(_safe_int(x.get("Quantity", 0)) for x in fills if str(x.get("Trans Code", "")).upper() == "STC")
                cashflows = [_safe_float(x.get("cashflow", 0.0)) for x in fills]

                total_pnl = float(sum(cashflows))
                total_debit = float(sum(abs(_safe_float(x.get("cashflow", 0.0))) for x in fills if _safe_float(x.get("cashflow", 0.0)) < 0))
                total_credit = float(sum(_safe_float(x.get("cashflow", 0.0)) for x in fills if _safe_float(x.get("cashflow", 0.0)) > 0))
                trade_return = (total_pnl / total_debit) if total_debit != 0 else 0.0

                completed_rows.append({
                    "trade_id": trade_id,
                    "contract_key": ck,
                    "underlying": fills[0].get("underlying"),
                    "expiration": fills[0].get("expiration"),
                    "option_type": fills[0].get("option_type"),
                    "strike": fills[0].get("strike"),
                    "open_date": str(fills[0].get("Activity Date")),
                    "close_date": str(fills[-1].get("Activity Date")),
                    "total_bto_qty": int(total_bto_qty),
                    "total_stc_qty": int(total_stc_qty),
                    "total_debit": float(total_debit),
                    "total_credit": float(total_credit),
                    "trade_pnl": float(total_pnl),
                    "trade_return_R": float(trade_return),
                    "num_fills": len(fills),
                })

                open_state.pop(ck, None)

    completed = pd.DataFrame(completed_rows)

    # Open positions computed from raw fills using the same orphan-STC rule.
    open_df, open_stats = compute_open_positions(option_fills)

    # Add orphan STC count into open stats as well for visibility.
    open_stats = dict(open_stats)
    open_stats["orphan_stc_before_bto"] = open_stats.get("orphan_stc_before_bto", 0) + orphan_stc

    return {
        "completed_trades": completed,
        "open_positions": open_df,
        "open_position_stats": open_stats,
        "orphan_stc_before_bto": orphan_stc,
    }
