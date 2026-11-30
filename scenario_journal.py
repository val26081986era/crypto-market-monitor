"""Evaluate explicitly recorded hypothetical scenarios; never place trades."""
import json
from datetime import datetime, timezone
from pathlib import Path

SCENARIOS = Path("scenarios.json")
OUTPUT = Path("data/scenario_journal.json")

def evaluate(s, candles):
    direction = s["direction"]
    if direction not in ("LONG", "SHORT"):
        raise ValueError("direction must be LONG or SHORT")
    trigger, sl, tp1, tp2 = (float(s[k]) for k in ("trigger", "sl", "tp1", "tp2"))
    if direction == "LONG" and not (sl < trigger < tp1 < tp2):
        raise ValueError("invalid LONG levels")
    if direction == "SHORT" and not (tp2 < tp1 < trigger < sl):
        raise ValueError("invalid SHORT levels")
    created = int(s["created_at_ms"])
    if created <= 0:
        raise ValueError("invalid created_at_ms")
    prior = None
    entered = None
    hit1 = False
    for bar in sorted(candles, key=lambda x:x["time"]):
        if not bar.get("closed", False):
            continue
        t=int(bar["time"])
        if t < created:
            prior = bar
            continue
        if entered is None:
            if prior is not None:
                close=float(bar["close"])
                old=float(prior["close"])
                crossed=(old <= trigger < close) if direction=="LONG" else (old >= trigger > close)
                if crossed:
                    # Entry is a hypothetical close-price fill, not a verified execution.
                    entered={"time":t,"price":close}
                    if (direction=="LONG" and close>=tp2) or (direction=="SHORT" and close<=tp2):
                        return {"status":"ambiguous_entry","entry":entered,"reason":"trigger close already beyond TP2"}
                    if (direction=="LONG" and close>=tp1) or (direction=="SHORT" and close<=tp1):
                        return {"status":"ambiguous_entry","entry":entered,"reason":"trigger close already beyond TP1"}
            prior=bar
            continue
        hi,lo=float(bar["high"]),float(bar["low"])
        sl_hit=(lo<=sl if direction=="LONG" else hi>=sl)
        tp2_hit=(hi>=tp2 if direction=="LONG" else lo<=tp2)
        tp1_hit=(hi>=tp1 if direction=="LONG" else lo<=tp1)
        if sl_hit and (tp1_hit or tp2_hit):
            return {"status":"ambiguous","entry":entered,"tp1_touched":hit1 or tp1_hit,"resolved_at":t,"reason":"SL and TP touched within same candle"}
        if sl_hit:
            return {"status":"stopped","entry":entered,"tp1_touched":hit1,"resolved_at":t}
        if tp2_hit:
            return {"status":"tp2","entry":entered,"tp1_touched":True,"resolved_at":t}
        if tp1_hit:
            hit1=True
        prior=bar
    if entered is None:
        return {"status":"watch","entry":None,"tp1_touched":False}
    return {"status":"open","entry":entered,"tp1_touched":hit1}

def main():
    scenarios=json.loads(SCENARIOS.read_text(encoding="utf-8"))
    if not isinstance(scenarios,list):
        raise ValueError("scenarios.json must be a list")
    ids=set()
    results=[]
    for s in scenarios:
        sid=s["id"]
        if not isinstance(sid,str) or not sid or sid in ids:
            raise ValueError("scenario IDs must be unique nonempty strings")
        ids.add(sid)
        coin=s["coin"]
        if coin not in json.loads(Path("coins.json").read_text()):
            raise ValueError("coin not in coins.json")
        source=s.get("source","okx")
        path=Path("data")/coin/"15m.json"
        dataset=json.loads(path.read_text())
        if dataset.get("source")!=source:
            results.append({"id":sid,"coin":coin,"status":"unavailable","reason":"exchange source mismatch"})
            continue
        bars=dataset["candles"]
        if bars and int(s["created_at_ms"])<int(bars[0]["time"]):
            results.append({"id":sid,"coin":coin,"status":"unavailable","reason":"history does not cover scenario creation"})
            continue
        results.append({"id":sid,"coin":coin,"direction":s["direction"],"source":source,
                        "trigger":s["trigger"],"sl":s["sl"],"tp1":s["tp1"],"tp2":s["tp2"],
                        **evaluate(s,bars)})
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps({"generated_at":datetime.now(timezone.utc).isoformat(),
                                   "scenario_count":len(scenarios),"results":results},indent=2))
    print("Evaluated",len(results),"scenarios; no trades executed")

if __name__=="__main__":
    main()
