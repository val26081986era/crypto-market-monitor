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

# Compact, per-coin view of the same validated snapshot. Keep the original
# files as the source of truth; never infer missing or unvalidated metrics.
def write_report(idx, tech, deriv, charts, health, coins, validated):
    report_dir = root / "report"
    report_dir.mkdir(exist_ok=True)
    for coin in coins:
        frames = {}
        for tf, sec in FRAMES.items():
            key = (coin, tf)
            if key not in validated:
                frames[tf] = {"status": "invalid", "reason": "See health.json"}
                continue
            t = tech["data"][coin][tf]
            m = idx["data"][coin][tf]
            s = t["structure"]
            liq = t["liquidity"]
            zones = sorted(liq["zones"], key=lambda z: abs(z["level"] - t["close"]))
            # Preserve nearest intact price-proxy levels on both sides, plus
            # recent sweeps. These are not an order book or liquidation map.
            nearest = [z for side in ("BSL", "SSL") for z in
                       [x for x in zones if x["side"] == side and x["status"] == "untouched"][:4]]
            chart = next(x for x in charts["charts"] if x["coin"] == coin and x["timeframe"] == tf)
            v = validated[key]
            frames[tf] = {
                "status": "ok", "source": m["source"], "retrieved_at": m["retrieved_at"],
                "raw_path": m["path"], "chart_path": chart["path"],
                "last_closed_open_ms": t["last_closed_time"],
                "last_closed_end_ms": t["last_closed_time"] + 1000 * sec,
                "closed_candles": t["closed_candles"], "close": t["close"],
                "last_closed_ohlcv": v,
                "volume_unit": "contracts" if m["source"] == "okx" else "base_currency",
                "rsi14": t["rsi14"], "ema": t["ema"], "macd": t["macd"],
                "macd_signal": t["macd_signal"], "macd_histogram": t["macd_histogram"],
                "atr14": t["atr14"], "volume_ratio_20": t["volume_ratio_20"],
                "prior_20_high": t["prior_20_high"], "prior_20_low": t["prior_20_low"],
                "structure": s,
                "divergences": t["divergences"]["events"][-3:],
                "fibonacci": t["fibonacci"],
                "breakout_retest": t["breakout_retest"]["events"][-3:],
                "liquidity": {"method": liq["method"], "tolerance": liq["tolerance"],
                              "nearest_untouched_zones": nearest,
                              "recent_sweeps": liq["recent_sweeps"][-3:]},
                "aggressor_delta": None
            }
        d = deriv.get("data", {}).get(coin, {})
        liquidations = d.get("liquidations") or {}
        metrics = {k: d.get(k) for k in ("instrument", "funding", "open_interest", "long_short_ratio", "liquidations_status")}
        metrics["liquidations"] = {k: v for k, v in liquidations.items() if k != "records"}
        metrics["liquidations"]["sample_record_count"] = len(liquidations.get("records") or [])
        doc = {"schema_version": 1, "coin": coin, "snapshot_at": idx["generated_at"],
               "derivatives_generated_at": deriv.get("generated_at"), "derivatives_source": deriv.get("source"),
               "timeframes": frames, "derivatives": metrics,
               "notes": ["aggressor_delta is not collected; null is not zero",
                         "liquidity zones are price proxies; liquidation records are a sample, not market-wide"]}
        # One timeframe on each line for bounded connector line reads.
        lines = [json.dumps({"schema_version": 1, "coin": coin,
                             "snapshot_at": doc["snapshot_at"],
                             "derivatives_generated_at": doc["derivatives_generated_at"],
                             "derivatives_source": doc["derivatives_source"],
                             "notes": doc["notes"]}, separators=(",", ":"), allow_nan=False)[:-1] + ',',
                 '"timeframes": {']
        lines.extend(json.dumps(tf) + ":" + json.dumps(frame, separators=(",", ":"), allow_nan=False)
                     + ("," if i < len(frames)-1 else "") for i, (tf, frame) in enumerate(frames.items()))
        lines.extend(['},"derivatives":' + json.dumps(metrics, separators=(",", ":"), allow_nan=False), "}"])
        (report_dir / (coin + ".json")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Remove reports for coins no longer configured.
    for path in report_dir.glob("*.json"):
        if path.stem not in coins:
            path.unlink()
    manifest = {"schema_version": 1, "snapshot_at": idx["generated_at"],
                "derivatives_generated_at": deriv.get("generated_at"),
                "checked_at": health["checked_at"], "status": health["status"],
                "valid_datasets": len(validated), "expected_datasets": health["expected_datasets"],
                "coins": coins, "timeframes": list(FRAMES),
                "paths": {coin: str(report_dir / (coin + ".json")) for coin in coins}}
    (root / "report-summary.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")

def main():
    issues=[]; warnings=[]; good=0; validated={}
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
                validated[(coin, tf)]={k: closed[-1][k] for k in ('open','high','low','close','volume')}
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
    if not any(d.get('generated_at') != idx.get('generated_at') for d in (tech, charts)):
        write_report(idx,tech,deriv,charts,out,coins,validated)
    else:
        (root/'report-summary.json').unlink(missing_ok=True)
    print(json.dumps(out,indent=2))

if __name__=="__main__": main()
