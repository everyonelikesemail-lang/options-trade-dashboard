from __future__ import annotations

from typing import Any, Dict

import pandas as pd


def _coerce_trades(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["trade_id","underlying","close_date","trade_pnl"])
    out = df.copy()
    out["trade_pnl"] = pd.to_numeric(out.get("trade_pnl"), errors="coerce")
    out["close_date"] = pd.to_datetime(out.get("close_date"), errors="coerce")
    out["open_date"] = pd.to_datetime(out.get("open_date"), errors="coerce")
    return out


def compute_equity_curve(df: pd.DataFrame) -> pd.DataFrame:
    d = _coerce_trades(df)
    if d.empty:
        return pd.DataFrame(columns=["close_date","trade_pnl","equity","peak","drawdown"])
    d = d.dropna(subset=["close_date","trade_pnl"]).sort_values(["close_date","trade_id"], kind="mergesort").reset_index(drop=True)
    d["equity"] = d["trade_pnl"].cumsum()
    d["peak"] = d["equity"].cummax()
    d["drawdown"] = d["equity"] - d["peak"]
    return d


def compute_performance(completed_trades: pd.DataFrame) -> Dict[str, Any]:
    d = _coerce_trades(completed_trades)
    if d.empty:
        return {"kpis": {
            "num_trades": 0,
            "total_pnl": 0.0,
            "win_rate": 0.0,
            "max_drawdown": 0.0,
            "max_profit": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "profit_factor": None,
            "expectancy": 0.0,
            "best_day_pnl": 0.0,
            "worst_day_pnl": 0.0,
            "biggest_winner_pnl": 0.0,
            "biggest_loser_pnl": 0.0,
            "biggest_winner_underlying": None,
            "biggest_loser_underlying": None,
            "biggest_winner_date": None,
            "biggest_loser_date": None,
        }, "equity_curve": pd.DataFrame(), "daily_pnl": pd.DataFrame()}

    d = d.dropna(subset=["trade_pnl"]).copy()
    num_trades = int(len(d))
    total_pnl = float(d["trade_pnl"].sum())

    winners = d[d["trade_pnl"] > 0]
    losers = d[d["trade_pnl"] <= 0]  # break-even counts as loss

    win_rate = float(len(winners) / num_trades) if num_trades else 0.0
    avg_win = float(winners["trade_pnl"].mean()) if len(winners) else 0.0
    avg_loss = float(abs(losers["trade_pnl"].mean())) if len(losers) else 0.0

    gross_profit = float(winners["trade_pnl"].sum()) if len(winners) else 0.0
    gross_loss = float(abs(losers["trade_pnl"].sum())) if len(losers) else 0.0
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (None if gross_profit == 0 else float("inf"))

    expectancy = (win_rate * avg_win) - ((1 - win_rate) * avg_loss)

    eq = compute_equity_curve(d)
    max_drawdown = float(eq["drawdown"].min()) if not eq.empty else 0.0
    max_profit = float(d["trade_pnl"].max()) if not d.empty else 0.0

    d2 = d.copy()
    d2["close_day"] = d2["close_date"].dt.normalize()
    daily = d2.dropna(subset=["close_day"]).groupby("close_day", as_index=False)["trade_pnl"].sum()

    if daily.empty:
        best_day_pnl = 0.0
        worst_day_pnl = 0.0
    else:
        best_day_pnl = float(daily.loc[daily["trade_pnl"].idxmax(), "trade_pnl"])
        worst_day_pnl = float(daily.loc[daily["trade_pnl"].idxmin(), "trade_pnl"])

    arr = d["trade_pnl"].to_numpy()
    win_row = d.iloc[int(arr.argmax())]
    lose_row = d.iloc[int(arr.argmin())]

    kpis = {
        "num_trades": num_trades,
        "total_pnl": total_pnl,
        "win_rate": win_rate,
        "max_drawdown": max_drawdown,
        "max_profit": max_profit,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "profit_factor": profit_factor,
        "expectancy": expectancy,
        "best_day_pnl": best_day_pnl,
        "worst_day_pnl": worst_day_pnl,
        "biggest_winner_pnl": float(win_row["trade_pnl"]),
        "biggest_loser_pnl": float(lose_row["trade_pnl"]),
        "biggest_winner_underlying": win_row.get("underlying"),
        "biggest_loser_underlying": lose_row.get("underlying"),
        "biggest_winner_date": win_row.get("close_date"),
        "biggest_loser_date": lose_row.get("close_date"),
    }

    return {"kpis": kpis, "equity_curve": eq, "daily_pnl": daily}


def summary_by_underlying(completed_trades: pd.DataFrame) -> pd.DataFrame:
    d = _coerce_trades(completed_trades)
    if d.empty:
        return pd.DataFrame(columns=["underlying","trades","total_pnl","win_rate"])
    d = d.dropna(subset=["trade_pnl"]).copy()
    if "underlying" not in d.columns:
        d["underlying"] = "—"
    g = d.groupby("underlying", dropna=False)
    out = g.agg(
        trades=("trade_id","count") if "trade_id" in d.columns else ("trade_pnl","count"),
        total_pnl=("trade_pnl","sum"),
        wins=("trade_pnl", lambda s: int((s > 0).sum())),
    ).reset_index()
    out["win_rate"] = out["wins"] / out["trades"]
    out = out.drop(columns=["wins"])
    return out.sort_values(["total_pnl","trades"], ascending=[False, False], kind="mergesort").reset_index(drop=True)
