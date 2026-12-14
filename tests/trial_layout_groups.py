"""Fresh single-arm follow-up. Same questions, seeds, numbering and models."""
import trial_layout as prior
from trial_layout import view,CASES,wire,sys
from layout_lookup import grouped,restore
ARMS=("groups",)
def request(i,arm,model,seed):
    assert arm=="groups"
    p=prior.request(i,"menu",model,seed)
    v=view(CASES[i][0])
    menu=grouped(v)
    assert restore(v,v.key,menu)==v.menu()
    rule=p["messages"][0]
    old="각 행은 [번호,모듈,함수]야."
    assert old in rule["content"]
    rule["content"]=rule["content"].replace(old,"각 묶음은 [모듈,[[번호,함수],...]]야.")
    p["messages"][1]["content"]=wire(dict(key=v.key,request=CASES[i][1],menu=menu))
    return p
def collect(live=False):
    return prior.collect(live,arms=ARMS,make=request,folder="trial-groups")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print(len(collect("--live"in sys.argv)))
