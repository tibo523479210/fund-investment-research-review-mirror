#!/usr/bin/env python3
"""A1 max_tokens verification (<=CNY0.01) then A2 real 4D (independent ledger <=CNY1).
Authorized 2027-01-02. Synthetic SYN-FUND-001 only. No 022459, no deployment."""
import datetime, hashlib, json, os, sys, time
HERE=os.path.dirname(os.path.abspath(__file__))
SKILL=os.path.expanduser("~/workspace/custom-skills/fund-investment-research")
sys.path.insert(0, os.path.join(SKILL,"scripts"))
sys.path.insert(0, os.path.expanduser("~/workspace/custom-connectors/custom.deepseek/bin"))
from chat import call as ds_call
from common import load_config
import veto_state
from ledger import Ledger
from run_research import run_research

MODEL="deepseek-flash"
# conservative peak pricing CNY/M: input miss 2, output 8 (offpeak 1/4 x2)
def cost_peak(inp,out): return (inp*2+out*8)/1e6
def cost_off(inp,out): return (inp*1+out*4)/1e6

def balance():
    return ds_call("/user/balance")

def one_call(prompt,max_tokens):
    payload={"model":MODEL,"messages":[{"role":"user","content":prompt}],
             "max_tokens":max_tokens,"stream":False}
    body=json.dumps(payload,ensure_ascii=False)
    t0=time.time()
    out=ds_call("/chat/completions",payload)
    dur=round(time.time()-t0,3)
    ch=out["choices"][0]; usage=out.get("usage",{})
    return {"request_body_sha256":hashlib.sha256(body.encode()).hexdigest(),
      "max_tokens":max_tokens,"prompt":prompt,"model":out.get("model"),
      "finish_reason":ch.get("finish_reason"),
      "content":ch["message"].get("content",""),
      "usage":usage,"duration_s":dur,
      "cost_cny_offpeak":round(cost_off(usage.get("prompt_tokens",0),usage.get("completion_tokens",0)),6),
      "cost_cny_peak_conservative":round(cost_peak(usage.get("prompt_tokens",0),usage.get("completion_tokens",0)),6)}

import sys as _s
A2_ONLY="--a2-only" in _s.argv
result={"authorization":"A1<=0.01 then A2<=1.00 independent ledger; B5 ruling archive",
        "started_at":datetime.datetime.now(datetime.timezone.utc).isoformat()}
bal0=balance(); result["balance_before"]=bal0
print("balance_before",bal0,flush=True)
if A2_ONLY:
    prev=json.load(open(os.path.join(HERE,"a1-result.json"),encoding="utf-8"))
    assert prev["A1"]["passed"]
    result["A1"]=prev["A1"]; result["balance_before_first_run"]=prev["balance_before"]
    a1_pass=True
