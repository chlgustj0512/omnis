"""Named query, explicit abstention. Fixture questions only, no code or project data to a remote service."""
from pathlib import Path
from hashlib import sha256
import argparse,json,random
from trial_task_audit import TASKS,VETO,answer,tools,server,model_trials,MODELS,infer,wire
from test_build_audit import ROOT

OUT=ROOT/"output/build-duty-0.23"
NEW=[
    ("foreignFalse","다른 쪽이 이미 봤더라도 소속 구역에서 미처 확인 못 한 비정상 종료 수는?",1,1),
    ("foreignFalse","담당이 아닌 사람도 포함해서 단 한 곳도 읽지 않은 비정상 종료가 몇 건이지?",0,0),
    ("screen","취소된 것도 포함해서 어느 쪽에서도 결과를 열어 보지 않은 작업표의 실패를 세 줘.",0,1),
    ("screen","취소된 하위 작업까지 포함해 소속 구역이 안 본 비정상 종료 수를 알려 줘.",1,1),
    ("clean","정리를 맡겼는데 그 정리 자체가 정상적으로 마무리되지 않은 건 몇 개야?",3,2),
    ("full","처음부터 받아 주지 않은 시작 요청은 몇 개야?",2,1),
]
AMBIGUOUS=[
    ("foreignFalse","미확인 건수 좀 알려 줘.",4,None),
    ("foreignFalse","실패가 몇 개나 남았지?",4,None),
    ("screen","확인 안 한 걸 찾아서 세 줘.",4,None),
    ("clean","문제가 몇 건인지 알려 줘.",4,None),
    ("full","처리 못 한 요청은 몇 개인가요?",4,None),
    ("found","이 파일들의 이름이 뭐야?",4,None),
]
CASES=TASKS+NEW+AMBIGUOUS
CHOICES=["안읽음","담당","거절","정리","보류"]
RULE=("질문에 맞는 조회 이름만 move에 넣으세요. 개수는 도구가 셉니다. "
      "안읽음=작업표로 아무도 읽지 않은 비정상 종료. 담당=소속 구역에서 확인하지 않은 하위 작업의 비정상 종료. "
      "둘 다 취소와 자원 부족 포함, 정리와 거절 제외. 거절=시작 또는 등록이 거절된 요청. 정리=정리 작업 자체의 비정상 종료. "
      "누가 확인해야 하는지 모호하거나 해당 조회가 없으면 보류하세요.")
SCHEMA={"type":"object","properties":{"move":{"type":"string","enum":CHOICES}},
        "required":["move"],"additionalProperties":False}

def one(model,i,seed,prior):
    name,query,key,_=CASES[i]
    messages=[dict(role="system",content=RULE),dict(role="user",content=wire({"요청":query}))]
    attempts=[]
    for j in range(2):
        reply=prior["attempts"][j]["reply"] if prior else infer(messages,seed+j,model,SCHEMA)
        assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        chosen=answer(reply["answer"])
        correct=chosen==CHOICES[key]
        attempts.append(dict(messages=messages.copy(),seed=seed+j,reply=reply,chosen=chosen,ok=correct))
        if correct:break
        messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=VETO)])
    return dict(key=[i,seed],attempts=attempts,ok=correct)

def trial(replay=True):
    keys=[[i,seed] for i in range(len(CASES)) for seed in (17,29)]
    random.Random(597723).shuffle(keys)
    def collect(model,tag):
        folder=OUT/"models"/model.replace(":","-");folder.mkdir(exist_ok=True,parents=True)
        cfg=folder/"config.json";log=folder/"trials.jsonl"
        if replay:tag=json.loads(cfg.read_bytes())["modelDigest"]
        settings=dict(model=model,modelDigest=tag,toolSha256=tools(),tasks=CASES,rule=RULE,schema=SCHEMA,
                      options=model_trials.OPTIONS,order=keys,feedback=VETO)
        if cfg.exists():assert cfg.read_bytes()==wire(settings).encode()
        else:
            assert not replay and not log.exists()
            cfg.write_bytes(wire(settings).encode())
        prior=[json.loads(t) for t in log.read_bytes().splitlines()] if log.exists() else []
        assert len(prior)<=len(keys) and (not replay or len(prior)==len(keys))
        rows=[]
        for j,(i,seed) in enumerate(keys):
            old=prior[j] if j<len(prior) else None
            row=one(model,i,seed,old)
            if old:assert row==old
            else:
                with log.open("ab") as f:f.write(wire(row).encode()+b"\n")
            rows.append(row)
            if not replay and j%9==8:print(model,j+1,flush=True)
        return rows
    if replay:return {m:collect(m,None) for m in MODELS}
    with server() as tags:return {m:collect(m,tags[m]) for m in MODELS}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    for m,rows in trial(not parser.parse_args().live).items():print(m,len(rows),sum(r["ok"] for r in rows))
