"""Replay real local replies through proposal, independent simulated confirmation and native edits.
Never use this answer key in inference. Keep model accounting separate from serialized traces.
"""
from trial_locations import (collect,RESULT,OUT,ROOT,digest,wire,json,sha,tools,read,SEEDS,ARMS,
                             QUESTIONS,MODELS,messages,SCHEMA,model_trials)
from test_launch_location import SPECS,TOOL,Counts,prepare,locate,refuse
from location_pick import suggestion,named_rows
from statistics import median
from location_controls import controls
import sys

EXPECTED=(1,2,0,1,2,0,1,2,3,0)
MODES=(*ARMS,"named")

def reviews(cases):
    panels={}
    for n,tag,order,pat,word,facts in SPECS:
        case=cases[str(n)]
        src=OUT/"siblings"/(tag+".ons")
        info=case["edits"]["1"]["traces"]["compact"][0]
        assert digest(src)==case["package"]
        req=prepare(TOOL,src,src.with_suffix(".jsonl").read_bytes(),**info["open"])
        panel=locate(req,facts,"일부")
        for m in ARMS:assert panel.display(compact=m=="compact")==case["edits"]["1"]["traces"][m][1]
        shown=named_rows(panel)
        compact=panel.display(compact=True)
        assert shown["rows"]==[dict(zip(compact["fields"],r,strict=True)) for r in compact["rows"]]
        assert [list(row.values()) for row in shown["rows"]]==compact["rows"]
        for bad in ('{}','{"pick":true}','{"pick":"1"}','{"pick":0.0}','{"pick":1,"pick":2}',
                    '{"pick":1,"approve":true}','[]','{"pick":-1}','{"pick":99}',None):
            refuse(suggestion,panel,key=panel.key,reply=bad)
        refuse(suggestion,panel,key="0"*64,reply='{"pick":1}')
        assert suggestion(panel,key=panel.key,reply='{"pick":0}') is None
        panels[n]=panel
    return panels

def review():
    cases=read("locations")["cases"]
    raw=collect()+collect(named=True)
    replies={(r["model"],*r["key"]):r["reply"] for r in raw}
    assert len(replies)==len(raw)==120
    panels=reviews(cases)
    count=Counts();trials=[]
    for model in MODELS:
        for m in MODES:
            fmt="compact" if m=="named" else m
            for i,((n,q),expected) in enumerate(zip(QUESTIONS,EXPECTED,strict=True)):
                case=cases[str(n)];menu=panels[n]
                edit=case["edits"].get(str(expected))
                opening=case["edits"]["1"]["traces"][fmt][0]
                for seed in SEEDS:
                    r=replies[model,i,m,seed]
                    args=dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=SCHEMA,
                              messages=messages(cases,i,m),stream=False,keep_alive="5m")
                    trace=[opening,dict(request=args,answer=r["answer"])]
                    try:
                        card=suggestion(menu,key=menu.key,reply=r["answer"])
                        picked=card.index if card else 0
                    except ValueError:
                        picked=-1;card=None
                    if card:
                        trace.extend([dict(key=menu.key,index=picked),dict(preview=card.__dict__)])
                        if picked==expected:
                            reference=edit["traces"][fmt]
                            assert trace[-2:]==reference[2:4]
                            # Independent test operator knows the requested location.
                            data=menu.confirm(card,**reference[4]["approve"])
                            assert sha(data)==edit["candidate"]
                            trace+=reference[4:]
                        else:
                            if edit:refuse(menu.confirm,card,**edit["traces"][fmt][4]["approve"])
                            trace.append(dict(rejected="문장 불일치" if edit else "대상 미정"))
                    else:trace.append(dict(hold="보류" if picked==0 else "형식 오류"))
                    assert digest(menu.request.view.origin)==case["package"]
                    trials.append(dict(model=model,arm=m,question=i,n=n,seed=seed,expected=expected,pick=picked,
                                       trace=trace,tokens=count(wire(trace)),reported=r["input"]+r["output"],ms=r["ms"]))
    summary={};pairs=[]
    def total(rows):
        tasks=sum(x["expected"]>0 for x in rows)
        edits=sum(x["expected"]>0 and x["pick"]==x["expected"] for x in rows)
        hold=sum(x["expected"]==x["pick"]==0 for x in rows)
        tokens={k:sum(x["tokens"][k] for x in rows) for k in rows[0]["tokens"]}
        return dict(tasks=tasks,edits=edits,holdTasks=len(rows)-tasks,holds=hold,
                    missed=sum(x["expected"]>0 and x["pick"]==0 for x in rows),
                    wrongSuggestions=sum(x["pick"]>0 and x["expected"]!=x["pick"] for x in rows),
                    malformed=sum(x["pick"]<0 for x in rows),retries=sum(x.get("retry",False) for x in rows),
                    serialized=tokens,perEdit={k:round(v/edits,2) if edits else None for k,v in tokens.items()},
                    modelTokens=sum(x["reported"] for x in rows),medianMs=round(median(x["ms"] for x in rows),2))
    # The second seed was run independently on the same input, without feedback.
    # Re-use it for a separate, explicitly simulated retry policy after a wrong answer.
    for first in trials:
        if first["seed"]!=SEEDS[0]:continue
        record=first.copy()
        retry=first["pick"]!=first["expected"] and first["expected"]>0
        if retry:
            other,=[x for x in trials if x["seed"]==SEEDS[1] and all(x[k]==first[k] for k in ("model","question","arm"))]
            record["trace"]=first["trace"]+other["trace"][1:]
            record["pick"]=other["pick"]
            record["tokens"]=count(wire(record["trace"]))
            record["reported"]+=other["reported"]
            record["ms"]+=other["ms"]
        record["retry"]=retry
        pairs.append(record)
    for name,rows in (("single",trials),("simulatedRetry",pairs)):
        summary[name]={}
        for model in [*MODELS,"combined"]:
            summary[name][model]={m:total([x for x in rows if x["arm"]==m and model in (x["model"],"combined")]) for m in MODES}
    return dict(toolSha256=tools(),locations=digest(OUT/"locations.json"),modelCalls=len(trials),
                guards=33,summary=summary,trials=trials,replay=pairs)

