"""Independent repeat with and without redundant literal type tags."""
import trial_count as first
from trial_count import (MODELS,SEEDS,server,infer,json,random,wire,sha,sys,OLD,OUT,digest,view,CASES,QUESTIONS,GOLD_FILE)
from restore_typed import compact
ARMS=("limited","typed")

def request(i,arm,model,seed):
    assert arm in ARMS
    item=first.request(i,"limited",model,seed)
    if arm=="typed":
        msg=item["messages"][1]
        content=json.loads(msg["content"])
        content["menu"]=compact(view(CASES[i][0]))
        msg["content"]=wire(content)
    return item

def collect(live=False):
    return first.collect(live,arms=ARMS,make=request,trial="trial-typed",order=710721)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("responses",len(collect("--live" in sys.argv[1:])))
