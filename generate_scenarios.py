"""Produce reproducible, hypothetical WATCH plans from one validated snapshot.

This is NOT an execution engine. No claim of fill, performance, or probability.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

def generate(technicals, coins, snapshot_ms):
    plans=[]
    for coin in coins:
        tfs=technicals["data"][coin]
        x=tfs["15m"]
        close=float(x["close"])
        atr=float(x["atr14"])
        if not (close>0 and atr>0):
            continue
        ema=x["ema"]
        higher=[tfs[k] for k in ("1h","4h","1d")]
        bearish=sum(float(h["close"])<float(h["ema"]["50"]) for h in higher)
        bullish=sum(float(h["close"])>float(h["ema"]["50"]) for h in higher)
        # Directional ranking, NOT an assertion that a trade is active.
        bias="SHORT" if bearish>=2 else "LONG" if bullish>=2 else "NEUTRAL"
        structure=x["structure"]
        for direction in ("SHORT","LONG"):
            candidates=structure["support_candidates" if direction=="SHORT" else "resistance_candidates"]
            if direction=="SHORT":
                levels=[float(v) for v in candidates if float(v)<close]
                if not levels: continue
                trigger=max(levels)
                sl=trigger+1.25*atr
                risk=sl-trigger
                tp1=trigger-risk
                tp2=trigger-2*risk
            else:
                levels=[float(v) for v in candidates if float(v)>close]
                if not levels: continue
                trigger=min(levels)
                sl=trigger-1.25*atr
                risk=trigger-sl
                tp1=trigger+risk
                tp2=trigger+2*risk
            if min(trigger,sl,tp1,tp2)<=0: continue
            # ATR targets are preliminary projections, not verified support/resistance.
            plans.append({
                "id":f"{coin}-{direction}-{snapshot_ms}",
                "coin":coin,"source":"okx","timeframe":"15m",
                "direction":direction,"status":"WATCH",
                "bias":bias,"priority":"higher" if direction==bias else "countertrend",
                "created_at_ms":snapshot_ms,
                "reference_close":close,
                "trigger":round(trigger,8),"sl":round(sl,8),
                "tp1":round(tp1,8),"tp2":round(tp2,8),
                "risk_reward_gross":2.0,
                "entry_rule":"15m close crossing trigger in direction; hypothetical entry at that close",
                "risk_note":"ATR-based illustrative levels; net R:R, fees, slippage and execution unverified",
                "last_closed_time":x["last_closed_time"]
            })
    return plans

def main():
    health=json.loads(Path("data/health.json").read_text())
    tech=json.loads(Path("data/technicals.json").read_text())
    coins=json.loads(Path("coins.json").read_text())
    if health["status"]=="error" or health["valid_datasets"]!=health["expected_datasets"]:
        raise ValueError("unhealthy market snapshot")
    if tech["generated_at"]!=health["snapshot_at"]:
        raise ValueError("snapshot mismatch")
    ts=datetime.fromisoformat(tech["generated_at"].replace("Z","+00:00"))
    snapshot_ms=int(ts.timestamp()*1000)
    plans=generate(tech,coins,snapshot_ms)
    Path("data/scenario_candidates.json").write_text(json.dumps({
        "generated_at":datetime.now(timezone.utc).isoformat(),
        "snapshot_at":tech["generated_at"],
        "note":"WATCH candidates only; not executed, not confirmed, not validated profitability",
        "plans":plans
    },indent=2)+"\n")
    print("WATCH candidates:",len(plans),"for",len(coins),"coins")

if __name__=="__main__":
    main()
