"""Paired trial. Same synthetic tasks, messages, schema, sampler, versions and tools except the menu."""
import trial_restore as base
from trial_restore import (MODELS, SEEDS, QUESTIONS, view, wire, sha, digest, GOLD_FILE, random,
                           server, infer, model_trials, json, sys, OUT as OLD)
from test_restore_query import ROOT
from restore_columns import common_panel,reopen_panel

OUT=ROOT/"output/restore-columns-0.23"
ARMS=("named","shared")

def request(i,arm,model,seed):
    assert arm in ARMS
    prompt=base.request(i,"digits",model,seed)
    if arm=="shared":
        v=view(QUESTIONS[i][0])
        msg=prompt["messages"][1]
        obj=json.loads(msg["content"])
        menu=common_panel(v)
        assert wire(reopen_panel(v,wire(menu)))==wire(obj["menu"])
        obj["menu"]=menu
        msg["content"]=wire(obj)
    return prompt

def collect(live=False):
    keys=[[i,a,s] for i in range(len(QUESTIONS)) for a in ARMS for s in SEEDS]
    random.Random(103371).shuffle(keys)
    result=[]
    def run(model,tag=None):
        dest=OUT/"trial"/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"request.jsonl";log=dest/"replies.jsonl"
        old=json.loads((OLD/"selection"/dest.name/"request.jsonl").read_bytes())
        if live:assert tag==old["modelDigest"]
        jobs=[request(i,a,model,s) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=old["modelDigest"],questions=QUESTIONS,order=keys,
                      requests=sha(wire(jobs).encode()),source=digest(OLD/"restore.json"),gold=digest(GOLD_FILE))).encode()
        if config.exists():assert config.read_bytes()==cfg
        else:
            assert live and not log.exists()
            config.write_bytes(cfg)
        recorded=[json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
        assert len(recorded)<=len(keys) and (live or len(recorded)==len(keys))
        for j,(key,prompt) in enumerate(zip(keys,jobs,strict=True)):
            sig=sha(wire(prompt).encode())
            if j<len(recorded):r=recorded[j]
            else:
                r=dict(model=model,key=key,request=sig,reply=infer(prompt["messages"],key[-1],model,prompt["format"]))
                with log.open("ab") as f:f.write(wire(r).encode()+b"\n")
            assert (r["model"],r["key"],r["request"])==(model,key,sig)
            assert 0<r["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
            result.append(r)
            if live and (j+1)%12==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for m in MODELS:run(m,tags[m])
    else:
        for m in MODELS:run(m)
    return result

if __name__=="__main__":print("responses",len(collect("--live" in sys.argv[1:])))
