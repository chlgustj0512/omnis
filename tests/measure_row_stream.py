"""Compare materialized and streaming search. Stream a file larger than the VM heap."""
from test_row_stream import (ROOT,OUT,PROGRAM,STAGE,FILES,TOOL,SEARCH,COUNT,get,save,groups,terms,cmd,
                             tempfile,Path,json,wire,val,sha256)
from review_fold_file import sample
from statistics import median

H=["종류","비고"];LINE=("일반,"+"가"*48+"\r\n").encode()
HOT=("대상,"+"가"*48+"\r\n").encode()
HEAD=(",".join(H)+"\r\n").encode()
P=[("종류","대상")]
SIZES=(96,10000,1000000)
def fixture(f,n,late=False):
    buf=LINE*1000
    h=sha256()
    with f.open("wb") as out:
        def add(data):h.update(data);out.write(data)
        add(HEAD);add(HOT)
        for _ in range((n-2)//1000):add(buf)
        add(LINE*((n-2)%1000))
        add(HOT if late else LINE)
    assert f.stat().st_size==len(HEAD)+n*len(LINE)
    return h.hexdigest()
def sizes():
    before=OUT/"previous/standalone";interim=get("initial-size")
    return {k:[(before/k).stat().st_size,interim[k]["bytes"],(STAGE/k).stat().st_size] for k in FILES}
def summary(runs):
    data={}
    for n in SIZES:
        for op in ("materialized","find","count"):
            group=[r for r in runs if r["n"]==n and r["mode"]==op]
            if op=="materialized" and n!=96:
                assert not group
                continue
            assert len(group)==5
            data[str(n)+"-"+op]=dict(ms=round(median(r["ms"] for r in group),3),
                high=max(r["peakWorkingSet"] for r in group),low=min(r["peakWorkingSet"] for r in group))
    return data

def main(w):
    f=w/"input.csv";records={};runs=[]
    for n in SIZES:
        key=fixture(f,n);size=f.stat().st_size
        d=records[str(n)]=dict(sha256=key,bytes=size,rows=n)
        search=groups([(1,P)])
        calls=dict(find=cmd(TOOL,PROGRAM,SEARCH,f,"--arg",search),count=cmd(TOOL,PROGRAM,COUNT,f,"--arg",terms(P)))
        if n==96:
            table=[["대상","가"*48]]+[["일반","가"*48]]*(n-1)
            calls["materialized"]=[OUT/"previous/standalone"/TOOL.name,"run",PROGRAM,"--arg",wire(H),
                                   "--arg",wire(table),"--arg",search]
        for j in range(5):
            names=list(calls)
            for name in names[j%len(names):]+names[:j%len(names)]:
                code,out,err,cost=sample(calls[name])
                assert not code and not err
                if name=="materialized":assert out.decode().strip()=="성공([1])"
                else:
                    r=json.loads(out)
                    assert r["phase"]=="finish" and r["rows"]==n and r["bytesConsumed"]==size
                    assert val(r)==([1] if name=="find" else 1)
                    assert r["reads"]==(size+4095)//4096
                    d[name]=r
                runs.append(dict(n=n,mode=name,round=j+1,**cost))
        print("PASS",n,size,flush=True)
    assert f.stat().st_size>128*1024*1024
    late=fixture(f,n,True)
    code,out,err,cost=sample([*calls["find"],"--require-ok"])
    r=json.loads(out)
    assert code==1 and not err and val(r)=="E_QUERY_MANY" and r["phase"]=="step" and r["rows"]==n
    assert r["bytesConsumed"]==f.stat().st_size
    return dict(fixtures=records,methods=sizes(),runs=runs,summary=summary(runs),late=dict(sha256=late,output=r,**cost))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        rec=main(Path(folder));save("performance",rec)
    print(rec["summary"])
