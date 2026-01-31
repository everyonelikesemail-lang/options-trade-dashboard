import pandas as pd
from src.trades import reconstruct_trades
from src.metrics import compute_performance

def _fills(seq):
    rows=[]
    for i,(d,t,q,c,ck,u) in enumerate(seq):
        rows.append({
            "Activity Date": d,
            "Trans Code": t,
            "Quantity": q,
            "cashflow": c,
            "contract_key": ck,
            "underlying": u,
            "expiration": None,
            "option_type": "CALL",
            "strike": 1.0,
            "_sequence": i,
        })
    return pd.DataFrame(rows)

def test_trade_reconstruction_and_breakeven_is_loss():
    ck="MSFT 2026-01-23 CALL 465.00"
    fills=_fills([
        ("1/9/2026","BTO",1,-100.0,ck,"MSFT"),
        ("1/10/2026","BTO",1,-100.0,ck,"MSFT"),
        ("1/11/2026","STC",2,210.0,ck,"MSFT"),  # +10 win
        ("1/12/2026","BTO",1,-50.0,ck,"MSFT"),
        ("1/13/2026","STC",1,50.0,ck,"MSFT"),   # 0 = loss
    ])
    recon=reconstruct_trades(fills)
    completed=recon["completed_trades"]
    assert len(completed)==2
    perf=compute_performance(completed)
    assert abs(perf["kpis"]["win_rate"] - 0.5) < 1e-9


def test_open_positions_computed_from_fills_net_qty():
    # Contract A: buy 2, sell 1 => net 1 open
    # Contract B: buy 2, sell 2 => net 0 closed
    ck_a = "STZ 2026-03-20 CALL 175.00"
    ck_b = "SLB 2026-09-18 CALL 60.00"
    fills = _fills([
        ("1/1/2026","BTO",2,-200.0,ck_a,"STZ"),
        ("1/2/2026","STC",1,90.0,ck_a,"STZ"),
        ("1/1/2026","BTO",2,-100.0,ck_b,"SLB"),
        ("1/3/2026","STC",2,120.0,ck_b,"SLB"),
    ])
    recon = reconstruct_trades(fills)
    open_pos = recon["open_positions"]
    assert len(open_pos) == 1
    assert open_pos.iloc[0]["contract_key"] == ck_a
    assert int(open_pos.iloc[0]["net_qty"]) == 1

def test_orphan_stc_before_bto_is_ignored():
    ck = "META 2026-02-20 PUT 640.00"
    fills = _fills([
        ("1/1/2026","STC",1,50.0,ck,"META"),   # orphan sell -> ignored
        ("1/2/2026","BTO",1,-40.0,ck,"META"),
        ("1/3/2026","STC",1,60.0,ck,"META"),   # closes -> +20
    ])
    recon = reconstruct_trades(fills)
    completed = recon["completed_trades"]
    assert len(completed) == 1
    assert abs(float(completed.iloc[0]["trade_pnl"]) - 20.0) < 1e-9

