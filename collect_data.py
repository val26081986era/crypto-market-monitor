
import json
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

COINS = ["BTC", "ETH", "SOL", "BNB"]
FRAMES = {"15m": 900, "1h": 3600,
          "4h": 14400, "1d": 86400}
LIMIT = 300


def request(url, params):
    url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url, headers={"User-Agent": "CryptoMonitor/1.0"}
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def binance(symbol, tf):
    data = request(
        "https://fapi.binance.com/fapi/v1/klines",
        {"symbol": symbol, "interval": tf,
         "limit": LIMIT}
    )
    return [row[:6] for row in data]


def bybit(symbol, tf):
    intervals = {
        "15m": "15", "1h": "60",
        "4h": "240", "1d": "D"
    }
    data = request(
        "https://api.bybit.com/v5/market/kline",
        {"category": "linear", "symbol": symbol,
         "interval": intervals[tf], "limit": LIMIT}
    )
    return [row[:6] for row in data["result"]["list"]]


def okx(symbol, tf):
    intervals = {
        "15m": "15m", "1h": "1H",
        "4h": "4H", "1d": "1Dutc"
    }
    instrument = symbol[:-4] + "-USDT-SWAP"
    data = request(
        "https://www.okx.com/api/v5/market/candles",
        {"instId": instrument,
         "bar": intervals[tf], "limit": LIMIT}
    )
    return [row[:6] for row in data["data"]]


def collect(symbol, tf):
    errors = []
    for source in [binance, bybit, okx]:
        try:
            rows = source(symbol, tf)
            candles = []
            now = int(time.time() * 1000)
            for row in rows:
                ts = int(row[0])
                candles.append({
                    "time": ts,
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                    "closed": ts + FRAMES[tf]*1000 <= now
                })
            candles.sort(key=lambda x: x["time"])
            if len(candles) < 250:
                raise ValueError("Insufficient candles")
            if now - candles[-1]["time"] > FRAMES[tf]*1000 + 300000:
                raise ValueError("Stale candles")
            return {
                "source": source.__name__,
                "symbol": symbol,
                "timeframe": tf,
                "retrieved_at": datetime.now(
                    timezone.utc).isoformat(),
                "candles": candles,
                "previous_errors": errors
            }
        except Exception as e:
            errors.append({
                "source": source.__name__,
                "error": str(e)
            })
    return {"errors": errors}


def main():
    result = {
        "generated_at": datetime.now(
            timezone.utc).isoformat(),
        "market": "USDT perpetual futures",
        "data": {}
    }
    success = 0

    for coin in COINS:
        result["data"][coin] = {}
        for tf in FRAMES:
            print("Collecting", coin, tf)
            item = collect(coin + "USDT", tf)
            result["data"][coin][tf] = item
            if "candles" in item:
                success += 1
                print("OK:", item["source"],
                      len(item["candles"]))
            else:
                print("FAILED:", item["errors"])
            time.sleep(0.5)

    result["successful_datasets"] = success
    result["expected_datasets"] = 16

    Path("data").mkdir(exist_ok=True)
    Path("data/latest.json").write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )
    print("Completed:", success, "/ 16")


if __name__ == "__main__":
    main()
          
