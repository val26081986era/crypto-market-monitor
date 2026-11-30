"""Public OKX derivatives snapshots, with explicit missing data."""
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from collect_data import request, load_coins

BASE = "https://www.okx.com"

def fetch(path, params):
    r = request(BASE+path, params)
    if r.get("code") != "0" or not r.get("data"):
        raise ValueError(str(r)[:500])
    return r["data"]

def num(v):
    x = float(v)
    if not math.isfinite(x):
        raise ValueError("Non-finite value")
    return x

def timestamp(v):
    t = int(v)
    if abs(time.time()*1000-t)>300000:
        raise ValueError("Snapshot timestamp outside five minutes")
    return t

def main():
    root=Path("data")
    path=root/"derivatives.json"
    try:
        prev=json.loads(path.read_text())
    except (OSError,ValueError):
        prev={}
    out={"source":"okx","market":"USDT perpetual swaps","data":{},"errors":[]}
    for coin in load_coins():
        inst=coin+"-USDT-SWAP"
        item={"instrument":inst,"funding":None,"open_interest":None,"long_short_ratio":None,"liquidations":None}
        out["data"][coin]=item
        for key in ("funding","open_interest","long_short_ratio"):
            try:
                if key=="funding":
                    r=fetch("/api/v5/public/funding-rate",{"instId":inst})[0]
                    item[key]={"rate":num(r["fundingRate"]),"funding_time":int(r["fundingTime"]),"next_funding_time":int(r["nextFundingTime"]),"timestamp":timestamp(r["ts"])}
                elif key=="open_interest":
                    r=fetch("/api/v5/public/open-interest",{"instType":"SWAP","instId":inst})[0]
                    v={"contracts":num(r["oi"]),"base_currency":num(r["oiCcy"]),"usd":num(r["oiUsd"]),"timestamp":timestamp(r["ts"]),"change_contracts_pct":None}
                    old=prev.get("data",{}).get(coin,{}).get(key)
                    if old and old.get("contracts",0)>0 and 0<v["timestamp"]-old["timestamp"]<=3600000:
                        v["change_contracts_pct"]=(v["contracts"]/old["contracts"]-1)*100
                        v["change_interval_seconds"]=(v["timestamp"]-old["timestamp"])/1000
                    item[key]=v
                else:
                    rows=fetch("/api/v5/rubik/stat/contracts/long-short-account-ratio",{"ccy":coin,"period":"5m"})
                    r=max(rows,key=lambda x:int(x[0]))
                    t=int(r[0])
                    if not 0<=time.time()*1000-t<=900000:
                        raise ValueError("Ratio stale or future")
                    item[key]={"ratio":num(r[1]),"timestamp":t,"period":"5m","scope":"OKX currency-level contract accounts"}
            except Exception as e:
                out["errors"].append({"coin":coin,"metric":key,"error":str(e)})
        item["liquidations_status"]="not_implemented"
    out["generated_at"]=datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(out,indent=2,allow_nan=False))
    print("Derivatives errors:",out["errors"])

if __name__=="__main__":
    main()
