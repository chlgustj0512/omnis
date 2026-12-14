"""Counterfactual retry policy, using immutable historical first answers only.
The model never receives a reference label or an authorization field.
The independent reviewer is simulated from the held-out labels.
"""
import shifts_release as rel
if __name__=="__main__":rel.setup()
from test_launch_board import *
from collections import Counter

def replay():
    tokenizer=Counts()
    original=read("suggestions")["rows"]
    board_data=read("board")["cases"]
    records={}
    for m in trial.MODELS:
        file=rel.LAST/"suggest"/m.replace(":","-")/"responses.jsonl"
        assert digest(file)==rel.prior("verification")["receipts"][file.relative_to(rel.LAST).as_posix()]
        for row in map(json.loads,file.read_bytes().splitlines()):
            k=(row["model"],*row["key"])
            assert k not in records
            records[k]=row["reply"]
    assert len(records)==len(original)==120
    refs={(r["model"],*r["key"]):r for r in original}
    assert set(refs)==set(records)
    rows=[]
    for m in trial.MODELS:
        for i,(n,query) in enumerate(trial.QUERIES):
            for mode in trial.SETTINGS:
                expected=refs[m,i,mode,17]["expected"]
                variants=board_data[str(n)]
                shared=next(iter(variants.values()))["id0"]["trace"][:2]
                events=list(shared);attempts=[];reported=0;ms=0
                for seed in (17,29):
                    k=(m,i,mode,seed)
                    answer=records[k];ref=refs[k]
                    assert expected==ref["expected"]
                    label=trial.card.interpret(answer["answer"],mode)
                    assert label==ref["label"]
                    reported+=answer["input"]+answer["output"]
                    ms+=answer["ms"]
                    request=dict(model=m,options={**trial.model_trials.OPTIONS,"seed":seed},
                              messages=trial.messages(i,mode),format=trial.SETTINGS[mode][1],stream=False,keep_alive="5m")
                    events.append(dict(request=request,answer=answer["answer"]))
                    attempts.append(dict(seed=seed,label=label))
                    if label==expected:break
                    events.append({"independentReview":"불일치"})
                outcome=("hold" if expected is None else "edit") if label==expected else "miss"
                metrics={}
                for method in ("card","id","index"):
                    trace=list(events)
                    if outcome=="edit":
                        pair=variants[label][method+"0"]["trace"]
                        assert pair[:2]==shared
                        trace.extend(pair[2:])
                    else:trace.append(dict(candidate=None))
                    metrics[method]=tokenizer(wire(trace))
                rows.append(dict(model=m,i=i,n=n,language=mode,expected=expected,attempts=attempts,
                           outcome=outcome,reported=reported,recordedMs=round(ms,2),tokens=metrics))
    def report(group):
        outcomes=Counter(r["outcome"] for r in group)
        won=outcomes["edit"]
        return dict(tasks=len(group),edits=won,holds=outcomes["hold"],failed=outcomes["miss"],
           calls=sum(len(r["attempts"]) for r in group),
           retries=sum(len(r["attempts"])-1 for r in group),
           reported=sum(r["reported"] for r in group),
           total={k:{t:sum(r["tokens"][k][t] for r in group) for t in items}
                  for k,items in rows[0]["tokens"].items()},
           perEdit={k:{t:round(sum(r["tokens"][k][t] for r in group)/won,2) for t in items}
                  for k,items in rows[0]["tokens"].items()} if won else None)
    edits=[r for r in rows if r["expected"] is not None]
    assert len(rows)==60 and len(edits)==48
    return dict(toolSha256=tools(),liveCalls=0,rows=rows,edits=report(edits),
          unspecified=report([r for r in rows if r["expected"] is None]),
          models={m:report([r for r in edits if r["model"]==m]) for m in trial.MODELS},
          sizes={str(n):report([r for r in edits if r["n"]==n]) for n in (3,24,97)})
if __name__=="__main__":
    result=replay();save("board-replay",result)
    print(result["edits"]);print(result["unspecified"])
