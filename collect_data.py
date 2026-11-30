
import json
import re
import urllib.error
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

def load_coins():
    coins = json.loads(Path("coins.json").read_text(encoding="utf-8"))
    if not isinstance(coins, list) or not coins or any(
        not isinstance(c, str) or not re.fullmatch(r"[A-Z0-9]{2,15}", c)
        for c in coins
    ) or len(set(coins)) != len(coins):
        raise ValueError("Invalid coins.json")
    return coins

FRAMES = {"15m": 900, "1h": 3600,
          "4h": 14400, "1d": 86400}
LIMIT = 300


def request(url, params):
    url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url, headers={"User-Agent": "CryptoMonitor/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read(500).decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {body}") from e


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

    coins = load_coins()
    # Remove only generated timeframe files for excluded coins.
    for base, suffix in ((Path("data"), ".json"), (Path("data/charts"), ".png")):
        if base.exists():
            for folder in base.iterdir():
                if folder.is_dir() and re.fullmatch(r"[A-Z0-9]{2,15}", folder.name) and folder.name not in coins:
                    for tf in FRAMES:
                        (folder / (tf + suffix)).unlink(missing_ok=True)
                    if not any(folder.iterdir()):
                        folder.rmdir()
    index = {}
    diagnostics = []
    for coin in coins:
        result["data"][coin] = {}
        for tf in FRAMES:
            print("Collecting", coin, tf)
            item = collect(coin + "USDT", tf)
            result["data"][coin][tf] = item
            path = Path("data") / coin / (tf + ".json")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(item, separators=(",", ":")), encoding="utf-8")
            metadata = {k: v for k, v in item.items() if k != "candles"}
            metadata["count"] = len(item.get("candles", []))
            metadata["path"] = str(path)
            index.setdefault(coin, {})[tf] = metadata
            for error in item.get("previous_errors", item.get("errors", [])):
                diagnostics.append({"coin": coin, "timeframe": tf, **error})
                print("SOURCE ERROR:", coin, tf, error)
            if "candles" in item:
                success += 1
                print("OK:", item["source"],
                      len(item["candles"]))
            else:
                print("FAILED:", item["errors"])
            time.sleep(0.5)

    result["successful_datasets"] = success
    result["expected_datasets"] = len(coins) * len(FRAMES)
    result["generated_at"] = datetime.now(timezone.utc).isoformat()

    Path("data").mkdir(exist_ok=True)
    Path("data/latest.json").write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )
    summary = {k: v for k, v in result.items() if k != "data"}
    summary["data"] = index
    Path("data/index.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    Path("data/diagnostics.json").write_text(json.dumps({
        "generated_at": result["generated_at"], "errors": diagnostics
    }, indent=2), encoding="utf-8")
    print("Completed:", success, "/", result["expected_datasets"])


if __name__ == "__main__":
    main()
          
