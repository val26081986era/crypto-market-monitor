import unittest
from scenario_ledger import sync,BAR_MS

def bar(t,close,hi=None,lo=None):
    return {"time":t,"close":close,"high":hi if hi is not None else close,
            "low":lo if lo is not None else close,"closed":True}
def candidate(t=2*BAR_MS):
    return {"snapshot_at":"1970-01-01T00:30:00+00:00",
            "plans":[{"id":"BTC-LONG-1","coin":"BTC","direction":"LONG","source":"okx","status":"WATCH",
                      "created_at_ms":t,"trigger":100,"sl":95,"tp1":105,"tp2":110}]}
def data(bars):
    return {"BTC":{"source":"okx","candles":bars}}
class LedgerTests(unittest.TestCase):
    def test_prepublication_candle_cannot_trigger_entry(self):
        c=candidate(t=BAR_MS+1000)
        c["snapshot_at"]="1970-01-01T00:15:01+00:00"
        l=sync({"records":[]},c,data([bar(0,99),bar(BAR_MS,99)]))
        sync(l,c,data([bar(0,99),bar(BAR_MS,101),bar(2*BAR_MS,101)]))
        self.assertEqual(l["records"][0]["status"],"watch")
        self.assertIsNone(l["records"][0]["entry"])

    def test_valid_watch_baseline_is_not_quarantined(self):
        c=candidate()
        ds=data([bar(BAR_MS,99)])
        l=sync({"records":[]},c,ds)
        sync(l,c,ds)
        self.assertEqual(l["records"][0]["status"],"watch")

    def test_legacy_prepublication_entry_quarantined(self):
        c=candidate()
        old={"id":"old","coin":"BTC","direction":"LONG","source":"okx",
             "status":"open","created_at_ms":BAR_MS+1000,
             "last_processed_ms":BAR_MS,"previous_close":101,
             "entry":{"time":BAR_MS,"price":101}}
        l=sync({"records":[old]},c,data([bar(0,99),bar(BAR_MS,101)]))
        self.assertEqual(l["records"][0]["status"],"invalid_precreation")
        self.assertEqual(len(l["records"]),2)

    def test_dedup(self):
        c=candidate()
        ds=data([bar(BAR_MS,99)])
        l=sync({"records":[]},c,ds)
        sync(l,c,ds)
        self.assertEqual(len(l["records"]),1)
    def test_entry_then_tp2(self):
        c=candidate()
        l=sync({"records":[]},c,data([bar(BAR_MS,99)]))
        sync(l,c,data([bar(BAR_MS,99),bar(2*BAR_MS,101),bar(3*BAR_MS,111,111,100)]))
        self.assertEqual(l["records"][0]["status"],"tp2")
    def test_same_bar_ambiguous(self):
        c=candidate()
        l=sync({"records":[]},c,data([bar(BAR_MS,99)]))
        sync(l,c,data([bar(BAR_MS,99),bar(2*BAR_MS,101),bar(3*BAR_MS,100,111,94)]))
        self.assertEqual(l["records"][0]["status"],"ambiguous")
    def test_missing_bar(self):
        c=candidate()
        l=sync({"records":[]},c,data([bar(BAR_MS,99)]))
        sync(l,c,data([bar(BAR_MS,99),bar(3*BAR_MS,101)]))
        self.assertEqual(l["records"][0]["status"],"data_gap")
    def test_no_instant_tp_on_entry(self):
        c=candidate()
        l=sync({"records":[]},c,data([bar(BAR_MS,99)]))
        sync(l,c,data([bar(BAR_MS,99),bar(2*BAR_MS,106,108,98)]))
        self.assertEqual(l["records"][0]["status"],"ambiguous_entry")
if __name__=="__main__":unittest.main()
