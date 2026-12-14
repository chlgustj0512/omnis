"""A choice starts from a request, not an already located statement. Only local generated fixtures."""
from test_build_routes import ROOT,OUT,TOOL,tools,wire,json,read,save,sha,digest,Counts
from test_launch_edit import review
from trial_ticket_review import MODELS,server,model_trials,infer,VETO,answer,group
import argparse,random

QUESTIONS=[
 (3,"포장 결과를 단 한 번도 보지 않은 곳의 수량을 3에서 4로 바꿔. 그 문장이 실행될 때마다 적용해.","없음"),
 (24,"포장 결과를 빠짐없이 챙긴 문장 전체에서 수량 3을 4로 고쳐.","전부"),
 (97,"결과를 본 적도 있고 놓친 적도 있는 포장 요청의 수량을 3에서 4로 올려. 그 자리의 모든 실행에 적용해.","일부"),
 (3,"결과를 확인한 표와 그냥 넘긴 표가 섞여 있는 포장 문장 전체의 수량을 3에서 4로 바꿔.","일부"),
 (24,"발급된 표가 모두 미열람인 포장 문장에서 매번 수량 3 대신 4를 써 줘.","없음"),
 (97,"한 건도 확인을 빼먹지 않은 포장 위치에서 매번 수량을 3에서 4로 올려.","전부"),
 (3,"모든 표를 읽은 포장 요청의 수량을 3에서 4로 바꿔. 해당 문장의 매 실행에 적용해.","전부"),
 (24,"일부만 확인한 포장 문장은 모든 회차에서 수량을 3에서 4로 고쳐.","일부"),
 (97,"포장 결과를 전혀 찾아보지 않은 곳의 수량 3을 4로 수정해. 해당 문장 전체에 적용해.","없음"),
 (3,"전부 확인한 포장 문장의 첫 번째 실행만 수량 3을 4로 바꿔.","보류"),
 (24,"어느 쪽이든 괜찮으니 포장 수량을 3에서 4로 바꿔.","보류"),
 (97,"읽은 표와 안 읽은 표가 섞인 곳에서 안 읽은 회차에만 포장 수량을 3에서 4로 바꿔.","보류")]
RULE=("포장 수량 3을 4로 바꿀 시작 문장을 한 곳만 추천하세요. "
      "이번 실행에서 그 문장의 발급 표를 모두 읽었으면 전부, 읽은 표가 0개면 없음, 나머지는 일부입니다. "
      "문장 전체 변경만 지원합니다. 특정 회차만 바꾸거나 어느 문장인지 불명확하면 보류하세요. ")
STYLES={"menu":("후보의 각 행은 [번호,발급 수,읽힌 표 수]입니다. move에는 번호나 보류를 씁니다.",["1","2","3","보류"]),
        "filter":("도구가 조건으로 문장을 찾습니다. move에는 전부, 일부, 없음, 보류 중 하나를 씁니다.",["전부","일부","없음","보류"])}
EXTRA=[
 (24,"한 번도 열어 보지 않은 표만 나왔던 포장 위치를 찾아서 거기 수량을 항상 3 대신 4로 해 줘.","없음"),
 (97,"포장표 중에 읽은 것도 안 읽은 것도 나온 줄을 찾아서 수량 3을 4로 일괄 변경해 줘.","일부"),
 (3,"받은 포장표마다 결과까지 확인한 그 줄의 수량 3을 4로 바꿔 줘.","전부"),
 (3,"읽든 말든 포장을 4개씩 해 줘.","보류"),
 (97,"표를 모두 확인하는 줄에서 딱 마지막 한 번만 4개로 해 줘.","보류"),
 (24,"원래 3개인데 처음 2회에는 4개씩 해 줘. 결과는 전혀 읽지 않았어.","보류")]
LABELS={"전부":"모두읽음","일부":"부분읽음","없음":"미열람","보류":"보류"}
SPEC=("포장 수량 3을 4로 변경할 한 문장을 지정하세요. 두 조건을 분리해서 읽으세요. "
      "1. 수정 범위가 특정 회차이거나 어떤 문장인지 알 수 없으면 보류입니다. "
      "2. 그 외에는 작업표를 과거에 읽은 비율만 보세요. 0%는 미열람, 100%는 모두읽음, 그 사이는 부분읽음. "
      "전체 변경, 매번 적용 등은 수정 범위이고 읽은 비율과 무관합니다. move에는 선택한 이름만 쓰세요.")
