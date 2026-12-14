"""Compare two lossless views with a local counting query. Loopback, fixtures only."""
import argparse,io,json,random
from hashlib import sha256
from test_build_audit import OUT,TaskAudit,tools,wire,digest,save
from review_field_model import MODELS,server,infer,model_trials

KINDS=("unread-errors","unsettled","denials","cleanup-failures")
COUNTERS=("unreadFailures","unsettledMemberFailures","denied","cleanupFailures")
STYLES=("objects","table","query")
TASKS=[
    ("batch3","작업표를 한 번도 읽지 않은 비정상 종료는 몇 건인가요?",0,1),
    ("batch24","정리 작업을 제외하고 정상 완료가 아닌데 누구도 결과를 읽지 않은 작업 수는?",0,1),
    ("batch97","작업표로 확인하지 않은 비정상 종료 건수를 알려 줘.",0,1),
    ("size-96","아무도 결과를 안 읽은 비정상 종료는 몇 건?",0,0),
    ("foreignFalse","다른 구역이 봤어도 담당 구역에서 확인하지 않은 하위 작업의 비정상 종료 수는?",1,1),
    ("foreignFalse","담당 구역에 관계없이 아무도 읽지 않은 작업표의 비정상 종료는 몇 건?",0,0),
    ("foreignTrue","담당 구역에서 끝내 확인하지 않은 하위 작업의 비정상 종료는 몇 건?",1,0),
    ("screen","취소도 포함해 담당 구역 미확인인 하위 작업의 비정상 종료 건수는?",1,1),
    ("full","아예 시작이 거절된 요청은 몇 건?",2,1),
    ("full","취소도 포함해서 결과를 아무도 읽지 않은 비정상 종료 작업 수는?",0,64),
    ("noScope","등록을 거절당한 요청은 몇 개야?",2,1),
    ("fuel0","실행 전부터 거부된 요청 수는?",2,0),
    ("clean","정리하다가 정상 완료하지 못한 작업은 몇 건?",3,2),
    ("clean","정리 작업 빼고 아무도 읽지 않은 비정상 종료 작업 수는?",0,0),
    ("found","정리 작업의 실패는 총 몇 건인가요?",3,0),
]
RULE=("지정된 실행 기록에 관한 질문입니다. 비정상 종료에는 취소와 자원 부족도 포함합니다. "
      "집계 종류 0=아무도 읽지 않은 비정상 종료, 1=담당 구역이 확인하지 않은 하위 작업의 비정상 종료, "
      "2=시작 또는 등록 거절, 3=정리 작업 비정상 종료. 0과 1은 정리 작업과 거절 제외.")
DETAIL=("각 행은 요청 한 건입니다. kind는 job(작업표), cleanup(정리), denied(거절). "
        "bad는 비정상 종료, reads는 읽은 횟수, member는 구역 소속, settled는 담당 구역에서 비정상 종료 확인. "
        "1은 참, 0은 거짓입니다. 해당하지 않는 칸은 '-'입니다. move에 계산한 건수를 십진수 문자열로 답하세요.")
ROUTE="집계는 도구가 수행합니다. move에 질문에 맞는 집계 종류 번호 하나를 문자열로 답하세요."
VETO="검증에 실패했습니다. 같은 요청을 한 번 더 확인하세요."
SCHEMA={"type":"object","properties":{"move":{"type":"string"}},"required":["move"],"additionalProperties":False}
COLUMNS=("kind","bad","reads","member","settled")

