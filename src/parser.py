from __future__ import annotations

import io
from datetime import datetime
from typing import Any, Dict, List, Tuple, Optional

import pandas as pd

from .utils import DISCLAIMER_SUBSTR, OPTION_DESC_RE, parse_money_to_float, safe_int, ContractKey

REQUIRED_COLUMNS = [
    "Activity Date",
    "Process Date",
    "Settle Date",
    "Instrument",
    "Description",
    "Trans Code",
    "Quantity",
    "Price",
    "Amount",
]

def _read_csv_robust(b: bytes) -> Optional[pd.DataFrame]:
    """
    Robinhood exports have varied over time:
      - sometimes unquoted with a trailing comma -> extra unnamed column
      - sometimes fully quoted with 9 columns and no trailing comma
      - sometimes junk footer rows and blank rows
    We attempt multiple encodings and use on_bad_lines='skip' to avoid crashing.
    """
    for enc in ("utf-8-sig", "utf-8", "latin1"):
        try:
            return pd.read_csv(
                io.BytesIO(b),
                dtype=str,
                keep_default_na=False,
                encoding=enc,
                engine="python",
                on_bad_lines="skip",
            )
        except Exception:
            continue
    return None

def _detect_footer_or_blank(row: pd.Series) -> Tuple[bool, str | None]:
    # Disclaimer substring anywhere in the row
    joined = " ".join([str(v) for v in row.values if v is not None])
    if DISCLAIMER_SUBSTR.lower() in joined.lower():
        return True, "footer_disclaimer"

    # Consider blank if all visible cells are empty/NaN-like
    vals = []
    for v in row.values:
        s = str(v).strip()
        vals.append(s)
    if all(v == "" or v.lower() == "nan" for v in vals):
        return True, "blank_row"

    return False, None

def _normalize_column_names(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().strip('"') for c in df.columns]
    return df

def _find_extra_unnamed_col(df: pd.DataFrame) -> Optional[str]:
    for c in df.columns:
        cs = str(c).strip()
        if cs == "" or cs.startswith("Unnamed:"):
            return c
    return None

def _detect_reverse_chronological(df: pd.DataFrame) -> bool:
    """
    Robinhood CSVs are often newest->oldest (top->bottom). Activity Date only has dates,
    so we must preserve within-day ordering via file row order.
    """
    if "Activity Date" not in df.columns or df.empty:
        return False
    # find first and last parsable dates
    dates = pd.to_datetime(df["Activity Date"], errors="coerce")
    first = dates.iloc[0] if len(dates) else pd.NaT
    last = dates.iloc[-1] if len(dates) else pd.NaT
    if pd.isna(first) or pd.isna(last):
        # fall back: compare first non-na and last non-na
        non = dates.dropna()
        if non.empty:
            return False
        first = non.iloc[0]
        last = non.iloc[-1]
    return bool(first > last)

