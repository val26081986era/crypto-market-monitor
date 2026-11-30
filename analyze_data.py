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

def rsi_series(x, n=14):
    out = [None] * min(n, len(x))
    if len(x) <= n:
        return out
    d = [b-a for a,b in zip(x,x[1:])]
    g = mean(max(v,0) for v in d[:n])
    l = mean(max(-v,0) for v in d[:n])
    def value():
        return 100-100/(1+g/l) if l else (100 if g else 50)
    out.append(value())
    for v in d[n:]:
        g = (g*(n-1)+max(v,0))/n
        l = (l*(n-1)+max(-v,0))/n
        out.append(value())
    return out

def divergences(c, wing=3, max_gap=60):
    r = rsi_series([b["close"] for b in c])
    events = []
    for field in ("low","high"):
        prev = None
        for j in range(wing,len(c)-wing):
            p = c[j][field]
            neighbors = c[j-wing:j]+c[j+1:j+wing+1]
            valid = all(p < b[field] for b in neighbors) if field=="low" else all(p > b[field] for b in neighbors)
            if not valid or r[j] is None:
                continue
            if prev is not None and j-prev <= max_gap:
                q = c[prev][field]
                kind = None
                if field=="low":
                    if p<q and r[j]>r[prev]: kind="regular_bullish"
                    elif p>q and r[j]<r[prev]: kind="hidden_bullish"
                else:
                    if p>q and r[j]<r[prev]: kind="regular_bearish"
                    elif p<q and r[j]>r[prev]: kind="hidden_bearish"
                if kind:
                    events.append({"type":kind,"first_time":c[prev]["time"],"second_time":c[j]["time"],"confirmed_at":c[j+wing]["time"],"first_price":q,"second_price":p,"first_rsi":r[prev],"second_rsi":r[j],"age_closed_bars":len(c)-1-j-wing})
            prev = j
    events.sort(key=lambda e:e["confirmed_at"])
    return {"pivot_wing":wing,"max_gap_bars":max_gap,"rsi_sampling":"price_pivot_bar","events":events[-10:]}

def fibonacci(c, wing=3):
    pivots = []
    for j in range(wing,len(c)-wing):
        neighbors = c[j-wing:j]+c[j+1:j+wing+1]
        high = all(c[j]["high"]>b["high"] for b in neighbors)
        low = all(c[j]["low"]<b["low"] for b in neighbors)
        if high == low:
            continue
        side = "high" if high else "low"
        p = {"side":side,"price":c[j][side],"time":c[j]["time"],"confirmed_at":c[j+wing]["time"]}
        if pivots and pivots[-1]["side"]==side:
            if (side=="high" and p["price"]>pivots[-1]["price"]) or (side=="low" and p["price"]<pivots[-1]["price"]):
                pivots[-1]=p
        else:
            pivots.append(p)
    if len(pivots)<2:
        return None
    a,b=pivots[-2:]
    delta=b["price"]-a["price"]
    if not delta or (delta>0)!=(b["side"]=="high"):
        return None
    return {"start":a,"end":b,"direction":"up" if delta>0 else "down",
            "retracements":{str(k):b["price"]-delta*k for k in (0.236,0.382,0.5,0.618,0.786)},
            "extensions":{str(k):a["price"]+delta*k for k in (1.272,1.618)}}

def liquidity(c, atr, wing=3, lookback=100):
    """Price-based liquidity proxies, not observed orders."""
    tolerance = max(atr*0.15, c[-1]["close"]*0.0005)
    zones, sweeps = [], []
    for field in ("high","low"):
        pivots = []
        for j in range(max(wing,len(c)-lookback),len(c)-wing):
            p = c[j][field]
            neighbors = c[j-wing:j]+c[j+1:j+wing+1]
            if all(p>b[field] for b in neighbors) if field=="high" else all(p<b[field] for b in neighbors):
                pivots.append((j,p))
        groups = []
        for j,p in pivots:
            group = next((g for g in groups if max([p]+[v for _,v in g])-min([p]+[v for _,v in g])<=tolerance),None)
            if group is None:
                groups.append([(j,p)])
            else:
                group.append((j,p))
        for g in groups:
            level = max(v for _,v in g) if field=="high" else min(v for _,v in g)
            confirmed = g[-1][0]+wing
            hit = next((i for i in range(confirmed+1,len(c)) if (c[i][field]>level if field=="high" else c[i][field]<level)),None)
            z = {"side":"BSL" if field=="high" else "SSL","type":("EQH" if field=="high" else "EQL") if len(g)>1 else "single_pivot","level":level,"touches":len(g),"pivot_times":[c[j]["time"] for j,_ in g],"confirmed_at":c[confirmed]["time"],"status":"untouched" if hit is None else "breached"}
            if hit is not None:
                b=c[hit]
                if (b["close"]<level if field=="high" else b["close"]>level):
                    z["status"]="swept"
                    sweeps.append({"side":z["side"],"level":level,"time":b["time"],"close":b["close"],"age_closed_bars":len(c)-1-hit})
            zones.append(z)
    zones.sort(key=lambda z:abs(z["level"]-c[-1]["close"]))
    sweeps.sort(key=lambda s:s["time"])
    return {"method":"price_proxy","tolerance":tolerance,"lookback_bars":lookback,"zones":zones,"recent_sweeps":sweeps[-10:]}

def breakout_retest(c, wing=3, window=12):
    """Causal close-based breaks and subsequent retests."""
    levels = {}
    events = []
    tr = [max(b["high"]-b["low"],abs(b["high"]-a["close"]),abs(b["low"]-a["close"])) for a,b in zip(c,c[1:])]
    atr = None
    for i,b in enumerate(c):
        if i==14:
            atr=mean(tr[:14])
        elif i>14:
            atr=(atr*13+tr[i-1])/14
        j=i-wing
        if j>=wing:
            neighbors=c[j-wing:j]+c[j+1:i+1]
            for field in ("high","low"):
                p=c[j][field]
                if (all(p>q[field] for q in neighbors) if field=="high" else all(p<q[field] for q in neighbors)):
                    levels[field]=(p,c[j]["time"])
        for e in events:
            if e["status"]!="pending":
                continue
            age=i-e["index"]
            if age>window:
                e["status"]="expired"
                continue
            if age<1:
                continue
            level,tol=e["level"],e["tolerance"]
            up=e["direction"]=="bullish"
            if (b["close"]<level-tol if up else b["close"]>level+tol):
                e["status"]="failed"
            elif b["low"]<=level+tol and b["high"]>=level-tol and (b["close"]>level+tol if up else b["close"]<level-tol):
                e["status"]="retested"
            if e["status"]!="pending":
                e["resolved_at"]=b["time"]
        if atr is None:
            continue
        for field,(level,t) in list(levels.items()):
            tol=max(atr*0.1,level*0.0003)
            up=field=="high"
            if (c[i-1]["close"]<=level+tol<b["close"] if up else c[i-1]["close"]>=level-tol>b["close"]):
                events.append({"index":i,"time":b["time"],"pivot_time":t,"direction":"bullish" if up else "bearish","level":level,"tolerance":tol,"break_close":b["close"],"status":"pending"})
                del levels[field]
    return {"window_bars":window,"events":[{k:v for k,v in e.items() if k!="index"} for e in events[-20:]]}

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
            "close":x[-1],"structure":structure(c),"divergences":divergences(c),"fibonacci":fibonacci(c),"breakout_retest":breakout_retest(c),"liquidity":liquidity(c,wilder(tr,14)),"rsi14":rsi,"ema":{str(n):ema(x,n)[-1] for n in (20,50,100,200)},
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
