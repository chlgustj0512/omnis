"""Same goals and grader for four policies. No diagnostic case enters the scored suite."""
import intent_lab as prev
import trial_intent as earlier
from intent_lab import (ROOT,TOOLS,PRIOR,go,read,digest,call,flags,pin,signature,driver,wire,
    MODELS,patch,Counter,sys,Path,deepcopy,sha256,shutil,subprocess,tempfile,json,re,lab,ui,INPUTS,
    summary,Decimal,random)
from regress_equivalence import OUT,EXE
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_alternatives as policy
IMAGE=OUT/"근거확장.obc"
BASE=OUT/"trial"
LOG=BASE/"trials.jsonl";STAGES=BASE/"stages.jsonl";LOCK=BASE/"protocol.json"
PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
PREVIOUS=prev.OUT/"verification.json"
MODES=("baseline","proof","clauses","model")
GROUPS=dict(open=16,located=3,ask=4)
DEVQ=prev.DEVQ
MULTI="출근 요금은 한 번만 내는 27원을 31원으로 올려 줘."
PHRASE="퇴근 때 인원이 한 명 늘어날 때마다 받는 27원을 34원으로 올려 주세요."
def save(name,r):
    driver.sealed(OUT/(name+".json"),r)
def previous():
    assert digest(PREVIOUS)=="669a7ddcbd449529bddf40f35f0b2a3f6bdfb81168346548e482c2a3c82311f5"
    manifest=read(PREVIOUS)
    for base,k in ((ROOT,"sourceSha256"),(prev.OUT,"outputSha256")):
        assert all(digest(base/f)==h for f,h in manifest[k].items())
    assert digest(EXE)==digest(OUT/"omnis.exe")
    return manifest

def invoke(*args,fail=None):
    out=call(*map(str,args),exe=EXE,fail=fail)
    return out if fail else json.loads(out)

def policy_for(p,c):
    listing=invoke("literals",*flags(p),"--context",1,128)
    packages={e["alias"]:e["packageId"]for e in read(p/"omnis.lock")["imports"]}
    groups=[]
    # All equally-spelled pairs in both libraries are declared before tasks.
    # These projects put their interchangeable constants in (a + b - n).
    if c["allow"] and c["equal"]is not None:
        for r in listing["rows"]:
            if r["function"]!=c["func"]:continue
            j=c["order"].index(c["equal"])
            paths=r["paths"][j:j+2]
            assert paths[0].endswith(".L.L")and paths[1]==paths[0][:-1]+"R"
            groups.append(dict(packageId=packages[r["alias"]],statementId=r["statement"]["id"],
                functionId=r["functionId"],order=paths[::-1]if c["preferRight"]else paths))
        assert len(groups)==2
    return dict(format="omnis-interchangeable/1",session=listing["session"],groups=groups)
def build(p,c):
    prev.build(p,c)
    driver.sealed(p/"alternatives.json",policy_for(p,c))
    return signature(p)
def dev():
    return dict(prev.development(),allow=True,preferRight=True)

def episode(p,home,c,arm,model,respond):
    info={}
    def work(folder,request,mode,reply,run,actions,turns,record):
        def model_call(messages,schema):
            answer=reply(messages,schema,0)
            turns.append(dict(prompt=driver.key(wire(messages)),reply=answer,schema=schema))
            record("reply",usage=[answer["input"],answer["output"]],replyHash=answer["requestHash"])
            return answer["answer"]
        decision=policy.inspect(folder,request,IMAGE,run,actions,mode,model_call)
        if decision["status"]=="review":
            info.update(intent=decision["intent"],proof=decision["proof"])
        return decision
    def oracle(case,home,receipt,execute):
        r=prev.oracle(case,home,receipt,execute)
        if receipt:
            proof=info["proof"];change,=receipt["plan"]["changes"]
            if proof:
                assert case["allow"]and proof["status"]=="same-value"
                role=change["alias"]
                index=case["order"].index(case["equal"])
                assert change["position"]==index+1+int(case["preferRight"])
                assert change["function"]==case["func"] and role in case["names"]
            assert receipt["checksPassed"]
            assert receipt["contract"]["session"]==read(p/"alternatives.json")["session"]
        return r
    with patch.multiple(lab,EXE=EXE,work=work,oracle=oracle):
        row=lab.episode(p,home,c,arm,model,respond)
    return dict(row,analysis=info)
