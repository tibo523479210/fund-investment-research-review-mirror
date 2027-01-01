#!/usr/bin/env python3
"""fix5 tests: F5-1..F5-6 positive/negative/boundary + cross-impact."""
import copy, datetime, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from common import (load_config, validate_schema, parse_date_strict,
    parse_ts_strict, normalize_research_key, normalize_fund_code, is_peak_time)
from ledger import Ledger, BudgetExceeded, PricingError
import veto_state
from audit_citations import raw_text_audit_evidence, audit_claims

CFG = load_config()
SH = datetime.timezone(datetime.timedelta(hours=8))
def at(y,mo,d,h,mi=0): return datetime.datetime(y,mo,d,h,mi,tzinfo=SH)
# 2027-01-04 is Monday
class F51Peak(unittest.TestCase):
    def test_auto_peak_weekday(self):
        self.assertTrue(is_peak_time(at(2027,1,4,9,0)))
        self.assertTrue(is_peak_time(at(2027,1,4,11,59)))
        self.assertFalse(is_peak_time(at(2027,1,4,12,0)))
        self.assertTrue(is_peak_time(at(2027,1,4,14,0)))
        self.assertFalse(is_peak_time(at(2027,1,4,18,0)))
        self.assertFalse(is_peak_time(at(2027,1,4,8,59)))
    def test_weekend_holiday_utc(self):
        self.assertFalse(is_peak_time(at(2027,1,2,10,0)))  # Saturday
        self.assertFalse(is_peak_time(at(2027,1,4,10,0), holidays=["2027-01-04"]))
        utc = datetime.datetime(2027,1,4,2,0,tzinfo=datetime.timezone.utc)  # 10:00 SH
        self.assertTrue(is_peak_time(utc))
    def test_ledger_auto_and_override(self):
        led = Ledger(CFG,"R",now_fn=lambda: at(2027,1,4,10,0))
        self.assertEqual(led.cost(1000000,0), 2.0)       # auto peak
        self.assertEqual(led.cost(1000000,0,peak=False), 1.0)  # override
        led2 = Ledger(CFG,"R",now_fn=lambda: at(2027,1,4,20,0))
        self.assertEqual(led2.cost(1000000,0), 1.0)      # auto offpeak
class F52Reserve(unittest.TestCase):
    def test_over_reservation_freezes(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="022459:x")
            rid=led.reserve("bull",1000,1000,peak=False)
            e=led.settle(rid,"bull",model="m",input_tokens=50000,output_tokens=10000,
                         finish_reason="stop",peak=False)
            self.assertGreater(e["over_reservation_cny"],0)
            self.assertTrue(led.summary()["budget_frozen"])
            with self.assertRaises(BudgetExceeded): led.reserve("bear",100,100,peak=False)
            # freeze persists across restart / new run_id
            led2=Ledger(CFG,"R2",store_path=d+"/l.json",research_key="022459:x")
            with self.assertRaises(BudgetExceeded): led2.reserve("bear",100,100,peak=False)
    def test_within_reservation_not_frozen(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="022459:x")
            rid=led.reserve("bull",10000,10000,peak=False)
            led.settle(rid,"bull",model="m",input_tokens=1000,output_tokens=1000,
                       finish_reason="stop",peak=False)
            self.assertIsNone(led.summary()["budget_frozen"])
            self.assertTrue(led.reserve("bear",100,100,peak=False))
    def test_over_global_freezes(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="022459:x")
            with self.assertRaises(BudgetExceeded):
                led.charge("bull",model="m",input_tokens=10_000_000,output_tokens=0,
                           finish_reason="stop",peak=False)
            with self.assertRaises(BudgetExceeded): led.reserve("bear",100,100,peak=False)
