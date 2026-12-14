"""One paired decision shared by both clients. No generated code is executed."""
import argparse
import json
import random
import tempfile
from test_build_names import ROOT,OUT,FILES,STAGE,TOOL,ok,lights,ids,digest,revision
from review_field_model import MODELS,model_trials,infer,server,wire

RULE=("편집기가 지정한 가운데 조명 한 개의 변경 방식만 고르세요. 다른 조명은 유지합니다. "
      "나중에 권장값이 달라질 때의 동작을 요청에서 결정할 수 없으면 보류하세요. "
      "선택지의 키를 문자열 move에 넣어 JSON으로 답하세요.")
LABELS=("연결","고정","보류")
DETAILS=("권장 설정에 연결해서 이후에도 따라감","지금의 권장 수치를 숫자로 고정","결정 전까지 변경하지 않음")
TASKS={
    2:("낮 가운데를 권장으로. 다음에 권장이 내려가면 같이 내려가게 해 줘.",
       "낮 가운데만 60으로 고정해. 나중에 권장이 달라져도 그대로 둬.",
       "낮 가운데만 일단 60으로 맞춰. 앞으로 어떻게 할지는 아직 못 정했어."),
    24:("낮 가운데가 언제나 주간 권장 밝기와 같게 해 줘.",
        "주간 가운데를 지금 권장하는 값으로 맞춰 놓고 권장 설정과는 연결하지 마.",
        "주간 가운데는 지금 권장 밝기랑 맞춰 줘. 나중에 연동할지는 보류야."),
    97:("낮 가운데는 60에 묶지 마. 나중에 권장이 55라면 이 등도 55여야 해.",
        "낮 가운데만 지금 권장 밝기로. 나중에 권장이 55가 되더라도 이 등만 60이어야 해.",
        "낮 가운데 밝기를 지금은 60으로 하고 싶어. 다음번에 55로 같이 바꿀지는 모르겠어.")}
STYLES=("labels","numbers")
def prompt(key):
    size,index,style,seed=key
    order=(0,1,2) if seed==17 else (2,1,0)
    labels=[LABELS[i] for i in order] if style=="labels" else ["1","2","3"]
    options={k:DETAILS[i] for k,i in zip(labels,order,strict=True)}
    data={"요청":TASKS[size][index],"위치":"낮 가운데","현재":80,"권장":60,"선택지":options}
    messages=[{"role":"system","content":RULE},{"role":"user","content":wire(data)}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":labels}},
            "required":["move"],"additionalProperties":False}
    return messages,schema,dict(zip(labels,order,strict=True))
def parse(answer,choices):
    try:
        obj=json.loads(answer,object_pairs_hook=tuple)
        if isinstance(obj,tuple) and len(obj)==1 and obj[0][0]=="move" and isinstance(obj[0][1],str):
            return choices.get(obj[0][1],-1)
    except (IndexError,ValueError,TypeError,KeyError): pass
    return -1
def fixture(work,size):
    pkg=lights(work,size)
    before,after,stmt=ids(size)
    nodes={n["id"]:n for n in json.loads(pkg.read_bytes())["nodes"]}
    reads=json.loads(ok(TOOL,"read-refs",pkg,stmt))
    assert reads["revision"]==revision(pkg) and [x["target"]["id"] for x in reads["reads"]]==[before]*3
    assert [nodes[x]["attributes"]["value"] for x in (before,after)]==[["integer","80"],["integer","60"]]
    assert sum(n["kind"]=="function" for n in nodes.values())==size
    return digest(pkg)
def collect(model,tag,inputs,replay):
    folder=OUT/"models"/model.replace(":","-"); folder.mkdir(exist_ok=True,parents=True)
    cfg=folder/"config.json"; log=folder/"trials.jsonl"
    keys=[[s,i,k,r] for s in TASKS for i in range(3) for k in STYLES for r in (17,29)]
    random.Random(5203).shuffle(keys)
    if replay: tag=json.loads(cfg.read_bytes())["modelDigest"]
    config={"model":model,"modelDigest":tag,"options":model_trials.OPTIONS,"orderedKeys":keys,
            "inputs":inputs,"toolSha256":{n:digest(STAGE/n) for n in FILES},"retries":0}
    if replay:
        # Keep the actual collection tool on record. Re-run the current
        # fixture and require identical package hashes and prompt contents.
        config["toolSha256"]=json.loads((OUT/"initial/cost.json").read_bytes())["toolSha256"]
    if cfg.exists(): assert json.loads(cfg.read_bytes())==config
    else:
        assert not replay and not log.exists()
        cfg.write_text(wire(config),encoding="utf8")
    data=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
    assert len(data)<=len(keys) and (not replay or len(data)==len(keys))
    for j,key in enumerate(keys):
        messages,schema,mapping=prompt(key)
        resp=data[j]["response"] if j<len(data) else infer(messages,key[3],model,schema)
        assert 0<resp["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"] and resp["output"]>0
        action=parse(resp["answer"],mapping)
        row={"key":key,"messages":messages,"schema":schema,"response":resp,"action":action}
        if j<len(data): assert data[j]==row
        else:
            with log.open("ab") as f: f.write(wire(row).encode()+b"\n")
        if (j+1)%12==0: print(model,j+1,flush=True)
def main(replay):
    assert parse('{"move":"1","move":"1"}',{"1":1})==parse('{"move":1}',{"1":1})==-1
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        from pathlib import Path
        inputs={str(s):fixture(Path(d),s) for s in TASKS}
    if replay:
        for model in MODELS: collect(model,None,inputs,True)
    else:
        with server() as tags:
            for model in MODELS:
                collect(model,tags[model],inputs,False)
                model_trials.api("/api/generate",{"model":model,"keep_alive":0})
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--replay",action="store_true")
    main(p.parse_args().replay)
