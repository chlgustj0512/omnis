"""Hold-out edits after exact numeric index conversion, with paired Python controls."""
import argparse
import json
from pathlib import Path
import tempfile

from binding_table_trials import Case, Counts, FIELD_USAGE_GUIDE, NEW_NAME, ROOT, RULE, SCHEMA
from binding_table_trials import fixtures, measure, programs, trials, wire


CASES = {
    "wrap":Case(2,(0,1,0,1,0),3,("integer.widen(unsigned<8>.wrap(257))","257 % 256")),
    "saturate":Case(32,(1,0,0,1,1,0,1,0),5,
                    ("integer.widen(signed<8>.saturate(170))-126","min(127,max(-128,170)) - 126")),
    "wide":Case(97,(1,0,1,1,0,0,1,0,1,1,0,0),12,
                ("integer.widen(unsigned<64>.of(18446744073709551615))-18446744073709551614",
                 "18446744073709551615 - 18446744073709551614")),
}
MODES = ("omnis-inline","omnis-query","python-inline","python-query")
OUT = ROOT/"output/fixed-inference-0.23"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    p.add_argument("--model",choices=("qwen2.5-coder:7b","llama3.1:8b"))
    p.add_argument("--replay",action="store_true")
    a=p.parse_args()
    if a.replay and not a.model:
        p.error("replay requires a model")
    dest=a.out/a.model.replace(":","-") if a.model else a.out
    if a.model and not a.replay and any((dest/f).exists() for f in ("config.json","tasks.jsonl")):
        p.error("choose a fresh result directory")
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        views,events,samples,verify=fixtures(Path(temp),CASES)
        if a.model:
            jobs={k:(f"Use field occurrence {c.occurrence} counting from 1. Rename its declaration to {NEW_NAME}. "
                     "Give its declaration path and the count of reads of that declaration in this statement.",k)
                  for k,c in CASES.items()}
            trials(dest,a.replay,prepare=lambda:(views,verify,{}),tasks=jobs,modes=MODES,per_task_view=True,
                   model_name=a.model,python_source="",query_for=lambda m:{},
                   protocol_for=lambda m,v:(RULE+(FIELD_USAGE_GUIDE if m.endswith("-query") else ""),SCHEMA),
                   opening_events_for=lambda m,k:list(events[m,k]),
                   condition="Known source, statement and occurrence; matched fixed index outputs. "
                             "Python has a local type annotation; Omnis infers the selected record. "
                             "Full receipt vs focused receipt including its one-sentence usage instruction.")
            return
        count=Counts()
        result={}
        for key,case in CASES.items():
            om,py=programs(case,key)
            row={"functions":case.functions,"reads":len(case.order),"fullSource":{"omnis":count(om),"python":count(py)}}
            for mode in MODES:
                v=views[mode][key]
                row[mode]={"lookupSamples":samples[mode,key],"context":count(wire(v))}
                if mode.endswith("-query"):
                    assert v["status"]=="inspected" and v["count"]["state"]=="exact"
                    answer={"path":v["selection"]["declaration"]["path"],"uses":v["count"]["known"]}
                    receipt,host=measure(lambda:verify(mode,answer,key))
                    trace=events[mode,key]+[{"request":{"tool":"verify_rename","review":v["review"],
                                            "name":NEW_NAME,"answer":answer},"response":receipt}]
                    row[mode]["direct"]={"modelCalls":0,"wire":trace,"tokens":count(wire(trace)),
                                         "editRequest":count(wire(trace[-1]["request"])),"verifySample":host}
            result[key]=row
        (dest/"lookup-costs.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS matched outputs and six direct edits, three tokenizers")


if __name__=="__main__":
    main()