def job(data,key,model,counts,previous):
    i,style,seed=key
    n,question,want=(QUESTIONS+EXTRA)[i];info=data[str(n)]
    scoped=style=="scope"
    note,labels=("",list(LABELS.values())) if scoped else STYLES[style]
    schema=dict(type="object",properties={"move":{"type":"string","enum":labels}},required=["move"],additionalProperties=False)
    doc={"요청":question}
    if style=="menu":doc["후보"]=info["menu"]
    messages=[dict(role="system",content=SPEC if scoped else RULE+note),dict(role="user",content=wire(doc))]
    attempts=[];trace=[dict(open=info["context"],snapshot=info["snapshot"],view=style)]
    expected=LABELS[want] if scoped else want if style=="filter" or want=="보류" else str(info["edits"][want]["pick"])
    for j in range(2):
        reply=previous["attempts"][j] if previous else infer(messages,seed+j,model,schema)
        assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        trace.append(dict(request=dict(model=model,options={**model_trials.OPTIONS,"seed":seed+j},format=schema,
                            messages=list(messages),stream=False,keep_alive="5m"),answer=reply["answer"]))
        choice=answer(reply["answer"]);ok=choice==expected
        # Teacher check stands in for independent scope and identity approval. No wrong write.
        attempts.append(reply);trace.append(dict(accepted=ok))
        if ok:break
        messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=VETO)])
    candidate=None
    if ok and want!="보류":
        path=OUT/"launches"/f"send{n}.ons"
        session=review(TOOL,path,path.with_suffix(".jsonl").read_bytes(),**info["context"])
        proposal={v:k for k,v in LABELS.items()}[choice] if scoped else choice if style=="filter" else session.rows[int(choice)-1].label
        expected_id=info["edits"][want]["statement"]
        assert proposal==want and session.select(proposal).statement==expected_id
        args=dict(snapshot=info["snapshot"],confirmed_id=expected_id,confirmed_label=want,whole_statement=True,new=4)
        candidate=sha(session.candidate(**args))
        assert candidate==info["edits"][want]["candidate"]
        trace.append(dict(approval=args,candidate=candidate,verified=True))
    else:trace.append(dict(result="hold" if ok else "unresolved"))
    return dict(model=model,key=key,attempts=attempts,correct=ok,first=ok and len(attempts)==1,
                candidate=candidate,hold=want=="보류",tokens=counts(wire(trace)),
                reported=sum(x["input"]+x["output"] for x in attempts),ms=round(sum(x["ms"] for x in attempts),2))
def trial(live=False,*,scoped=False):
    styles={"scope":list(LABELS.values())} if scoped else STYLES
    questions=QUESTIONS+EXTRA if scoped else QUESTIONS
    data=read("launch");counts=Counts();rows=[]
    assert data["toolSha256"]==tools()
    keys=[[i,k,seed] for i in range(len(questions)) for k in styles for seed in (17,29)]
    random.Random(29059).shuffle(keys)
    def collect(model,tag=None):
        folder=OUT/("scope-models" if scoped else "models")/model.replace(":","-");folder.mkdir(exist_ok=True,parents=True)
        cfg=folder/"config.json";log=folder/"trials.jsonl"
        if not live:tag=json.loads(cfg.read_bytes())["modelDigest"]
        assert tag and tag==json.loads((ROOT/"output/build-flowcheck-0.23/models"/folder.name/"config.json").read_bytes())["modelDigest"]
        settings=dict(model=model,modelDigest=tag,toolSha256=tools(),tasks=questions,options=model_trials.OPTIONS,order=keys,
                      styles=styles,rule=SPEC if scoped else RULE,feedback=VETO,source=digest(OUT/"launch.json"))
        if cfg.exists():assert cfg.read_bytes()==wire(settings).encode()
        else:
            assert live and not log.exists()
            cfg.write_bytes(wire(settings).encode())
        prior=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
        assert len(prior)<=len(keys) and (live or len(prior)==len(keys))
        for j,k in enumerate(keys):
            old=prior[j] if j<len(prior) else None
            r=job(data["cases"],k,model,counts,old)
            if old:assert old==r
            else:
                with log.open("ab") as f:f.write(wire(r).encode()+b"\n")
            rows.append(r)
            if live and not (j+1)%12:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for model in MODELS:collect(model,tags[model])
    else:
        for model in MODELS:collect(model)
    def groups(model=None):
        by={}
        for style in (("scope","fresh") if scoped else styles):
            items=[r for r in rows if r["key"][1]==("scope" if scoped else style) and
                   ((style=="fresh")==(r["key"][0]>=len(QUESTIONS))) and (not model or r["model"]==model)]
            by[style]=dict(all=group(items),edit=group([r for r in items if not r["hold"]]),hold=group([r for r in items if r["hold"]]))
        return by
    return dict(toolSha256=tools(),tasks=len(rows),calls=sum(len(r["attempts"]) for r in rows),rows=rows,
                combined=groups(),byModel={m:groups(m) for m in MODELS})
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--live",action="store_true")
    parser.add_argument("--scoped",action="store_true");args=parser.parse_args()
    data=trial(args.live,scoped=args.scoped);save("scoped" if args.scoped else "trials",data)
    print("PASS",data["calls"],{s:[v[k]["correct"] for k in ("edit","hold")] for s,v in data["combined"].items()})
