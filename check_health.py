"""Validate each published snapshot and expose its health."""
import json, math, os
from collect_data import load_coins, FRAMES
from pathlib import Path
from datetime import datetime, timezone

root=Path("data")
now=datetime.now(timezone.utc)
def load(name):
    return json.loads((root/name).read_text())
def age(s):
    return (now-datetime.fromisoformat(s)).total_seconds()
def main():
    issues=[]; warnings=[]; good=0
    idx=load("index.json"); tech=load("technicals.json"); charts=load("charts_index.json")
    deriv=load("derivatives.json")
    prev=None
    try: prev=load("health.json")
    except (OSError,ValueError): pass
    if prev:
        gap=(datetime.fromisoformat(idx["generated_at"])-datetime.fromisoformat(prev["snapshot_at"])).total_seconds()
        if gap>1200: warnings.append(f"Snapshot gap {gap:.0f}s")
    else: gap=None
    for doc in (tech,charts):
        if doc["generated_at"]!=idx["generated_at"]: issues.append("Snapshot mismatch")
    coins=load_coins()
    expected=len(coins)*len(FRAMES)
    if set(idx["data"])!=set(coins) or idx.get("expected_datasets")!=expected:
        issues.append("Configured coin list mismatch")
    for coin in coins:
        for tf,sec in FRAMES.items():
            try:
                meta=idx["data"][coin][tf]
                assert -10<=age(meta["retrieved_at"])<=300,"stale retrieval"
                raw=json.loads(Path(meta["path"]).read_text())
                rows=raw["candles"]
                assert len(rows)>=250,"short history"
                assert all(b["time"]-a["time"]==sec*1000 for a,b in zip(rows,rows[1:])),"candle gap"
                assert all(all(math.isfinite(b[k]) for k in ("open","high","low","close","volume")) and 0<b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"] and b["volume"]>=0 for b in rows),"invalid OHLCV"
                closed=[b for b in rows if b["closed"]]
                last=closed[-1]["time"]
                assert 0<=now.timestamp()-last/1000-sec<=sec+120,"stale closed candle"
                assert tech["data"][coin][tf]["last_closed_time"]==last,"technical mismatch"
                chart=next(x for x in charts["charts"] if x["coin"]==coin and x["timeframe"]==tf)
                assert chart["last_closed_time"]==last and Path(chart["path"]).read_bytes()[:8]==b"\x89PNG\r\n\x1a\n","chart mismatch"
                good+=1
            except Exception as e: issues.append(f"{coin}/{tf}: {e}")
        for metric in ("funding","open_interest","long_short_ratio"):
            try:
                t=deriv["data"][coin][metric]["timestamp"]
                assert -10<=now.timestamp()-t/1000<=(900 if metric=="long_short_ratio" else 300),"stale metric"
            except Exception as e: warnings.append(f"{coin}/{metric}: {e}")
    if deriv.get("errors"): warnings.append("Derivatives errors present")
    out={"checked_at":now.isoformat(),"snapshot_at":idx["generated_at"],"status":"error" if issues else "degraded" if warnings else "ok","valid_datasets":good,"expected_datasets":expected,"issues":issues,"warnings":warnings,"previous_snapshot_gap_seconds":gap,"trigger":os.getenv("GITHUB_EVENT_NAME","local")}
    (root/"health.json").write_text(json.dumps(out,indent=2))
    print(json.dumps(out,indent=2))

if __name__=="__main__": main()
