"""Generate all 36 offline responses by running the released Omnis program."""
from test_row_stream import (ROOT,OUT,PROGRAM,TOOL,EXAMPLE,SEARCH,COUNT,get,save,json,report,
                             parsed,terms,groups,wire,val,digest)
from itertools import product

PAGE=OUT/"OMNIS_표읽기.html"
TEMPLATE=ROOT/"tests/row_stream.html"
def collect():
    data=parsed(EXAMPLE.read_bytes());rows=data[1:];out=[]
    for item,order,n in product(["차","우유","물"],["추가","기본","전체"],[2,1,3,0]):
        opts=[("상품",item)]
        if order!="전체":opts.append(("주문",order))
        match=[j for j,r in enumerate(rows,1) if r[1]==item and (order=="전체" or r[0]==order)]
        arg=groups([(n,opts)]) if n else terms(opts)
        res=report(TOOL,PROGRAM,SEARCH if n else COUNT,EXAMPLE,"--arg",arg)
        expected=len(match) if not n else match if n==len(match) else "E_QUERY_MANY" if n<len(match) else "E_QUERY_FEW"
        assert val(res)==expected
        assert res["rows"]==(match[n] if n and n<len(match) else len(rows))
        cli="./표찾기.ps1 -열 "+",".join(k for k,v in opts)+" -값 "+",".join(v for k,v in opts)
        if n:cli+=" -개수 "+str(n)
        out.append(dict(item=item,order=order,n=n,command=cli,value=expected,raw=res))
    return dict(header=data[0],rows=rows,cases=out,source=digest(EXAMPLE),program=digest(PROGRAM))

def render(d):
    p=get("performance")
    data=dict(d,perf=p["summary"],sizes=p["fixtures"],late=p["late"])
    return TEMPLATE.read_text(encoding="utf8").replace("/*RESULTS*/",wire(data).replace("<",r"\u003c")).encode()
if __name__=="__main__":
    data=collect();save("examples",data);PAGE.write_bytes(render(data));print(len(data["cases"]),digest(PAGE))