def main():
    report=review()
    target=RESULT/"analysis.json"
    if "--verify" in sys.argv:
        assert target.read_bytes()==wire(report).encode()
        assert json.loads((RESULT/"controls.json").read_bytes())==controls()
        from pypdf import PdfReader
        doc=PdfReader(ROOT/"output/pdf/OMNIS_AI문장선택실측_0.23-dev.pdf")
        assert len(doc.pages)==2
        for i,page in enumerate(doc.pages):
            assert len(page["/Annots"])==1
            assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
            assert ("2,486.09" if i==0 else "1,111") in page.extract_text()
        # An independent tally counts actual confirmed products, not raw correct picks.
        for m in MODES:
            rows=[x for x in report["trials"] if x["arm"]==m]
            assert len(rows)==40 and len({(r["model"],r["seed"],r["question"]) for r in rows})==40
            completed=[r for r in rows if "candidate" in r["trace"][-1]]
            assert all(r["pick"]==EXPECTED[r["question"]]>0 for r in completed)
            assert all(r["expected"]>0 for r in completed)
            summary=report["summary"]["single"]["combined"][m]
            assert summary["edits"]==len(completed)
            assert summary["holds"]==sum(x["expected"]==0 and x["pick"]==0 for x in rows)
            assert all(r["ms"]>0 and r["reported"]>0 for r in rows)
            for tok in summary["perEdit"]:
                assert round(sum(r["tokens"][tok] for r in rows)/len(completed),2)==summary["perEdit"][tok]
        release=read("verification")
        assert release["receipts"]["locations.json"]==report["locations"] and release["toolSha256"]==tools()
        for f,h in release["files"].items():assert digest(ROOT/f)==h,f
        files=[p for p in RESULT.rglob("*") if p.is_file() and p.name!="verification.json"]
        files.extend(ROOT/name for name in ("tests/trial_locations.py","tests/review_locations.py",
              "tests/location_controls.py","experiments/ai_view/location_pick.py","docs/implementation/LOCATION-TRIAL.md",
              "tmp/pdfs/review_location_trial.py","output/pdf/OMNIS_AI문장선택실측_0.23-dev.pdf",
              "output/build-reread-0.23/verification.json"))
        checks={p.relative_to(ROOT).as_posix():digest(p) for p in files}
        v=RESULT/"verification.json"
        record=wire(dict(calls=120,fixtures=3,changes=7,pythonChanges=14,files=dict(sorted(checks.items())))).encode()
        if v.exists():assert record==v.read_bytes()
        else:v.write_bytes(record)
        print("PASS",len(files),"files, 120 local responses, 14 Python changes and 7 matching OMNIS targets")
    else:target.write_bytes(wire(report).encode())
    for k,data in report["summary"].items():
        for name,modes in data.items():
            print(k,name,[(m,x["edits"],x["holds"],x["wrongSuggestions"],x["retries"],x["perEdit"]["o200k_base"]) for m,x in modes.items()])
if __name__=="__main__":main()
