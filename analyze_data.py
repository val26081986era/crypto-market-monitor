"""Calculate indicators from closed candles; no external dependencies."""
import json
from pathlib import Path
from statistics import mean

def ema(xs, n):
    out = [None] * (n-1)
    v = mean(xs[:n])
    out.append(v)
    for x in xs[n:]:
        v += (x-v)*2/(n+1)
        out.append(v)
    return out

def wilder(xs, n):
    v = mean(xs[:n])
    for x in xs[n:]:
        v = (v*(n-1)+x)/n
    return v

def analyze(rows):
    c = [r for r in rows if r["closed"]]
    if len(c) < 200:
        raise ValueError("Need 200 closed candles")
    x = [r["close"] for r in c]
    delta = [b-a for a,b in zip(x,x[1:])]
    gain = wilder([max(d,0) for d in delta],14)
    loss = wilder([max(-d,0) for d in delta],14)
    rsi = 100-100/(1+gain/loss) if loss else (100 if gain else 50)
    fast, slow = ema(x,12), ema(x,26)
    macd = [a-b for a,b in zip(fast,slow) if a is not None and b is not None]
    signal = ema(macd,9)[-1]
    tr = [max(b["high"]-b["low"],abs(b["high"]-a["close"]),abs(b["low"]-a["close"])) for a,b in zip(c,c[1:])]
    vol = mean([r["volume"] for r in c[-21:-1]])
    return {"closed_candles":len(c),"last_closed_time":c[-1]["time"],
            "close":x[-1],"rsi14":rsi,"ema":{str(n):ema(x,n)[-1] for n in (20,50,100,200)},
            "macd":macd[-1],"macd_signal":signal,"macd_histogram":macd[-1]-signal,
            "atr14":wilder(tr,14),"volume_ratio_20":c[-1]["volume"]/vol if vol else None,
            "prior_20_high":max(r["high"] for r in c[-21:-1]),
            "prior_20_low":min(r["low"] for r in c[-21:-1])}

def main():
    root = Path("data")
    index = json.loads((root/"index.json").read_text())
    out = {"generated_at":index["generated_at"],"data":{},"errors":[]}
    for coin, frames in index["data"].items():
        out["data"][coin] = {}
        for tf, meta in frames.items():
            try:
                raw = json.loads(Path(meta["path"]).read_text())
                out["data"][coin][tf] = {"source":raw["source"],**analyze(raw["candles"])}
            except Exception as e:
                out["errors"].append({"coin":coin,"timeframe":tf,"error":str(e)})
    out["successful_datasets"] = sum(len(v) for v in out["data"].values())
    (root/"technicals.json").write_text(json.dumps(out,indent=2,allow_nan=False))
    print("Technical datasets:",out["successful_datasets"],"errors:",out["errors"])
    if out["successful_datasets"] == 0:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
