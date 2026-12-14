"""Fresh processes; one million transaction values including fractions, quantities and refunds."""
from test_number_reader import (ROOT,OUT,PROGRAM,CALLS,TOOL,cmd,check_table,args,Path,tempfile,sha256,
                                digest,json,save,get)
from review_fold_file import sample
from statistics import median
from fractions import Fraction
import sys
HEADER="상품,단가,수량,상태\r\n".encode()
PERIOD="차,0.1,2,확정\r\n우유,1/3,3,확정\r\n차,0.20,1,확정\r\n물,0,4,확정\r\n우유,1.25e-1,4,보류\r\n차,-1/10,1,확정\r\n차,0.125,4,확정\r\n물,1,0,확정\r\n".encode()
FILTER=[("상태","확정")]
def generate(path,n,fail=False):
    assert n%8==0
    block=PERIOD*250
    with path.open("wb") as f:
        f.write(HEADER)
        for _ in range(n//2000):f.write(block)
        f.write(PERIOD*((n%2000)//8))
        if fail:
            f.seek(-len("물,1,0,확정\r\n".encode()),2)
            f.write("물,1/0,0,확정\r\n".encode())
    return dict(rows=n,sha256=digest(path),size=path.stat().st_size)

def expect(n,by):
    blocks=n//8
    items=[["차",blocks*4,str(Fraction(blocks*4,5))],["우유",blocks,str(blocks)],["물",blocks*2,"0"]] if by else []
    return dict(rows=n,matched=blocks*7,total=str(Fraction(blocks*9,5)),groups=items)

def summarize(runs):
    summary={}
    for n in (96,10000,1000000):
        for by in [False,True]:
            items=[r for r in runs if r["rows"]==n and r["grouped"]==by]
            assert sorted(t["round"] for t in items)==[1,2,3]
            summary[str(n)+("-groups" if by else "-total")]=dict(ms=median(k["ms"] for k in items),
                peak=max(k["peakWorkingSet"] for k in items))
    return summary

def measure(w):
    fixture=w/"input.csv";files=[];runs=[]
    for n in (96,10000,1000000):
        info=generate(fixture,n);files.append(info)
        for j in range(3):
            for by in ([False,True] if j%2==0 else [True,False]):
                q=args(key="상품" if by else None,where=FILTER)
                code,raw,err,r=sample(cmd(TOOL,PROGRAM,CALLS,fixture,*q,"--require-ok"))
                assert not code and not err,(code,err)
                receipt=json.loads(raw)
                assert receipt["bytesConsumed"]==info["size"] and check_table(receipt)==expect(n,by)
                runs.append(dict(rows=n,grouped=by,round=j+1,reply=receipt,**r))
                print(n,by,j+1,r,flush=True)
    bad=generate(fixture,1000000,True)
    code,raw,err,r=sample(cmd(TOOL,PROGRAM,CALLS,fixture,*args(where=FILTER),"--require-ok"))
    assert code==1 and not err
    receipt=json.loads(raw)
    assert receipt["bytesConsumed"]==bad["size"] and check_table(receipt)==dict(code="E_ZERO_DIVIDE",field="단가",row=1000000)
    return dict(files=files,runs=runs,summary=summarize(runs),image=digest(PROGRAM),exe=digest(TOOL),
                last=dict(input=bad,reply=receipt,**r))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        rec=measure(Path(d))
    if "--record" in sys.argv:save("performance",rec)
    print(rec["summary"])
