from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
import pandas as pd
import altair as alt

from src.parser import parse_robinhood_activity_csvs
from src.trades import reconstruct_trades
from src.metrics import compute_performance, summary_by_underlying
from src.ror import risk_of_ruin_monte_carlo

st.set_page_config(page_title="Options Trade Dashboard", layout="wide")

# --- Dashboard styling (CSS) ---
st.markdown(
    """
<style>
.main .block-container { padding-top: 2.0rem; padding-bottom: 2.0rem; max-width: 1400px; }
h1 { letter-spacing: -0.02em; }
[data-testid="stCaptionContainer"] { opacity: 0.85; }
.stTabs [data-baseweb="tab-list"] { gap: 10px; }
.stTabs [data-baseweb="tab"] { padding: 10px 14px; border-radius: 14px; }
.stTabs [aria-selected="true"] { background: rgba(255,255,255,0.06); }
div[data-testid="stMetric"]{
  background: linear-gradient(135deg, rgba(255,255,255,0.06), rgba(255,255,255,0.03));
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 16px;
  padding: 14px 16px;
  box-shadow: 0 10px 24px rgba(0,0,0,0.25);
  min-height: 110px;
}
div[data-testid="stMetric"] label { opacity: 0.78; font-weight: 600; }
div[data-testid="stMetricValue"] { font-size: 2.05rem; font-weight: 800; letter-spacing: -0.02em; }
div[data-testid="stDataFrame"] { border-radius: 16px; overflow: hidden; border: 1px solid rgba(255,255,255,0.08); }
.stDownloadButton button, .stButton button { border-radius: 14px !important; padding: 0.65rem 1rem !important; }
h2, h3 { letter-spacing: -0.01em; }
</style>
""",
    unsafe_allow_html=True,
)

st.title("Options Trade Dashboard")
st.caption("Parses Robinhood “All Account Activity” CSV exports and builds an options-only performance dashboard.")

uploaded_files = st.file_uploader(
    "Upload Robinhood All Account Activity CSV(s)",
    type=["csv"],
    accept_multiple_files=True,
)

if not uploaded_files:
    st.info("Upload one or more Robinhood CSV exports to begin.")
    st.stop()

raw_bytes = [f.getvalue() for f in uploaded_files]
names = [f.name for f in uploaded_files]

@st.cache_data(show_spinner=False)
def _load(raw_bytes, names):
    return parse_robinhood_activity_csvs(raw_bytes, names)

@st.cache_data(show_spinner=False)
def _recon(fills: pd.DataFrame):
    return reconstruct_trades(fills)

@st.cache_data(show_spinner=False)
def _perf(trades: pd.DataFrame):
    return compute_performance(trades)

parsed = _load(raw_bytes, names)
fills = parsed["option_fills"]
recon = _recon(fills)
completed = recon["completed_trades"]
open_pos = recon["open_positions"]
perf = _perf(completed)
kpis = perf["kpis"]
eq = perf["equity_curve"]

tabs = st.tabs(["Overview", "Trades", "Open Positions", "Risk of Ruin", "Diagnostics"])

def _fmt_money_abs(x: float) -> str:
    try:
        v = float(x)
    except Exception:
        v = 0.0
    sign = "-" if v < 0 else ""
    return f"{sign}${abs(v):,.2f}"

def _fmt_date(d):
    try:
        return pd.to_datetime(d).date().isoformat()
    except Exception:
        return "—"

def _kpi_card(title: str, value: str, subtitle: str) -> None:
    st.markdown(
        f"""
<div style="
  background: radial-gradient(800px 200px at 15% 15%, rgba(255,255,255,0.08), rgba(255,255,255,0.03));
  border: 1px solid rgba(255,255,255,0.09);
  border-radius: 16px;
  padding: 14px 16px;
  box-shadow: 0 10px 24px rgba(0,0,0,0.25);
  min-height: 110px;
">
  <div style="font-size: 0.95rem; opacity: 0.80; font-weight: 650;">{title}</div>
  <div style="font-size: 2.05rem; font-weight: 850; line-height: 1.1; margin-top: 8px; letter-spacing: -0.02em;">{value}</div>
  <div style="font-size: 0.85rem; opacity: 0.72; margin-top: 6px;">{subtitle}</div>
</div>
""",
        unsafe_allow_html=True,
    )