else:

    # ---- A1 ----
    # pre-estimate: prompts <100 tok each; peak worst (200*2+(32+256)*8)/1e6=0.002704 <0.01
    assert (200*2+288*8)/1e6 < 0.01
    a1=[]
    a1.append(one_call("请写一篇至少2000字的长文，详细论述海洋生态系统的复杂性，不要提前结束。",32))
    print("A1-1",a1[0]["finish_reason"],a1[0]["usage"],flush=True)
    a1.append(one_call("只回复：OK",256))
    print("A1-2",a1[1]["finish_reason"],a1[1]["usage"],flush=True)
    a1_cost=sum(r["cost_cny_peak_conservative"] for r in a1)
    a1_pass=(a1[0]["usage"].get("completion_tokens",999)<=32 and a1[0]["finish_reason"]=="length"
             and a1[1]["usage"].get("completion_tokens",999)<=256 and a1_cost<=0.01)
    result["A1"]={"calls":a1,"total_cost_peak_conservative_cny":round(a1_cost,6),
      "total_cost_offpeak_cny":round(sum(r["cost_cny_offpeak"] for r in a1),6),
      "cap_cny":0.01,"passed":a1_pass}
    with open(os.path.join(HERE,"a1-result.json"),"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    if not a1_pass:
        result["A2"]={"executed":False,"reason":"A1 failed; A2 stopped per authorization"}
        result["balance_after"]=balance()
        with open(os.path.join(HERE,"a1-a2-result.json"),"w",encoding="utf-8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
        print("A1 FAILED, A2 stopped"); sys.exit(2)
    print("A1 PASSED cost_peak",a1_cost,flush=True)

# ---- A2 ----
ev=json.load(open(os.path.expanduser(
 "~/workspace/collab/fund-investment-research-collab/collaboration/evidence/STAGE4-4C-EXECUTION-REPORT/evidence.json"),encoding="utf-8"))
pack=ev["pack"]
pack_hash=hashlib.sha256(json.dumps(pack,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
assert pack_hash==ev["pack_sha256"]=="4607bad3c5ed59b11d46fb2760800080ad85f0c1cf0d0d71cf07b60013112d55",pack_hash
print("pack hash verified",pack_hash,flush=True)
groups={"common":[e for e in pack["evidence"] if e["id"].startswith("C")],
        "bull":[e for e in pack["evidence"] if e["id"].startswith("B")],
        "bear":[e for e in pack["evidence"] if e["id"].startswith("S")]}
def render(items):
    return "\n".join(f"{e['id']} {e['claim']} 来源:{e['source_original']} 统计:{e['stat_period']} "
      f"披露:{e['disclosure_date']} 获取:{e['available_date']} 口径:{e['caliber']} "
      f"评级:{e['grade']} 修订:{e['revision_status']} 标记:{e['missing_estimate_mark']}" for e in items)
materials=[{"name":"common-evidence","owner":"common","content":render(groups["common"])},
           {"name":"bull-evidence","owner":"bull","content":render(groups["bull"])},
           {"name":"bear-evidence","owner":"bear","content":render(groups["bear"])}]
mat_hashes={m["owner"]:hashlib.sha256(m["content"].encode()).hexdigest() for m in materials}
mat_4c={m["owner"]:m["sha256"] for m in pack["materials"]}

run_dir=os.path.join(HERE,"a2-run"); os.makedirs(run_dir,exist_ok=True)
veto_path=os.path.join(run_dir,"veto-state.json")
if not os.path.exists(veto_path):
    auth=veto_state.register_authorization(veto_path,{
      "authorization_id":"AUTH-4D-INIT-20270102","authorizer_id":"human-authorizer",
      "reviewer_id":"human-reviewer","scope":"veto_state_init","fund_code":"SYNFUND001",
      "issued_at":"2027-01-02T00:00:00+00:00"})
    veto_state.initialize_state(veto_path,fund_code="SYNFUND001",authorization=auth,
      signed_by="risk-officer-4d",veto_active=False,veto_reasons=[])

cfg=load_config(); cfg["model"]["max_output_tokens"]=2500
ledger=Ledger(cfg,"4d-independent",store_path=os.path.join(run_dir,"budget-ledger-4d.json"),
              research_key="SYNFUND001:2027-01-01")
SUFFIX={r:"\n\n【硬性要求】总输出严格控制在250字以内，每条论点一行，不要展开分析过程，不要复述材料原文，立即给出结论。合成数据验证，不构成真实投资结论。"
        for r in ("bull","bear","rebuttal")}
_j="\n\n【硬性要求】只输出一个JSON对象，不要解释或围栏；不要展开思考，直接判定。合成数据验证。"
SUFFIX.update({
 "audit":_j+' 格式严格为 {"claim_verdicts":[{"claim_id":"CL01","verdict":"pass","reason":"15字内"},...共10条]}，verdict只能pass或quarantine。',
 "risk":_j+' 格式严格为 {"veto_active":false,"veto_reasons":[],"evidence_ids":[],"signed":true,"signed_by":"risk-officer-4d"}。',
 "chair":_j+' 格式严格为 {"decision_state":"HOLD_OBSERVE","confidence":0.5,"change_conditions":[{"indicator":"x","source":"y","horizon":"z"}],"summary":"100字内","bull_summary":"50字内","bear_summary":"50字内","unresolved":[]}，decision_state只能四枚举之一。'})
records=[]
class RealCaller:
    """Single actual request per logical call; orchestrator reserves/settles.
    No internal schema rerun (that aggregation caused 4C freeze)."""
    def __call__(self,role,prompt,package_text,max_output_tokens=None):
        assert max_output_tokens==2500
        full=("【先读硬性要求】不要展开思考，直接输出结论，总输出≤250字，每条一行。\n\n" if role in ("bull","bear","rebuttal","audit","risk","chair") else "")+prompt+"\n\n【随附材料】\n"+package_text+SUFFIX[role]
        payload={"model":MODEL,"messages":[{"role":"user","content":full}],
                 "max_tokens":max_output_tokens,"stream":False}
        t0=time.time(); out=ds_call("/chat/completions",payload); dur=round(time.time()-t0,3)
        ch=out["choices"][0]; text=ch["message"].get("content","") or ""
        structured=None
        if role in ("audit","risk","chair"):
            s,e=text.find("{"),text.rfind("}")
            if s>=0 and e>s:
                try: structured=json.loads(text[s:e+1])
                except Exception: structured=None
        usage=out.get("usage",{})
        rec={"role":role,"model":out.get("model"),"finish_reason":ch.get("finish_reason"),
             "usage":usage,"duration_s":dur,
             "prompt_sha256":hashlib.sha256(full.encode()).hexdigest(),
             "prompt_chars":len(full),"response_text":text,
             "cost_cny_offpeak":round(cost_off(usage.get("prompt_tokens",0),usage.get("completion_tokens",0)),6)}
        records.append(rec)
        print("A2",role,rec["finish_reason"],usage,flush=True)
        with open(os.path.join(HERE,"a2-call-records.json"),"w",encoding="utf-8") as f:
            json.dump(records,f,ensure_ascii=False,indent=2)
        return {"text":text,"structured":structured,
                "input_tokens":usage.get("prompt_tokens",0),
                "output_tokens":usage.get("completion_tokens",0),
                "finish_reason":ch.get("finish_reason") or "stop","model":MODEL}

try:
    out=run_research(fund_code="SYN-FUND-001",fund_name="合成基金SYN-FUND-001",
      cutoff_date="2027-01-01",materials=materials,evidence_index=pack["evidence"],
      claims=pack["claims"],veto_state_path=veto_path,caller=RealCaller(),
      config=cfg,run_dir=run_dir,ledger=ledger)
    a2_error=None
except Exception as e:
    out=None; a2_error=f"{type(e).__name__}: {e}"
    print("A2 ERROR",a2_error,flush=True)

summ=ledger.summary()
result["A2"]={"executed":True,"pack_sha256":pack_hash,
  "material_hashes_this_run":mat_hashes,"material_hashes_4c":mat_4c,
  "material_rendering_note":"evidence pack identical (hash verified); material text rendering reconstructed deterministically, hashes differ from 4C originals (original rendering format not archived)",
  "actual_requests":len(records),"call_records":records,
  "ledger":summ,"result":out,"error":a2_error,
  "cap_cny":1.0,"within_cap":summ["total_spent_cny"]<=1.0}
result["balance_after"]=balance()
result["finished_at"]=datetime.datetime.now(datetime.timezone.utc).isoformat()
with open(os.path.join(HERE,"a1-a2-result.json"),"w",encoding="utf-8") as f:
    json.dump(result,f,ensure_ascii=False,indent=2)
print("A2 done requests",len(records),"spent",summ["total_spent_cny"],
      "status",(out or {}).get("status"),"decision",((out or {}).get("decision") or {}).get("decision_state"))
print("balance_after",result["balance_after"])
