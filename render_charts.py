"""Render closed-candle charts from the same datasets as technical analysis."""
import json
from pathlib import Path
from datetime import datetime, timezone
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from analyze_data import ema, rsi_series

def overlays(p,r,c,start,tech,lo,hi):
    times={b["time"]:i for i,b in enumerate(c) if i>=start}
    end=len(c)-1
    span=max(hi-lo,hi*.0001)
    def level(y,label,color,style=":"):
        if lo<=y<=hi:
            p.hlines(y,max(start,end-24),end+1,color=color,linestyle=style,linewidth=.8,alpha=.7)
            p.annotate(label,(end+1,y),fontsize=6,color=color,va="center")
    s=tech["structure"]
    for e in s["highs"]+s["lows"]:
        i=times.get(e["time"])
        if i is not None:
            p.annotate(e["label"],(i,e["price"]),xytext=(0,8 if e["label"] in ("HH","LH") else -10),textcoords="offset points",ha="center",fontsize=7)
    for e in s["events"]:
        i=times.get(e["time"])
        if i is not None:
            color="#16845b" if e["direction"]=="bullish" else "#d44b4b"
            p.scatter(i,e["close"],marker="^" if e["direction"]=="bullish" else "v",color=color,s=25)
            p.annotate(e["type"],(i,e["close"]),xytext=(0,12),textcoords="offset points",fontsize=7,color=color)
    for e in tech["divergences"]["events"][-4:]:
        a,b=times.get(e["first_time"]),times.get(e["second_time"])
        if a is not None and b is not None:
            color="#16845b" if e["type"].endswith("bullish") else "#d44b4b"
            p.plot([a,b],[e["first_price"],e["second_price"]],color=color,linestyle="--",linewidth=1.2)
            r.plot([a,b],[e["first_rsi"],e["second_rsi"]],color=color,linewidth=1.5)
            r.annotate(e["type"].replace("_"," "),(b,e["second_rsi"]),fontsize=6,color=color)
    fib=tech.get("fibonacci") or {}
    for k,y in fib.get("retracements",{}).items():
        level(y,"Fib "+k,"#8754b3")
    for k,y in fib.get("extensions",{}).items():
        level(y,"Ext "+k,"#8754b3")
    for e in [z for z in tech["liquidity"]["zones"] if z["status"]=="untouched"][:4]:
        level(e["level"],e["side"]+" "+e["type"],"#357ac4","--")
    for e in tech["breakout_retest"]["events"][-4:]:
        i=times.get(e["time"])
        if i is not None:
            p.scatter(i,e["break_close"],marker="x",color="#d99b18",s=30)
        j=times.get(e.get("resolved_at"))
        if j is not None:
            p.annotate(e["status"],(j,c[j]["close"]),xytext=(0,-16),textcoords="offset points",fontsize=7,color="#9b6b10")
    p.set_xlim(start-1,end+12)

def plot(raw, tech, coin, tf, path):
    c=[b for b in raw["candles"] if b["closed"]]
    close=[b["close"] for b in c]
    start=max(0,len(c)-100)
    x=list(range(start,len(c)))
    fig,axes=plt.subplots(4,1,figsize=(13,9),sharex=True,gridspec_kw={"height_ratios":[5,1,1.4,1.4]},layout="constrained")
    try:
        p,v,r,m=axes
        lo=min(b["low"] for b in c[start:]); hi=max(b["high"] for b in c[start:])
        for i in x:
            b=c[i]; color="#16845b" if b["close"]>=b["open"] else "#d44b4b"
            p.vlines(i,b["low"],b["high"],color=color,linewidth=.8)
            p.add_patch(Rectangle((i-.32,min(b["open"],b["close"])),.64,max(abs(b["close"]-b["open"]),(hi-lo)*.0004),color=color))
            v.bar(i,b["volume"],color=color,width=.65)
        for n,color in zip((20,50,100,200),("#d99b18","#357ac4","#8754b3","#555555")):
            series=ema(close,n)
            p.plot(x,series[start:],label=f"EMA {n}",color=color,linewidth=1)
        for key,color in (("prior_20_high","#d44b4b"),("prior_20_low","#16845b")):
            p.axhline(tech[key],color=color,linestyle="--",alpha=.7,label=key.replace("prior_20_","20-bar "))
        p.set_ylim(lo-(hi-lo)*.08,hi+(hi-lo)*.08)
        p.legend(loc="upper left",ncol=3,fontsize=8)
        rs=rsi_series(close)
        r.plot(x,rs[start:],color="#8754b3")
        r.axhline(70,linestyle="--",color="gray");r.axhline(30,linestyle="--",color="gray");r.set_ylim(0,100)
        fast,slow=ema(close,12),ema(close,26)
        mac=[a-b for a,b in zip(fast,slow) if a is not None and b is not None]
        sig=ema(mac,9); offset=len(close)-len(mac)
        mx=[i for i in x if i>=offset and sig[i-offset] is not None]
        m.plot(mx,[mac[i-offset] for i in mx],label="MACD")
        m.plot(mx,[sig[i-offset] for i in mx],label="Signal")
        m.bar(mx,[mac[i-offset]-sig[i-offset] for i in mx],alpha=.35)
        m.legend(fontsize=8)
        for ax,label in zip(axes,("USDT","Volume (source units)","RSI 14","MACD")):
            ax.set_ylabel(label);ax.grid(alpha=.15)
        ticks=x[::max(1,len(x)//6)]
        m.set_xticks(ticks,[datetime.fromtimestamp(c[i]["time"]/1000,timezone.utc).strftime("%m-%d %H:%M") for i in ticks],rotation=20)
        overlays(p,r,c,start,tech,lo,hi)
        p.set_title(f"{coin} / USDT | {tf} | {raw['source'].upper()} | closed candles | UTC")
        path.parent.mkdir(parents=True,exist_ok=True)
        fig.savefig(path,dpi=110)
    finally:
        plt.close(fig)

def main():
    root=Path("data")
    idx=json.loads((root/"index.json").read_text())
    tech=json.loads((root/"technicals.json").read_text())
    out={"generated_at":idx["generated_at"],"charts":[],"errors":[]}
    for coin,frames in idx["data"].items():
        for tf,meta in frames.items():
            path=root/"charts"/coin/(tf+".png")
            try:
                raw=json.loads(Path(meta["path"]).read_text())
                plot(raw,tech["data"][coin][tf],coin,tf,path)
                out["charts"].append({"coin":coin,"timeframe":tf,"path":str(path),"source":raw["source"],"last_closed_time":tech["data"][coin][tf]["last_closed_time"]})
            except Exception as e:
                path.unlink(missing_ok=True)
                out["errors"].append({"coin":coin,"timeframe":tf,"error":str(e)})
    (root/"charts_index.json").write_text(json.dumps(out,indent=2))
    print("Charts:",len(out["charts"]),out["errors"])
    if not out["charts"]: raise SystemExit(1)

if __name__=="__main__":
    main()
