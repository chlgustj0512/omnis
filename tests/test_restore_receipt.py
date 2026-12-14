"""Measure one optional read-only transmission per stored review. Never rerun a model."""
from test_assembly import save,get,sys,json
import review_restore_columns as reviews
from review_restore_columns import wire,sha,Counts,median,sample,request
from test_restore_columns import older,raw_record
import restore_receipt as new
import restore_columns as prev
from time import perf_counter_ns
from collections import Counter

def records():
    for r in older("scores")["trials"]:
        yield "older", r, raw_record(r)
    for r in reviews.get("scores")["trials"]:
        q=request(r["index"],r["arm"],r["model"],r["seed"])
        raw=wire(dict(request=q,response=r["reply"]["answer"],approval=r["approval"],tools=r["commands"]))
        yield r["arm"], r, raw

def before(group,raw,pin,count):
    if group=="shared":
        return wire(dict(sha256=pin,data=json.loads(raw)))
    return prev.choose(raw,pin,count)[0]

def total(items):
    return {k:sum(r[k] for r in items) for k in items[0]}

def compare():
    count=Counts();cases=[];refused=0;edited=0
    def reject(*args):
        nonlocal refused
        try:new.receive(*args)
        except ValueError:refused+=1;return
        raise AssertionError("accepted an altered review")
    prev_cases=reviews.get("projection")["cases"]
    for group,r,raw in records():
        pin=sha(raw.encode());old=before(group,raw,pin,count)
        assert prev.receive(old,pin)==new.receive(old,pin)==raw
        if group=="older":assert old==prev_cases[len(cases)]["wire"]
        assert count(raw)==r["tokens"]
        msg,base,actual,used=new.choose(raw,pin,count)
        assert base==count(old) and actual==count(msg)
        assert new.receive(msg,pin).encode()==raw.encode()
        assert used==all(actual[k]<base[k] for k in base)
        if not used:assert msg==old
        cases.append(dict(group=group,key=[r[k] for k in ("index","arm","model","seed")],
                         outcome=r["outcome"],pin=pin,before=base,after=actual,used=used,
                         bytes=[len(s.encode()) for s in (old,msg)],wire=msg))
        reject(msg,"0"*64);reject(msg+" ",pin);reject(msg.replace('"data":','"data":1,"data":',1),pin)
        if not used:continue
        for field in ["response","approval","rule","key","selector","menu","id"]:
            e=json.loads(msg);d=e["data"];doc=d["record"]
            if field=="response":doc["response"]+=" "
            if field=="approval":doc["approval"]["approved"]=not doc["approval"].get("approved",False)
            if field=="rule":d["rule"]+="?"
            if field=="key":doc["tools"][0]["command"][2]="0"*64
            if field=="selector":doc["request"]["messages"][1]["content"][0]="기타"
            if field=="menu":doc["tools"][0]["result"]["scope"]="partial"
            if field=="id":doc["tools"][0]["result"]["changes"][0][4]["id"]+="!"
            reject(wire(e),pin)
        if r["outcome"]=="edited":
            edited+=1
            for kind in ["id","bool","revision","verified","count","ticket","executed"]:
                e=json.loads(msg);d=e["data"]["record"]
                ops={x["command"][0]:x for x in d["tools"]}
                item=ops["plan-undo"]["result"]
                if kind=="id":item[0]=[0]
                if kind=="bool":item[0]=[True]
                if kind=="revision":item[1]="0"*64
                if kind=="ticket":d["approval"]["ticket"]="0"*64
                if kind=="executed":ops["undo-args"]["result"]="?"
                if kind=="verified":ops["verify-undo"]["result"]=True
                if kind=="count":item[0].append(item[0][0])
                reject(wire(e),pin)
    assert len(cases)==240 and edited>0
    assert len({(r["group"],*r["key"])for r in cases})==240
    for fn in [lambda x:dict(a=1,b=1),lambda x:dict(a=int(new.RULE not in x),b=int(new.RULE in x))]:
        msg,base,actual,used=new.choose(raw,pin,fn)
        assert not used and actual==base and msg==before(group,raw,pin,fn)
    reject("x"*(prev.LIMIT+1),pin)
    stats={}
    for g in ["older","named","shared","all"]:
        rows=[r for r in cases if g=="all" or r["group"]==g]
        stats[g]=dict(n=len(rows),changed=sum(r["used"] for r in rows),
            before=total([r["before"] for r in rows]),after=total([r["after"] for r in rows]),
            bytes=[sum(r["bytes"][i] for r in rows)for i in (0,1)])
    assert stats["older"]["before"]["o200k_base"]==135410
    return dict(stats=stats,cases=cases,refused=refused,editedWithShorterHistory=edited)

def speed(mode):
    count=Counts();times=[]
    for group,r,raw in records():
        pin=sha(raw.encode())
        start=perf_counter_ns()
        if mode=="old":
            msg=before(group,raw,pin,count)
            if group=="shared":count(msg)
            read=prev.receive
        else:
            msg=new.choose(raw,pin,count)[0]
            read=new.receive
        mid=perf_counter_ns()
        assert read(msg,pin)==raw
        times.append((mid-start,perf_counter_ns()-mid))
    return dict(n=len(times),sendNs=median(t[0]for t in times),openNs=median(t[1]for t in times))

def summary(runs):
    return {k:{item:median(r[item] for r in runs if r["mode"]==k)
             for item in ("sendNs","openNs","peakWorkingSet","ms")}for k in ("old","new")}

def measure():
    runs=[]
    for mode in ["old","new","new","old","old","new"]:
        rc,out,err,obs=sample([sys.executable,"-X","utf8",__file__,mode])
        assert not rc and not err,err
        runs.append(dict(mode=mode,**obs,**json.loads(out)))
    return dict(runs=runs,summary=summary(runs))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if sys.argv[1:] in [["old"],["new"]]:print(wire(speed(sys.argv[1])))
    elif "--measure" in sys.argv:
        result=measure()
        if "--record" in sys.argv:save("receipt-time",result)
        print(result["summary"])
    else:
        result=compare()
        if "--record" in sys.argv:save("receipt",result)
        assert result==get("receipt")
        print(result["stats"],result["refused"])
