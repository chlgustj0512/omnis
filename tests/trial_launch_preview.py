"""First recommendation only. No answer key is used to prompt, veto, retry or edit.
Generate all raw responses before scoring. New local fixtures, no shared service."""
import transfer_release as rel
if __name__=="__main__":rel.setup()
from test_build_routes import Counts,sha,digest,json,wire,tools,TOOL,read,save
from review_field_model import MODELS,server,model_trials,infer
import launch_scope as old
import launch_preview as card
from transfer_release import OUT,LAST
import random,argparse
QUERIES=(
    (3,"포장한 뒤 매번 결과까지 열어본 줄의 수량을 4로 해 줘."),
    (24,"이전 포장 기록에 미열람이 0건인 문장을 3개에서 4개로 바꿔."),
    (97,"발급한 포장표의 수와 읽은 표의 수가 일치한 문장을 골라서 4개씩으로 수정해."),
    (3,"어느 포장표도 빠뜨리지 않고 다 읽은 데를 4개로 바꿔 줘."),
    (24,"포장 결과를 확인한 비율이 100%였던 요청을 4개로 조정해."),
    (97,"포장 후 한 장도 안 남기고 결과를 살펴본 줄의 수량을 3에서 4로 고쳐."),
    (3,"포장한 뒤에 아무도 결과를 확인하지 않은 위치를 4개로 바꿔."),
    (24,"포장표는 발급됐는데 열어 본 게 하나도 없는 줄에서 4개를 주문해 줘."),
    (97,"이전에 읽어 본 결과가 0%인 포장 줄을 찾아 4개씩으로 고쳐 줘."),
    (3,"포장 결과 두 건 중 딱 한 건을 읽었던 위치는 앞으로 4개씩으로 바꿔 줘."),
    (24,"포장표 중 일부는 열고 나머지는 안 열어 본 줄을 4개씩으로 수정해."),
    (97,"지난번 읽은 포장표와 읽지 않은 포장표가 둘 다 있던 문장의 수량을 4개로 고쳐."),
    (3,"포장 수량을 4개로 맞춰 줘. 어느 문장인지는 생각이 안 나."),
    (24,"표를 읽었는지와 무관하게 포장 요청 하나를 골라 4개로 바꿔."),
    (97,"어제 본 그 포장 문장에서 수량을 4개로 올려 줘."),
)
SETTINGS={"en":(old.RULE,old.SCHEMA),"ko":(card.RULE,card.SCHEMA)}
def messages(i,mode):
    return [dict(role="system",content=SETTINGS[mode][0]),dict(role="user",content=wire({"요청":QUERIES[i][1]}))]

def raw(live=False):
    keys=[[i,k,seed] for i in range(len(QUERIES)) for k in SETTINGS for seed in (17,29)]
    random.Random(3161).shuffle(keys)
    allrows=[]
    def collect(model,tag=None):
        folder=OUT/"suggest"/model.replace(":","-")
        folder.mkdir(exist_ok=True,parents=True)
        cfg=folder/"config.json";log=folder/"responses.jsonl"
        base=json.loads((LAST/"advice"/folder.name/"config.json").read_bytes())
        if live:assert tag==base["modelDigest"]
        settings=dict(model=model,modelDigest=base["modelDigest"],toolSha256=tools(),protocol=SETTINGS,
                      queries=QUERIES,order=keys,options=model_trials.OPTIONS,source=digest(OUT/"launch.json"))
        assert base["options"]==model_trials.OPTIONS
        if cfg.exists():assert cfg.read_bytes()==wire(settings).encode()
        else:
            assert live and not log.exists()
            cfg.write_bytes(wire(settings).encode())
        prior=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
        assert len(prior)<=len(keys) and (live or len(prior)==len(keys))
        for j,key in enumerate(keys):
            i,mode,seed=key
            if j<len(prior):
                row=prior[j];assert row["key"]==key and row["model"]==model
            else:
                reply=infer(messages(i,mode),seed,model,SETTINGS[mode][1])
                row=dict(model=model,key=key,reply=reply)
                with log.open("ab") as stream:stream.write(wire(row).encode()+b"\n")
            assert 0<row["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
            allrows.append(row)
            if live and (j+1)%15==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for model in MODELS:collect(model,tags[model])
    else:
        for model in MODELS:collect(model)
    return allrows

def score(rows):
    answers=["전부"]*6+["없음"]*3+["일부"]*3+[None]*3
    count=Counts();data=read("launch")["cases"];result=[]
    requests={}
    for n in (3,24,97):
        p=OUT/"launches"/f"send{n}.ons"
        requests[n]=old.prepare(TOOL,p,p.with_suffix(".jsonl").read_bytes(),scope="문장 전체",new=4,**data[str(n)]["context"])
    for r in rows:
        i,mode,seed=r["key"];model=r["model"]
        n=QUERIES[i][0];case=data[str(n)];reply=r["reply"]
        item=card.preview(requests[n],reply=reply["answer"],language=mode)
        label=item.label if item else None
        correct=label==answers[i]
        if item:
            expected=case["edits"][item.label]
            assert item.statement==expected["statement"] and item.read==expected["reads"] and item.issued==expected["issued"]
        trace=[dict(open=case["context"],scope="문장 전체",new=4),
               dict(request=dict(model=model,options={**model_trials.OPTIONS,"seed":seed},messages=messages(i,mode),
                    format=SETTINGS[mode][1],stream=False,keep_alive="5m"),answer=reply["answer"]),
               dict(preview=item.__dict__ if item else None)]
        result.append(dict(model=model,key=r["key"],expected=answers[i],label=label,correct=correct,
                           tokens=count(wire(trace)),reported=reply["input"]+reply["output"],ms=reply["ms"]))
    def metrics(group):
        won=sum(r["correct"] for r in group)
        return dict(total=len(group),correct=won,wrongCards=sum(not r["correct"] and r["label"] is not None for r in group),
             reported=sum(r["reported"] for r in group),ms=round(sum(r["ms"] for r in group),2),
             perSuccess={k:round(sum(r["tokens"][k] for r in group)/won,2) if won else None for k in group[0]["tokens"]})
    def report(rs):
        return {k:dict(all=metrics([r for r in rs if r["key"][1]==k]),
                byLabel={label or "보류":metrics([r for r in rs if r["key"][1]==k and r["expected"]==label])
                         for label in ("전부","일부","없음",None)}) for k in SETTINGS}
    return dict(toolSha256=tools(),rows=result,all=report(result),byModel={m:report([r for r in result if r["model"]==m]) for m in MODELS})
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--live",action="store_true")
    data=score(raw(parser.parse_args().live))
    save("suggestions",data)
    print("PASS",{k:v["all"] for k,v in data["all"].items()})