with tabs[0]:
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Trades", f"{kpis.get('num_trades', 0)}")
    k2.metric("Total P&L", _fmt_money_abs(kpis.get('total_pnl', 0.0)))
    k3.metric("Win Rate", f"{kpis.get('win_rate', 0.0)*100:.1f}%")
    k4.metric("Avg Win", _fmt_money_abs(kpis.get('avg_win', 0.0)))
    k5.metric("Avg Loss", _fmt_money_abs(kpis.get('avg_loss', 0.0)))

    st.markdown("<div style='height: 0.65rem;'></div>", unsafe_allow_html=True)

    d1, d2, d3, d4, d5 = st.columns(5)
    d1.metric("Worst Day", _fmt_money_abs(kpis.get("worst_day_pnl", 0.0)))
    d2.metric("Best Day", _fmt_money_abs(kpis.get("best_day_pnl", 0.0)))

    bw = kpis.get("biggest_winner_pnl", 0.0)
    bl = kpis.get("biggest_loser_pnl", 0.0)
    bw_sym = kpis.get("biggest_winner_underlying")
    bw_dt = kpis.get("biggest_winner_date")
    bl_sym = kpis.get("biggest_loser_underlying")
    bl_dt = kpis.get("biggest_loser_date")

    with d3:
        _kpi_card("Biggest Winner", _fmt_money_abs(bw), f"{bw_sym or '—'} · {_fmt_date(bw_dt)}")
    with d4:
        _kpi_card("Biggest Loser", _fmt_money_abs(bl), f"{bl_sym or '—'} · {_fmt_date(bl_dt)}")
    with d5:
        pf = kpis.get("profit_factor")
        st.metric("Profit Factor", f"{pf:.2f}" if pf is not None else "—")

    st.markdown("<div style='height: 0.65rem;'></div>", unsafe_allow_html=True)
    e1, e2, e3 = st.columns([1, 2, 1])
    with e2:
        st.metric("Expectancy ($/trade)", _fmt_money_abs(kpis.get("expectancy", 0.0)))

    st.divider()

    st.subheader("Equity Curve (by trade close date)")
    if eq is not None and not eq.empty:
        chart = (
            alt.Chart(eq)
            .mark_line()
            .encode(
                x=alt.X("close_date:T", title="Close Date"),
                y=alt.Y("equity:Q", title="Cumulative P&L ($)"),
                tooltip=["close_date:T", alt.Tooltip("equity:Q", format=",.2f")],
            )
            .properties(height=280)
        )
        st.altair_chart(chart, use_container_width=True)
    else:
        st.info("No completed trades yet.")

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Trade P&L Histogram")
        if completed is not None and not completed.empty:
            h = completed.copy()
            h["trade_pnl"] = pd.to_numeric(h["trade_pnl"], errors="coerce")
            h = h.dropna(subset=["trade_pnl"])
            hist = (
                alt.Chart(h)
                .mark_bar()
                .encode(
                    x=alt.X("trade_pnl:Q", bin=alt.Bin(maxbins=30), title="Trade P&L"),
                    y=alt.Y("count():Q", title="Count"),
                )
                .properties(height=240)
            )
            st.altair_chart(hist, use_container_width=True)
        else:
            st.info("No completed trades.")

    with c2:
        st.subheader("Summary by Underlying")
        st.dataframe(summary_by_underlying(completed), use_container_width=True)

with tabs[1]:
    st.subheader("Completed Trades")
    if completed is None or completed.empty:
        st.info("No completed trades reconstructed.")
    else:
        df = completed.copy()
        df["close_date"] = pd.to_datetime(df["close_date"], errors="coerce")
        df["open_date"] = pd.to_datetime(df["open_date"], errors="coerce")

        colA, colB, colC, colD = st.columns(4)
        underlyings = sorted([u for u in df["underlying"].dropna().unique()])
        sym = colA.selectbox("Underlying", options=["(All)"] + underlyings, index=0)
        opt = colB.selectbox("Type", options=["(All)", "CALL", "PUT"], index=0)
        wl = colC.selectbox("Win/Loss", options=["(All)", "Win", "Loss/BE"], index=0)
        search = colD.text_input("Search contract key", value="")

        dff = df
        if sym != "(All)":
            dff = dff[dff["underlying"] == sym]
        if opt != "(All)":
            dff = dff[dff["option_type"] == opt]
        pnl_num = pd.to_numeric(dff["trade_pnl"], errors="coerce")
        if wl == "Win":
            dff = dff[pnl_num > 0]
        elif wl == "Loss/BE":
            dff = dff[pnl_num <= 0]
        if search.strip():
            dff = dff[dff["contract_key"].str.contains(search.strip(), na=False)]

        st.dataframe(dff.sort_values(["close_date","trade_id"], kind="mergesort"), use_container_width=True)
        st.download_button("Download filtered trades CSV", data=dff.to_csv(index=False).encode("utf-8"), file_name="completed_trades_filtered.csv", mime="text/csv")


