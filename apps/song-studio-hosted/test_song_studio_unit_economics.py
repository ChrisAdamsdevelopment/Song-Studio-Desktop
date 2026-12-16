import unittest
from decimal import Decimal
from song_studio_unit_economics import ModelRate, estimate_attempt, summarize_operations, package_budget

class EconomicsTests(unittest.TestCase):
    def setUp(self):
        rate=ModelRate("nvidia","fixture","1","3","hypothetical test tariff")
        self.rates={("nvidia","fixture"):rate}
        self.receipt={"provider":"nvidia","actual_model":"fixture","usage":{"prompt_tokens":8000,"completion_tokens":2000,"total_tokens":10000}}
    def attempt(self,i,receipt=None):
        return {"attempt_id":i,"receipt":self.receipt if receipt is None else receipt}
    def test_cost(self):
        self.assertEqual(estimate_attempt(self.receipt,self.rates),Decimal(".014"))
    def test_failed_spend_counted(self):
        out=summarize_operations([{"operation_id":"1","delivered":True,"attempts":[self.attempt("a")]},{"operation_id":"2","delivered":False,"attempts":[self.attempt("b")]}],self.rates)
        self.assertEqual(out["estimated_cost_per_completed_usd"],Decimal(".028"))
    def test_unknown_not_free(self):
        out=summarize_operations([{"operation_id":"1","delivered":True,"attempts":[self.attempt("a"),self.attempt("b",{})]}],self.rates)
        self.assertEqual(out["unknown_attempts"],1)
        self.assertIsNone(out["estimated_cost_per_completed_usd"])
        self.assertIsNone(estimate_attempt(dict(self.receipt,actual_model="other"),self.rates))
    def test_duplicate_attempt_rejected(self):
        with self.assertRaises(ValueError):summarize_operations([{"operation_id":"1","delivered":True,"attempts":[self.attempt("a"),self.attempt("a")]}],self.rates)
    def test_monthly_budget(self):
        b=package_budget(999,50,billing_rate=".007",non_inference_cents=100)
        self.assertEqual(b["net_after_fees_usd"],Decimal("9.33"))
        self.assertEqual(b["inference_budget_per_credit_usd"],Decimal(".02674"))
    def test_invalid_values(self):
        for x in ("NaN","-1","Infinity",True):
            with self.assertRaises(ValueError):ModelRate("nvidia","fixture",x,"3","test")
        with self.assertRaises(ValueError):package_budget(999,0)
        self.assertIsNone(estimate_attempt(dict(self.receipt,usage={"prompt_tokens":True,"completion_tokens":4}),self.rates))
if __name__=="__main__":unittest.main()
