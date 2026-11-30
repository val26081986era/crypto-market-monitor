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


def structure(c, wing=3):
    """Confirmed strict pivots; breaks require a closed candle."""
    highs, lows, events = [], [], []
    bias = "neutral"
    broken = set()
    for i, bar in enumerate(c):
        j = i-wing
        if j >= wing:
            p = c[j]
            neighbors = c[j-wing:j]+c[j+1:i+1]
            for side, field, pivots, up, down in (
                ("high","high",highs,"HH","LH"),
                ("low","low",lows,"HL","LL")):
                v = p[field]
                valid = all(v > q[field] for q in neighbors) if side == "high" else all(v < q[field] for q in neighbors)
                if valid:
                    label = (up if v > pivots[-1]["price"] else down if v < pivots[-1]["price"] else "EQ") if pivots else None
                    pivots.append({"time":p["time"],"confirmed_at":bar["time"],"price":v,"label":label})
        if bias == "neutral" and len(highs)>=2 and len(lows)>=2:
            if highs[-1]["label"]=="HH" and lows[-1]["label"]=="HL":
                bias="bullish"
            elif highs[-1]["label"]=="LH" and lows[-1]["label"]=="LL":
                bias="bearish"
        if i == 0:
            continue
        for pivots, direction, opposite in ((highs,"bullish","bearish"),(lows,"bearish","bullish")):
            if not pivots:
                continue
            p=pivots[-1]
            key=(direction,p["time"])
            level=p["price"]
            prev=c[i-1]["close"]
            crossed=prev<=level<bar["close"] if direction=="bullish" else prev>=level>bar["close"]
            if crossed and key not in broken:
                events.append({"time":bar["time"],"direction":direction,"type":"CHoCH" if bias==opposite else "BOS" if bias==direction else "initial_break","level":level,"close":bar["close"]})
                broken.add(key)
                bias=direction
    h=highs[-1]["label"] if highs else None
    l=lows[-1]["label"] if lows else None
    trend="bullish" if (h,l)==("HH","HL") else "bearish" if (h,l)==("LH","LL") else "mixed_or_range"
    price=c[-1]["close"]
    support=sorted({p["price"] for p in lows if p["price"]<price},reverse=True)[:3]
    resistance=sorted({p["price"] for p in highs if p["price"]>price})[:3]
    return {"pivot_wing":wing,"trend":trend,"break_bias":bias,"highs":highs[-5:],"lows":lows[-5:],"events":events[-5:],"support_candidates":support,"resistance_candidates":resistance}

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
            "close":x[-1],"structure":structure(c),"rsi14":rsi,"ema":{str(n):ema(x,n)[-1] for n in (20,50,100,200)},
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
