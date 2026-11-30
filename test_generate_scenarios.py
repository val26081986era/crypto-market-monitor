import unittest
from generate_scenarios import generate
class GeneratorTests(unittest.TestCase):
    def test_watch_only(self):
        def tf(close):
            return {"close":close,"ema":{"50":100}}
        t={"close":100,"atr14":2,"ema":{"50":100},
           "last_closed_time":1000,
           "structure":{"support_candidates":[98],"resistance_candidates":[102]}}
        data={"data":{"BTC":{"15m":t,"1h":tf(90),"4h":tf(90),"1d":tf(90)}}}
        plans=generate(data,["BTC"],1000)
        self.assertEqual(len(plans),2)
        self.assertEqual({p["status"] for p in plans},{"WATCH"})
        self.assertEqual(next(p for p in plans if p["direction"]=="SHORT")["priority"],"higher")
        self.assertEqual(next(p for p in plans if p["direction"]=="LONG")["priority"],"countertrend")
    def test_invalid_atr(self):
        x={"close":100,"atr14":0}
        self.assertEqual(generate({"data":{"BTC":{"15m":x}}},["BTC"],1000),[])
if __name__=="__main__":
    unittest.main()
