"""Reconcile shared result tables on a fresh checkout. No access to private model logs.

This checks the aggregation, not whether the recorded judgments were correct.
Use the original local trial for a full replay. Requires only Python's standard library.
"""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import csv
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
NAMES={"open":"미지정","located":"지정","ask":"질문"}
ARMS={"focus":"기존","split":"후보"}
HEADERS="집단 방식 시도 판정 입력토큰 출력토큰 도구호출 마이크로초 조회수 거절수 재시도 빌드수".split()
FIELDS="input output tools ms lookups denied retries builds".split()
KINDS=("open",)*8+("located",)*2+("ask",)*2
SEEDS=(17,91)

def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def unique(pairs):
    obj=dict(pairs)
    if len(pairs)!=len(obj):raise ValueError("duplicate key")
    return obj

def read(p):
    return json.loads(p.read_bytes(),object_pairs_hook=unique)

def amount(value):
    return Fraction(str(value))

def reconcile(doc,rows):
    sessions=doc["sessions"]
    assert doc["currency"] is None
    by_id={(x["case"],x["seed"],x["arm"]):x for x in sessions}
    keys=[(i,seed,a)for i in range(1,len(KINDS)+1) for seed in SEEDS for a in ARMS]
    assert len(keys)==len(by_id)==len(sessions) and set(by_id)==set(keys)
    assert rows[0]==HEADERS
    prompts={}
    for (i,seed,arm),row in zip(keys,rows[1:],strict=True):
        s=by_id[i,seed,arm]
        g=KINDS[i-1]
        assert s["group"]==g and s["request"].strip()
        assert prompts.setdefault(i,s["request"])==s["request"]
        assert type(s["ok"]) is bool and type(s["wrong"]) is bool and type(s["asked"]) is bool
        assert s["status"] in ("saved","limit","ask")
        saved=s["status"]=="saved"
        assert s["asked"]==(s["status"]=="ask")
        assert s["wrong"]==(saved and not s["ok"])
        if g=="ask":
            assert not s["ok"] or (s["asked"] and s["reason"])
        else:
            assert s["ok"]==(saved and s["behavior"] and s["scope"])
        status=("보류정답" if g=="ask" else "수정성공") if s["ok"] else "오저장" if s["wrong"] else "실패"
        assert row[:4]==[NAMES[g],ARMS[arm],f"{i}-{seed}",status]
        stats=s["stats"]
        assert 1<=stats["modelCalls"]==stats["tools"]==len(s["actions"])<=5
        assert 0<=stats["edits"]<=2 and stats["retries"]==max(stats["edits"]-1,0)
        assert s["attempts"]<=15*stats["edits"]
        for k,val in zip(FIELDS,row[4:],strict=True):
            number=amount(stats[k])*(1000 if k=="ms" else 1)
            assert number>=0 and number.denominator==1 and str(number)==val,(i,seed,arm,k)
    assert len(set(prompts.values()))==len(KINDS)
    assert sum(s["stats"]["modelCalls"] for s in sessions)==doc["receipts"]
    groups={}
    for g,label in NAMES.items():
        target=groups[g]={}
        for arm,title in ARMS.items():
            r=[s for s in sessions if s["group"]==g and s["arm"]==arm]
            count=len(r);done=sum(s["ok"] for s in r)
            a=doc["groups"][g]["arms"][arm];b=doc["native"][g][arm]
            assert (a["count"],a["done"],a["wrong"],a["questions"])==(
                count,done,sum(s["wrong"]for s in r),sum(s["asked"]for s in r))
            assert a["rate"]==done/count and b["통과율"]==str(Fraction(done,count))
            assert (b["집단명"],b["방식명"],b["시도수"],b["통과수"],b["오저장"])==(
                label,title,str(count),str(done),str(a["wrong"]))
            assert a["allRepeatsCorrect"]==sum(all(by_id[i,seed,arm]["ok"]for seed in SEEDS)
                                             for i,k in enumerate(KINDS,1) if g==k)
            assert (a["perSuccess"] is None)==(done==0)
            for k in (*FIELDS,"native","modelCalls"):
                total=sum(amount(s["stats"][k]) for s in r)
                failed=sum(amount(s["stats"][k]) for s in r if not s["ok"])
                assert total==amount(a["totals"][k]) and failed==amount(a["failed"][k])
                if done:
                    assert abs(amount(a["perSuccess"][k])-total/done)<=Fraction(1,20000)
                if k in FIELDS:
                    field=HEADERS[4+FIELDS.index(k)]
                    unit=1000 if k=="ms" else 1
                    assert str(total*unit)==b["전체비용"][field] and str(failed*unit)==b["실패비용"][field]
                if k in FIELDS[:4]:
                    col=("건당입력","건당출력","건당도구","건당초")[FIELDS.index(k)]
                    assert b[col]==(str(total/done/(1000 if k=="ms" else 1)) if done else None)
            target[arm]=[done,count]
    return groups

def audit(folder):
    scores=read(folder/"scores.json")
    data=folder/"시도기록.csv"
    assert digest(data)==scores["csv"]
    with data.open("r",encoding="utf-8-sig",newline="") as f:table=list(csv.reader(f,strict=True))
    groups=reconcile(scores,table)
    replay=read(folder/"replay.json")
    assert replay["sessions"]==len(scores["sessions"]) and replay["modelCalls"]==0 and replay["originalTime"]
    assert (replay["suite"],replay["log"],replay["responses"])==(scores["suite"],scores["log"],scores["responses"])
    if folder.name=="where-0.23":
        cases=folder/"trial/cases.json";protocol=folder/"trial/protocol.json"
        assert (scores["protocol"],scores["suite"])==(digest(protocol),digest(cases))
        assert read(cases)["projects"]==digest(folder/"trial/projects.json")
        assert read(folder/"trial/projects.json")["protocol"]==digest(protocol)
        cfg=read(protocol)
        assert cfg["trials"]==len(scores["sessions"]) and cfg["seeds"]==list(SEEDS)
        assert cfg["groups"]==Counter(KINDS)
        cases=read(cases)["cases"]
        assert all(cases[s["case"]-1]["steps"]==[dict(request=s["request"])]for s in scores["sessions"])
        assert read(folder/"scope-protocol.json")["supplement"]==digest(ROOT/"tests/checked_where.py")
    return dict(groups=groups,modelCalls=scores["receipts"],sessions=len(scores["sessions"]))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    for name in ("aim-0.23","where-0.23"):
        print(name,audit(ROOT/"output"/name))