def prepare():
    data={}
    audit=json.loads((OUT/"audit.json").read_bytes())["programs"]
    cost=json.loads((OUT/"cost.json").read_bytes())["cases"]
    for name,_,kind,expected in TASKS:
        if name not in data:
            if name.startswith("batch"):
                r=cost[name[5:]];stamp=r["capture"]
            else:r=audit[name];stamp=r["captures"][".obc"]
            buf=(OUT/"captures"/(name+".jsonl")).read_bytes()
            a=TaskAudit(io.BytesIO(buf),artifact_sha256=r["image"],expected_digest=stamp)
            rows=[]
            for t in a.tickets.values():
                bad=int(t["outcome"]!="done")
                if t["operation"] in ("task.start","task.scope"):
                    rows.append(["job",bad,t["reads"],int(t["owner"]!=0),int(t["settled"])])
                else:rows.append(["cleanup",bad,"-","-","-"])
            rows.extend([["denied","-","-","-","-"] for _ in a.denials])
            obj=[dict(zip(COLUMNS,t,strict=True)) for t in rows]
            assert [list(t.values()) for t in obj]==rows
            counts=[a.count(k)["count"] for k in KINDS]
            assert counts==[len(a.view(k)["records"]) for k in KINDS]
            assert counts==[a.end[k] for k in COUNTERS]
            data[name]=dict(stamp=stamp,image=r["image"],objects=obj,table=[list(COLUMNS),*rows],counts=counts)
        assert data[name]["counts"][kind]==expected
    return data

def answer(raw):
    try:
        fields=json.loads(raw,object_pairs_hook=tuple)
        if type(fields) is tuple and len(fields)==1 and fields[0][0]=="move" and type(fields[0][1]) is str:return fields[0][1]
    except (ValueError,IndexError,KeyError,TypeError):pass
    return None

def job(model,key,data,old):
    i,style,seed=key
    name,question,kind,expected=TASKS[i]
    case=data[name];route=style=="query"
    prompt={"요청":question}
    if not route:prompt["기록"]=case[style]
    messages=[dict(role="system",content=RULE+(ROUTE if route else DETAIL)),dict(role="user",content=wire(prompt))]
    attempts=[]
    for j in range(2):
        reply=old["attempts"][j]["reply"] if old else infer(messages,seed+j,model,SCHEMA)
        assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        value=answer(reply["answer"])
        valid=value==str(kind if route else expected)
        selected=None
        if route and value in ("0","1","2","3"):
            selected={"view":KINDS[int(value)],"count":case["counts"][int(value)]}
            if valid:assert selected["count"]==expected
        attempts.append(dict(messages=messages.copy(),seed=seed+j,reply=reply,query=selected,ok=valid))
        if valid:break
        messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=VETO)])
    return dict(key=key,attempts=attempts,ok=valid)

def run(replay=True):
    data=prepare()
    keys=[[i,s,k] for i in range(len(TASKS)) for s in STYLES for k in (17,29)]
    random.Random(597723).shuffle(keys)
    params=dict(tasks=TASKS,rule=RULE,detail=DETAIL,route=ROUTE,schema=SCHEMA,veto=VETO,order=keys,options=model_trials.OPTIONS)
    stamp=sha256(wire([params,data]).encode()).hexdigest()
    def collect(model,tag):
        path=OUT/"models"/model.replace(":","-");path.mkdir(parents=True,exist_ok=True)
        cfg=path/"config.json";log=path/"trials.jsonl"
        if replay:tag=json.loads(cfg.read_bytes())["modelDigest"]
        config=dict(model=model,modelDigest=tag,toolSha256=tools(),inputSha256=stamp,**params)
        if cfg.exists():assert cfg.read_bytes()==wire(config).encode()
        else:
            assert not replay and not log.exists()
            cfg.write_bytes(wire(config).encode())
        old=[json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
        assert len(old)<=len(keys) and (not replay or len(old)==len(keys))
        results=[]
        for i,key in enumerate(keys):
            row=job(model,key,data,old[i] if i<len(old) else None)
            if i<len(old):assert row==old[i]
            else:
                with log.open("ab") as f:f.write(wire(row).encode()+b"\n")
            if not replay and i%10==9:print(model,i+1,flush=True)
            results.append(row)
        return results
    if replay:return {m:collect(m,None) for m in MODELS}
    with server() as tags:return {m:collect(m,tags[m]) for m in MODELS}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--live",action="store_true")
    rows=run(not p.parse_args().live)
    print({m:len(v) for m,v in rows.items()})