with tabs[2]:
    st.subheader("Open Positions (from CSV)")
    st.caption("Computed directly from option fills: net_qty = sum(BTO) - sum(STC) per contract key.")

    if open_pos is None or open_pos.empty:
        st.success("No open/unmatched contract keys detected in this CSV.")
    else:
        op = open_pos.copy()
        # Net-long positions (what most broker UIs show as open contracts)
        long_pos = op[op.get("net_qty", 0) > 0].copy()
        neg_pos = op[op.get("net_qty", 0) < 0].copy()

        if long_pos.empty:
            st.info("No net-long open positions found in this CSV (net_qty > 0).")
        else:
            st.success(f"Net-long open positions: {len(long_pos)}")
            st.dataframe(long_pos, use_container_width=True)

        if not neg_pos.empty:
            st.warning(
                "Unmatched sells detected (net_qty < 0). This usually means the CSV does not include earlier buy(s) "
                "for these contracts (e.g., file was exported mid-position or across multiple files). "
                "These are shown for diagnostics only."
            )
            st.dataframe(neg_pos, use_container_width=True)

with tabs[3]:

    st.subheader("Risk of Ruin (Monte Carlo)")
    st.caption("Monte Carlo estimate, similar to Myfxbook. Not financial advice.")

    default_wr = float(kpis.get("win_rate", 0.0) * 100)
    default_aw = float(kpis.get("avg_win", 0.0))
    default_al = float(kpis.get("avg_loss", 0.0))

    c1, c2, c3 = st.columns(3)
    win_rate_pct = c1.number_input("Win Rate (%)", min_value=0.0, max_value=100.0, value=default_wr, step=0.1)
    avg_win = c2.number_input("Average Win ($)", min_value=0.0, value=float(default_aw), step=1.0)
    avg_loss = c3.number_input("Average Loss ($)", min_value=0.0, value=float(default_al), step=1.0)

    c4, c5, c6, c7 = st.columns(4)
    risk_per_trade = c4.number_input("Risk per Trade (%)", min_value=0.1, max_value=50.0, value=2.0, step=0.1)
    loss_level = c5.number_input("Loss Level (%)", min_value=1.0, max_value=99.0, value=25.0, step=1.0)
    num_trades = c6.number_input("Number of Trades", min_value=1, max_value=5000, value=100, step=10)
    seed = c7.number_input("Random seed (optional)", min_value=0, max_value=1_000_000, value=0, step=1)

    seed_val = int(seed) if seed != 0 else None

    if st.button("Run simulation"):
        res = risk_of_ruin_monte_carlo(
            win_rate=win_rate_pct / 100.0,
            avg_win=avg_win,
            avg_loss=avg_loss if avg_loss > 0 else 1e-9,
            risk_per_trade_pct=risk_per_trade,
            loss_level_pct=loss_level,
            num_trades=int(num_trades),
            iterations=1000,
            seed=seed_val,
        )
        st.metric("Risk of Ruin", f"{res['risk_of_ruin']*100:.1f}%")
        st.metric("Risk of Drawdown", f"{res['risk_of_drawdown']*100:.1f}%")

with tabs[4]:
    st.subheader("Diagnostics")
    st.write(f"Total rows read: **{parsed.get('rows_read_total', 0)}**")
    st.write(f"Option fills kept: **{len(fills) if fills is not None else 0}**")
    st.write(f"Completed trades: **{len(completed) if completed is not None else 0}**")
    total_open_keys = int(len(open_pos)) if open_pos is not None else 0
    net_long = int((open_pos.get("net_qty", pd.Series(dtype=int)) > 0).sum()) if open_pos is not None and not open_pos.empty else 0
    net_short = int((open_pos.get("net_qty", pd.Series(dtype=int)) < 0).sum()) if open_pos is not None and not open_pos.empty else 0
    st.write(f"Open/unmatched contract keys: **{total_open_keys}** (net-long: **{net_long}**, net-short: **{net_short}**)")

    diag = parsed.get("diagnostics", {})
    if diag:
        diag_df = pd.DataFrame([{"reason": k, "count": v} for k, v in sorted(diag.items(), key=lambda kv: (-kv[1], kv[0]))])
        st.dataframe(diag_df, use_container_width=True)
    else:
        st.info("No diagnostic counters recorded.")

    st.subheader("Option fills (first 200)")
    show = fills.copy() if fills is not None else pd.DataFrame()
    for c in ["_sequence","_file_idx","_row_in_file","_tie_order"]:
        if c in show.columns:
            show = show.drop(columns=[c])
    st.dataframe(show.head(200), use_container_width=True)
