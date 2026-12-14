"""Project examples for a reader. No user-supplied code, locations or publication.
Report examples only after binding the compiled artifact to an unchanged project."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
if __name__=="__main__":sys.dont_write_bytecode=True
from omnis_anchors import core,editor,need,HERE

PROMPT="""사용자가 원하는 수정에 해당하는 사용처와 계산 기준을 프로젝트에서 찾으세요.
먼저 도구로 전체 프로젝트의 사용처 또는 호출 관계를 조회하세요. 둘 다 같은 연결과 수량 두 가지를 보여 줍니다.
조회 후에는 알맞은 사용처 이름 하나와 기준 하나를 답하세요. 요청에서 단가가 붙는 이름을 기준으로 고르세요. 두 수량 모두에 비례하면 곱을 고르세요. 사용처 또는 기준이 불분명하면 해당 항목에 모름을 답하세요."""
SAMPLES=((1,1),(2,1),(1,3),(3,1),(1,2))
def schema(**fields):
    return dict(type="object",properties={k:dict(type="string",enum=v)for k,v in fields.items()},
                required=list(fields),additionalProperties=False)
FIRST=schema(조회=["사용처","호출관계"])

def describe(p,invoke,meta,rules):
    functions=[f for f,label in meta["rules"]]
    need(len(set(functions))==4,"E_RULES")
    source,*flags=core.flags(p)
    cases=[tuple(map(str,(*pair,0,1))) for pair in SAMPLES]
    with tempfile.TemporaryDirectory() as d:
        image=Path(d)/"example.obc"
        invoke("build",source,image,*flags)
        sha=hashlib.sha256(image.read_bytes()).hexdigest()
        report=invoke("contrast",image,"--expect",sha,*[v for f in functions for v in ("--fn",f)],
                      *[v for row in cases for v in ("--case",*[a for x in row for a in ("--arg",x)])])
    need(report["format"]=="omnis-contrast/1" and report["imageSha256"]==sha and report["type"] in ("integer","정수")
         and report["entries"]==functions and [tuple(r["args"]) for r in report["rows"]]==cases,"E_COMPARISON")
    if report["unresolved"]:
        return None,report
    # The editor supports exactly these four signed integer deltas. A project
    # with mismatched goal functions must not be described using these labels.
    for (x,y),row in zip(SAMPLES,report["rows"],strict=True):
        need([v["value"] for v in row["results"]]==[str(n) for n in (1,x,y,x*y)],"E_RULES")
    selected=report["selected"]
    need(selected==sorted(set(selected)) and all(1<=k<=len(cases) for k in selected),"E_SELECTION")
    def observation(k):
        row=report["rows"][k-1]
        return dict(수량=dict(zip(meta["axes"],SAMPLES[k-1],strict=True)),
                    증가량=dict(zip(rules,[int(v["value"])for v in row["results"]],strict=True)))
    return {"단가를 1 올릴 때 기준별 증가량":[observation(i) for i in dict.fromkeys([1,*selected])]},report

def project(p,invoke,action,examples):
    need(action in FIRST["properties"]["조회"]["enum"],"E_ACTION")
    files=editor.snapshot(p)
    listing=invoke("literals",*core.flags(p),"--context",1,128)
    editor.check_registration(p,listing,editor.bindings(p))
    meta=core.read(p/"goals.json")
    index=core.discover(meta,listing)
    x,y=meta["axes"]
    particle="와" if "가"<=x[-1]<="힣" and (ord(x[-1])-ord("가"))%28==0 else "과"
    rules=["한 번만",x+"에 비례",y+"에 비례",x+particle+" "+y+"의 곱에 비례"]
    if action=="사용처":
        pairs={"사용처별 함수":index}
    else:
        pairs={"호출관계":[dict(함수=f,사용처=k)for k,v in index.items()for f in v]}
    catalog=dict(**pairs,기준=rules)
    report=None
    if examples:
        observations,report=describe(p,invoke,meta,rules)
        if observations:catalog.update(observations)
    need(files==editor.snapshot(p),"E_STALE")
    return dict(catalog=catalog,roles=list(index),evidence=report,session=listing["session"])

def choose(q,p,invoke,turn,examples,trace):
    messages=[dict(role="system",content=PROMPT),dict(role="user",content=q)]
    def ask(s):
        answer=turn(messages,s)
        messages.append(dict(role="assistant",content=answer))
        try:r=json.loads(answer,object_pairs_hook=core.unique)
        except (ValueError,TypeError):return {}
        if type(r)!=dict or set(r)!=set(s["properties"]) or any(v not in s["properties"][k]["enum"] for k,v in r.items()):
            return {}
        return r
    action=ask(FIRST)
    if not action:return core.hold("shape")
    data=project(p,invoke,action["조회"],examples)
    trace.update(data)
    catalog=data["catalog"];rules=catalog["기준"]
    messages.append(dict(role="user",content="도구 결과\n"+core.wire(catalog)+"\n원래 요청에 맞는 사용처와 기준을 선택하세요."))
    r=ask(schema(사용처=data["roles"]+["모름"],기준=rules+["모름"]))
    if not r:return core.hold("shape")
    if r["사용처"]=="모름":return core.ask("ask-target")
    if r["기준"]=="모름":return core.ask("ask-basis")
    return dict(status="chosen",role=r["사용처"],rule=rules.index(r["기준"])+1)

def main():
    parser=argparse.ArgumentParser(description="실제 프로젝트의 목표 함수를 비교합니다.")
    parser.add_argument("folder",type=Path)
    parser.add_argument("--json",action="store_true")
    opt=parser.parse_args()
    def invoke(*items):
        p=subprocess.run([HERE/"omnis.exe",*map(str,items)],capture_output=True,timeout=45)
        need(p.returncode==0,p.stderr.decode())
        return json.loads(p.stdout)
    try:
        answer=project(opt.folder,invoke,"사용처",True)
        if opt.json:
            print(core.wire(answer))
            return 0
        print("프로젝트 사용처",*answer["roles"])
        details=answer["catalog"].get("단가를 1 올릴 때 기준별 증가량")
        if not details:
            print("주어진 예시로 모든 기준을 구별할 수 없습니다.")
            return 1
        print("단가를 1 올릴 때의 증가량")
        for example in details:
            print(" · ".join(k+" "+str(v) for k,v in example["수량"].items()))
            for k,v in example["증가량"].items():print("   ",k,"→",v)
        return 0
    except (ValueError,KeyError,IndexError,TypeError,RuntimeError,OSError,subprocess.SubprocessError) as e:
        print("비교 중단",e,file=sys.stderr)
        return 2
if __name__=="__main__":sys.exit(main())