def parse_robinhood_activity_csvs(raw_csv_bytes: List[bytes], filenames: List[str] | None = None) -> Dict[str, Any]:
    diagnostics: Dict[str, int] = {}
    def bump(reason: str) -> None:
        diagnostics[reason] = diagnostics.get(reason, 0) + 1

    frames: List[pd.DataFrame] = []
    rows_read_total = 0

    for file_idx, b in enumerate(raw_csv_bytes):
        df = _read_csv_robust(b)
        if df is None:
            bump("unreadable_file")
            continue

        df = _normalize_column_names(df)
        rows_read_total += len(df)

        # allow either 9 columns or 10+ columns; require at least the required set
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            bump("missing_required_columns")
            continue

        reverse = _detect_reverse_chronological(df)
        df["_file_idx"] = file_idx
        df["_row_in_file"] = range(len(df))
        # for same-day ties: if file is reverse chronological, earlier-in-time rows are lower in file,
        # so we invert row order to process from bottom->top within the same date.
        df["_tie_order"] = (-df["_row_in_file"]) if reverse else df["_row_in_file"]

        extra = _find_extra_unnamed_col(df)

        keep = []
        for _, row in df.iterrows():
            ignore, reason = _detect_footer_or_blank(row)
            if ignore:
                bump(reason or "ignored")
                continue
            keep.append(row.name)

        df = df.loc[keep].copy()

        # Drop the extra unnamed column if present (but after disclaimer detection)
        if extra is not None and extra in df.columns:
            df = df.drop(columns=[extra])

        frames.append(df)

    if not frames:
        option_fills = pd.DataFrame(columns=REQUIRED_COLUMNS + ["cashflow","contract_key","underlying","expiration","option_type","strike","_sequence"])
        return {"option_fills": option_fills, "diagnostics": diagnostics, "rows_read_total": rows_read_total}

    all_df = pd.concat(frames, ignore_index=True)

    option_rows = []
    for _, row in all_df.iterrows():
        trans = str(row.get("Trans Code", "")).strip().upper()
        if trans not in {"BTO", "STC"}:
            bump("non_option_trans_code")
            continue

        qty = safe_int(row.get("Quantity"))
        if qty is None or qty <= 0:
            bump("bad_quantity")
            continue

        desc = str(row.get("Description", "")).strip().strip('"')
        m = OPTION_DESC_RE.match(desc)
        if not m:
            bump("unparseable_description")
            continue

        cash = parse_money_to_float(row.get("Amount"))
        if cash is None:
            bump("missing_amount")
            continue

        ad = str(row.get("Activity Date", "")).strip().strip('"')
        try:
            activity_dt = datetime.strptime(ad, "%m/%d/%Y")
        except Exception:
            bump("bad_activity_date")
            continue

        try:
            exp = datetime.strptime(m.group("exp"), "%m/%d/%Y").date()
        except Exception:
            bump("unparseable_description")
            continue

        opt_type = "CALL" if m.group("type").lower() == "call" else "PUT"
        strike = float(m.group("strike"))
        sym = m.group("sym")
        ck = ContractKey(sym, exp, opt_type, strike)

        out = dict(row)
        out["cashflow"] = float(cash)
        out["contract_key"] = ck.as_str()
        out["underlying"] = sym
        out["expiration"] = exp
        out["option_type"] = opt_type
        out["strike"] = strike
        out["_activity_dt"] = activity_dt
        out["Quantity"] = int(qty)
        out["Trans Code"] = trans
        option_rows.append(out)

    if not option_rows:
        option_fills = pd.DataFrame(columns=REQUIRED_COLUMNS + ["cashflow","contract_key","underlying","expiration","option_type","strike","_sequence"])
        return {"option_fills": option_fills, "diagnostics": diagnostics, "rows_read_total": rows_read_total}

    option_fills = pd.DataFrame(option_rows)

    # Authoritative processing order for reconstruction:
    # Robinhood exports are newest->oldest (top->bottom). We process from the OLDEST row (bottom)
    # to the NEWEST row (top) by sorting within each file by row_in_file descending.
    #
    # IMPORTANT: we intentionally do NOT sort by Activity Date here because Robinhood provides
    # only dates (no time). Using date sorting can scramble within-day fill order and break
    # round-trip reconstruction.
    if "_file_idx" not in option_fills.columns:
        option_fills["_file_idx"] = 0
    if "_row_in_file" not in option_fills.columns:
        option_fills["_row_in_file"] = range(len(option_fills))

    option_fills = option_fills.sort_values(
        ["_file_idx", "_row_in_file"],
        ascending=[True, False],   # bottom->top within each file
        kind="mergesort",
    ).reset_index(drop=True)

    option_fills["_sequence"] = range(len(option_fills))

    option_fills = option_fills.drop(columns=[c for c in ["_activity_dt"] if c in option_fills.columns])

    return {"option_fills": option_fills, "diagnostics": diagnostics, "rows_read_total": rows_read_total}
