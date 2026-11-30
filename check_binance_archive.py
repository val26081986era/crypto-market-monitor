"""Check official Binance historical futures archive separately from live feeds."""
import csv, hashlib, io, json, zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import urlopen
from collect_data import load_coins

def read(url):
    with urlopen(url, timeout=15) as r:
        return r.read(8_000_000)

def main():
    day=(datetime.now(timezone.utc)-timedelta(days=1)).date().isoformat()
    out={"source":"binance_public_archive","live":False,"date":day,"data":{},"errors":[]}
    for coin in load_coins():
        symbol=coin+"USDT"
        for frame,count in (("15m",96),("1h",24),("4h",6),("1d",1)):
            key=coin+"/"+frame
            url=f"https://data.binance.vision/data/futures/um/daily/klines/{symbol}/{frame}/{symbol}-{frame}-{day}.zip"
            try:
                raw=read(url)
                checksum=read(url+".CHECKSUM").decode().split()[0]
                if hashlib.sha256(raw).hexdigest()!=checksum:
                    raise ValueError("Checksum mismatch")
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    rows=list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode())))
                rows=[r for r in rows if r and r[0].isdigit()]
                if len(rows)!=count:
                    raise ValueError("Unexpected candle count")
                out["data"][key]={"count":len(rows),"first_open_time":int(rows[0][0]),"last_open_time":int(rows[-1][0]),"last_close":float(rows[-1][4]),"checksum_verified":True}
            except Exception as e:
                out["errors"].append({"dataset":key,"error":str(e)})
    out["generated_at"]=datetime.now(timezone.utc).isoformat()
    Path("data/binance_archive.json").write_text(json.dumps(out,indent=2))
    print("Archive datasets",len(out["data"]),"errors",out["errors"])

if __name__=="__main__":
    main()
