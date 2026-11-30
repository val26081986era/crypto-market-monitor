"""Persistent paper-scenario ledger; never submits orders.

Only CLOSED 15m bars are processed. Each record is immutable once resolved.
Entries are hypothetical closes; realized P&L is deliberately not calculated.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

TERMINAL={"tp2","stopped","ambiguous","ambiguous_entry","expired","data_gap","invalid_precreation"}
MAX_WATCH_BARS=24
MAX_OPEN_BARS=96
BAR_MS=900000

def process(record, bars):
    s=record
    bars=sorted((b for b in bars if b.get("closed") and int(b["time"])>s["last_processed_ms"]),key=lambda b:int(b["time"]))
    for b in bars:
        t=int(b["time"])
        # Never evaluate an entry on a candle that opened before publication.
        # Its intrabar path may have occurred before the plan existed.
        if t < s["created_at_ms"]:
            s["previous_close"]=float(b["close"])
            s["last_processed_ms"]=t
            continue
        if t-s["last_processed_ms"]>BAR_MS:
            s["status"]="data_gap"
            s["reason"]="missing closed 15m candle; no inference across gap"
            return s
        close=float(b["close"])
        old=s["previous_close"]
        d=s["direction"]
        if s["status"]=="watch":
            crossed=(old<=s["trigger"]<close) if d=="LONG" else (old>=s["trigger"]>close)
            if crossed:
                s["entry"]={"time":t,"price":close,"type":"hypothetical_close"}
                s["status"]="open"
                if (close>=s["tp1"] if d=="LONG" else close<=s["tp1"]):
                    s["status"]="ambiguous_entry"
                    s["reason"]="entry close at or beyond TP1"
            elif t-s["created_at_ms"]>=MAX_WATCH_BARS*BAR_MS:
                s["status"]="expired"
                s["reason"]="watch expired without confirmed crossing"
        elif s["status"]=="open":
            sl_hit=(float(b["low"])<=s["sl"]) if d=="LONG" else (float(b["high"])>=s["sl"])
            tp1_hit=(float(b["high"])>=s["tp1"]) if d=="LONG" else (float(b["low"])<=s["tp1"])
            tp2_hit=(float(b["high"])>=s["tp2"]) if d=="LONG" else (float(b["low"])<=s["tp2"])
            if sl_hit and (tp1_hit or tp2_hit):
                s["status"]="ambiguous"
                s["reason"]="SL and TP touched within same 15m candle"
            elif sl_hit:
                s["status"]="stopped"
            elif tp2_hit:
                s["status"]="tp2"
            else:
                s["tp1_touched"]=s["tp1_touched"] or tp1_hit
                if t-s["entry"]["time"]>=MAX_OPEN_BARS*BAR_MS:
                    s["status"]="expired"
                    s["reason"]="open scenario exceeded tracking horizon; no P&L assigned"
        s["previous_close"]=close
        s["last_processed_ms"]=t
        if s["status"] in TERMINAL:
            s["resolved_at_ms"]=t
            break
    return s

def sync(ledger, candidates, datasets):
    records=ledger["records"]
    ids={r["id"] for r in records}
    now=int(datetime.fromisoformat(candidates["snapshot_at"].replace("Z","+00:00")).timestamp()*1000)
    # Quarantine historical records produced before strict publication-time gating.
    # Their entry timestamps and baseline may predate publication.
    for r in records:
        if r.get("status") in TERMINAL: continue
        if r.get("entry") and int(r["entry"]["time"]) < int(r["created_at_ms"]):
            r["status"]="invalid_precreation"
            r["reason"]="Legacy record processed a candle opened before scenario publication; excluded from performance statistics"
            r["invalidated_at_ms"]=now
    # First update old records; never silently skip history.
    for r in records:
        if r["status"] in TERMINAL: continue
        data=datasets.get(r["coin"])
        if not data or data.get("source")!=r["source"]:
            continue
        process(r,data["candles"])
    for p in candidates["plans"]:
        if p["id"] in ids: continue
        if p["status"]!="WATCH": continue
        if any(r["coin"]==p["coin"] and r["direction"]==p["direction"] and r["status"] not in TERMINAL for r in records):
            continue
        data=datasets.get(p["coin"])
        if not data or data.get("source")!=p["source"]: continue
        # Candle timestamps are OPEN times; only use bars fully closed by publication.
        closed=[b for b in data["candles"] if b.get("closed") and int(b["time"])+BAR_MS<=p["created_at_ms"]]
        if not closed: continue
        latest=max(closed,key=lambda b:b["time"])
        if now-int(latest["time"])>2*BAR_MS: continue
        r=dict(p)
        r.update(status="watch",entry=None,tp1_touched=False,previous_close=float(latest["close"]),
                 last_processed_ms=int(latest["time"]))
        records.append(r)
        ids.add(r["id"])
    ledger["last_snapshot_at"]=candidates["snapshot_at"]
    return ledger

def main():
    health=json.loads(Path("data/health.json").read_text())
    candidates=json.loads(Path("data/scenario_candidates.json").read_text())
    if health["status"]=="error" or health["snapshot_at"]!=candidates["snapshot_at"]:
        raise ValueError("unhealthy or inconsistent snapshot")
    path=Path("data/scenario_ledger.json")
    ledger=json.loads(path.read_text()) if path.exists() else {"schema_version":1,"records":[]}
    coins=json.loads(Path("coins.json").read_text())
    datasets={coin:json.loads((Path("data")/coin/"15m.json").read_text()) for coin in coins}
    sync(ledger,candidates,datasets)
    path.write_text(json.dumps(ledger,indent=2,ensure_ascii=False)+"\n")
    counts={}
    for r in ledger["records"]: counts[r["status"]]=counts.get(r["status"],0)+1
    print("Paper ledger:",len(ledger["records"]),"records",counts)

if __name__=="__main__":
    main()