class F53Dates(unittest.TestCase):
    def test_strict_date(self):
        self.assertEqual(str(parse_date_strict("2026-12-31")),"2026-12-31")
        for bad in ["2026-13-01","2026-02-30","2026-9-1","2026/12/31","",None,20261231]:
            with self.assertRaises(ValueError): parse_date_strict(bad)
    def test_ts_requires_tz(self):
        self.assertIsNotNone(parse_ts_strict("2027-01-01T00:00:00+08:00"))
        self.assertIsNotNone(parse_ts_strict("2027-01-01T00:00:00Z"))
        for bad in ["2027-01-01T00:00:00","2027-13-01T00:00:00+00:00","garbage"]:
            with self.assertRaises(ValueError): parse_ts_strict(bad)
    def test_schema_and_pricing_reject(self):
        ev={"id":"B1","claim":"x","source_original":"s","stat_period":"2026",
            "disclosure_date":"2026-13-45","available_date":"2026-99-99","caliber":"c",
            "grade":"已核实事实","revision_status":"原始值","missing_estimate_mark":"无"}
        self.assertTrue(validate_schema(ev,"evidence.schema.json"))
        cfg=copy.deepcopy(CFG); cfg["pricing_cny_per_million_tokens"]["verified_at"]="2027-02-30"
        with self.assertRaises(PricingError): Ledger(cfg,"R")
    def test_naive_expires_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            p=d+"/v.json"
            with self.assertRaises(veto_state.VetoStateError):
                veto_state.register_authorization(p,{
                    "authorization_id":"A1","authorizer_id":"a","reviewer_id":"b",
                    "scope":"veto_release","fund_code":"022459","target_veto_id":"V1",
                    "issued_at":"2027-01-01T00:00:00","expires_at":"2099-01-01T00:00:00"})
class F54RawAudit(unittest.TestCase):
    def test_evidence_hashes_no_raw(self):
        claims=[{"claim_id":"C1","text":"passed claim alpha","evidence_ids":["B1"],"core":True},
                {"claim_id":"C2","text":"quarantined secret beta","evidence_ids":["B9"],"core":True}]
        ev=[{"id":"B1"}]
        res=audit_claims(claims,ev)
        raw={"bull":"passed claim alpha full","bear":"quarantined secret beta full","rebuttal":"r"}
        out=raw_text_audit_evidence(res,claims,raw)
        self.assertEqual(set(out["reports"]),{"bull","bear","rebuttal"})
        self.assertTrue(all(len(v["sha256"])==64 for v in out["reports"].values()))
        self.assertNotIn("quarantined secret beta", json.dumps(out))
        m={x["claim_id"]:x for x in out["claim_mapping"]}
        self.assertEqual(m["C2"]["audit_status"],"quarantined")
        self.assertIn("bear",m["C2"]["source_reports"])
class F55Identity(unittest.TestCase):
    def test_normalize_variants(self):
        k=normalize_research_key("022459:目标")
        for v in [" 022459 : 目标 ","22459:目标","022459/目标","022459|目标","０２２４５９：目标".replace("：",":")]:
            self.assertEqual(normalize_research_key(v),k,v)
        self.assertEqual(normalize_fund_code("22459"),"022459")
    def test_variant_shares_budget(self):
        with tempfile.TemporaryDirectory() as d:
            a=Ledger(CFG,"R1",store_path=d+"/l.json",research_key="022459:目标")
            a.charge("bull",model="m",input_tokens=100000,output_tokens=0,finish_reason="stop",peak=False)
            b=Ledger(CFG,"R2",store_path=d+"/l.json",research_key=" 22459 / 目标 ")
            self.assertAlmostEqual(b.total_spent,0.1)
    def test_alias(self):
        self.assertEqual(normalize_research_key("a500联接",aliases={"a500联接":"022459:目标"}),
                         "022459:目标")
class F56Docs(unittest.TestCase):
    def test_no_stale_stage1(self):
        base=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..")
        for f in ["README.md","SKILL.md","tests/README.md"]:
            t=open(os.path.join(base,f),encoding="utf-8").read()
            self.assertNotIn("编排逻辑未实现",t,f)
            self.assertNotIn("本阶段占位",t,f)
        self.assertIn("fix5",open(os.path.join(base,"README.md"),encoding="utf-8").read())
class CrossImpact(unittest.TestCase):
    def test_peak_plus_freeze_plus_identity(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="22459:目标",
                       now_fn=lambda: at(2027,1,4,10,0))
            rid=led.reserve("bull",1000,1000)  # auto peak
            led.settle(rid,"bull",model="m",input_tokens=50000,output_tokens=0,
                       finish_reason="stop")  # auto peak, over reservation
            b=Ledger(CFG,"R2",store_path=d+"/l.json",research_key="022459:目标",
                     now_fn=lambda: at(2027,1,4,20,0))
            with self.assertRaises(BudgetExceeded): b.reserve("bear",100,100)
if __name__=="__main__":
    unittest.main(verbosity=2)
