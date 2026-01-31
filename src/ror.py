from __future__ import annotations

from typing import Dict, Optional
import numpy as np

def risk_of_ruin_monte_carlo(
    win_rate: float,
    avg_win: float,
    avg_loss: float,
    risk_per_trade_pct: float,
    loss_level_pct: float,
    num_trades: int,
    iterations: int = 1000,
    seed: Optional[int] = None,
) -> Dict[str, float]:
    if avg_loss <= 0 or num_trades <= 0 or iterations <= 0:
        return {"risk_of_ruin": 0.0, "risk_of_drawdown": 0.0}

    p = max(0.0, min(1.0, float(win_rate)))
    r = max(0.0, float(risk_per_trade_pct) / 100.0)
    loss_level = max(0.0, float(loss_level_pct) / 100.0)
    ruin_threshold = 1.0 - loss_level

    rr = 0
    rd = 0

    rng = np.random.default_rng(seed)
    payoff_ratio = float(avg_win / avg_loss) if avg_loss != 0 else 0.0

    for _ in range(iterations):
        eq = 1.0
        peak = 1.0
        ruined = False
        dd_exceeded = False

        for _t in range(num_trades):
            risk_amt = r * eq
            if rng.random() < p:
                eq += risk_amt * payoff_ratio
            else:
                eq -= risk_amt

            peak = max(peak, eq)
            drawdown = (peak - eq) / peak if peak > 0 else 1.0

            if eq < ruin_threshold:
                ruined = True
            if drawdown > loss_level:
                dd_exceeded = True

            if ruined and dd_exceeded:
                break

        if ruined:
            rr += 1
        if dd_exceeded:
            rd += 1

    return {"risk_of_ruin": rr / iterations, "risk_of_drawdown": rd / iterations}
