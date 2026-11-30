import unittest
from scenario_journal import evaluate
def bar(t,o,h,l,c):
    return {"time":t,"open":o,"high":h,"low":l,"close":c,"closed":True}
class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.s={"direction":"LONG","trigger":100,"sl":95,"tp1":105,"tp2":110,"created_at_ms":200}
    def test_watch(self):
        self.assertEqual(evaluate(self.s,[bar(100,99,99,98,99),bar(200,99,100,98,99)])["status"],"watch")
    def test_tp2(self):
        self.assertEqual(evaluate(self.s,[bar(100,99,99,98,99),bar(200,99,102,99,101),bar(300,101,111,100,108)])["status"],"tp2")
    def test_stop(self):
        self.assertEqual(evaluate(self.s,[bar(100,99,99,98,99),bar(200,99,102,99,101),bar(300,101,103,94,96)])["status"],"stopped")
    def test_ambiguous(self):
        self.assertEqual(evaluate(self.s,[bar(100,99,99,98,99),bar(200,99,102,99,101),bar(300,101,111,94,100)])["status"],"ambiguous")
    def test_short(self):
        s=dict(self.s,direction="SHORT",sl=105,tp1=95,tp2=90)
        self.assertEqual(evaluate(s,[bar(100,101,102,101,101),bar(200,101,101,98,99),bar(300,99,100,89,91)])["status"],"tp2")
    def test_ignores_unclosed(self):
        self.assertEqual(evaluate(self.s,[bar(100,99,99,98,99),dict(bar(200,99,110,99,109),closed=False)])["status"],"watch")
if __name__=="__main__":
    unittest.main()
