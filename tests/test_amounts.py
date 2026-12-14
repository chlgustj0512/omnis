"""Compare exact sums with Python Fraction, including Unicode keys and abort semantics."""
from test_number_reader import (ROOT,OUT,PROGRAM,PACKAGE,NUM,CALLS,TOOL,SEED,STRESS,EXAMPLE,cmd,check_table,
     args,table,compute,report,run,save,get,digest,Path,tempfile,json,Random,sha256,product,wire)
from test_row_stream import parsed
import sys

def run_sum(path,*,opts=None,tool=TOOL,image=PROGRAM,tsv=False,error=False):
    options=args(**(opts or {}))
    if tsv:options.append("--tsv")
    return report(tool,image,CALLS,path,*options,"--require-ok",code=int(error))

def named_types(receipt):
    # Source packages return stable record IDs. Resolve each one from this exact revision.
    records={n["id"]:n["attributes"]["name"] for n in json.loads(PACKAGE.read_bytes())["nodes"] if n["kind"]=="record"}
    def typename(t):
        if isinstance(t,str):return t
        if t[0]=="record":return records[t[1]]
        return t[0]+"<"+",".join(map(typename,t[1:]))+">"
    def convert(x):
        if isinstance(x,list):return list(map(convert,x))
        if isinstance(x,dict):return {k:typename(v) if k=="type" else convert(v) for k,v in x.items()}
        return x
    return convert(receipt)

def example():
    source=parsed(EXAMPLE.read_bytes())
    results=[]
    for status,key,qty in product(("확정","보류","취소",None),("상품",None,"상태","주문번호"),("수량",None)):
        opts=dict(key=key,qty=qty,where=[] if status is None else [("상태",status)])
        res=run_sum(EXAMPLE,opts=opts)
        expected=compute(source,**opts)
        assert check_table(res)==expected
        if len(results)<3:
            for exe,image in [(SEED,PROGRAM),(SEED,PACKAGE),(STRESS,PROGRAM)]:
                assert named_types(run_sum(EXAMPLE,opts=opts,tool=exe,image=image))==res
        results.append(dict(status=status,key=key,qty=qty,result=expected,reply=res))
    return dict(source=source,example=digest(EXAMPLE),program=digest(PROGRAM),choices=results)

def random_groups(w):
    rng=Random(464013)
    keys=["a","01","1","","가","가","a,b","1/2","0","차\n한 잔",'그는 "네"라고 했다',"🍵","\t","A"," "]
    out=[]
    for i in range(52):
        hdr=rng.sample(["상품","수량","단가","상태","배송"],5)
        data=[hdr];n=rng.randint(0,120)
        for _ in range(n):
            v=rng.randint(-1000000,1000000)
            amount=rng.choice([str(v),f"{v}.{rng.randrange(1000):03}",f"{v}e{rng.randint(-5,3):+}",
                               f"{v}/{rng.randint(1,30)}","9007199254740993","0","1/3"])
            row=dict(상품=rng.choice(keys),수량=str(rng.randrange(-5,12)),단가=amount,
                     상태=rng.choice(["확정","대기","취소"]),배송=rng.choice(["서울","기타"]))
            data.append([row[x] for x in hdr])
        where=[("상태","확정"),("배송","서울")][:i%3]
        opts=dict(where=where,key=rng.choice(["상품","상태",None]),qty=rng.choice(["수량",None]))
        tsv=bool(i%2)
        raw=table(data,sep="\t" if tsv else ",",line="\n" if i%3 else "\r\n",end=bool(i%4),bom=bool(i%5))
        path=w/"다른표.txt";path.write_bytes(raw)
        result=run_sum(path,opts=opts,tsv=tsv)
        want=compute(data,**opts)
        assert check_table(result)==want,(i,want,check_table(result))
        if i<6:assert run_sum(path,opts=opts,tsv=tsv,tool=STRESS)==result
        out.append(dict(table=sha256(raw).hexdigest(),tsv=tsv,expected=want))
    return out

def edge_cases(w):
    head=["상품","단가","수량","상태"];valid=["물","0","1","확정"]
    f=w/"검토금액.csv";checks={}
    def test(name,data,opts=None,err=None,n=0,column=""):
        f.write_bytes(table(data));prior=digest(f)
        observed=run_sum(f,opts=opts,error=bool(err))
        assert digest(f)==prior
        expected=dict(code=err,row=n,field=column) if err else compute(data,**(opts or {}))
        assert check_table(observed)==expected,(name,expected,observed)
        if err:assert observed["phase"]==("step" if n else "start")
        if len(data)<10:assert run_sum(f,tool=STRESS,opts=opts,error=bool(err))==observed
        checks[name]=dict(expected=expected,sha256=prior)
    test("header",[head])
    test("zero",[head,valid])
    test("cancelToZero",[head,["x","1/10","2",""],["y","-0.2","1",""]])
    test("fraction",[head,["a","1/6","1",""],["a","1/3","1",""]])
    test("typedZero",[head,["010","-0","-200",""],["10","0","0",""]])
    test("someBlankGroup",[head,["","1","2",""],["","3","2",""]])
    test("largeInteger",[head,["x","9"*201,"3",""],["x","-1","2",""]])
    test("filtered",[head,valid,["水","1/0","1.2","대기"]],dict(where=[("상태","확정")]))
    test("emptyResult",[head,valid],dict(where=[("상태","취소")]))
    test("duplicate",[head,valid],dict(where=[("상태","확정")]*2),"E_QUERY_REPEAT")
    for col in ["key","qty","amount"]:
        test("unknown-"+col,[head,valid],{col:"잘못된열"},"E_QUERY_COLUMN",0,"잘못된열")
    for bad in (0,257):test("budget"+str(bad),[head],dict(limit=bad),"E_SUM_LIMIT")
    test("duplicateHeader",[["상품","상품","단가","수량"]],err="E_QUERY_HEADER")
    test("blankHeader",[["상품","","단가","수량"]],err="E_QUERY_HEADER")
    for j,(unit,qty,err,column) in enumerate([
          ("","0","E_NUM_EMPTY","단가"),("0","","E_NUM_EMPTY","수량"),("1","1.5","E_NUM_SYNTAX","수량"),
          ("1","1/1","E_NUM_SYNTAX","수량"),("하나","1","E_NUM_SYNTAX","단가"),("1/0","0","E_ZERO_DIVIDE","단가"),
          ("1","1e1","E_NUM_SYNTAX","수량"),("1e9999","1","E_NUM_LIMIT","단가"),
          ("1","0"*4097,"E_NUM_LIMIT","수량"),("주함수()","1","E_NUM_SYNTAX","단가")]):
        test("invalid"+str(j),[head,valid,["물",unit,qty,"확정"]],None,err,2,column)
    groups=[[str(i),"1","1",""] for i in range(257)]
    test("maxGroups",[head,*groups[:-1]])
    test("tooMany",[head,*groups],err="E_SUM_GROUPS",n=257)
    test("firstDistinct",[head,valid,valid,groups[0]],dict(limit=1),"E_SUM_GROUPS",3)
    # Both cells fit individually. The retained key bytes cross the aggregate bound.
    test("tooManyKeyBytes",[head,["가"*200000,"1","1",""],["나"*200000,"1","1",""]],err="E_SUM_KEYS",n=2)
    test("lastInvalid",[head]+[valid]*401+[["물","1.","0","확정"]],err="E_NUM_SYNTAX",n=402,column="단가")
    for label,body,code in [
        ("invalidTail",table([head,valid])+b"\xfe","E_ROWS_UTF8"),
        ("width",table([head,valid])+b"x,y","E_ROWS_WIDTH"),
        ("magnitude",table([head,["v","9"*4096,"9",""]]),"E_RESOURCE")]:
        f.write_bytes(body)
        run(*cmd(TOOL,PROGRAM,CALLS,f,*args(),"--require-ok"),code=3 if code=="E_RESOURCE" else 2,error=code)
        checks[label]=dict(sha256=digest(f),code=code)
    return checks

def verify(w):
    result=example()
    print("PASS example",len(result["choices"]),flush=True)
    result["compared"]=random_groups(w)
    print("PASS Fraction",len(result["compared"]),flush=True)
    result["edges"]=edge_cases(w)
    print("PASS edges",len(result["edges"]),flush=True)
    return result

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        result=verify(Path(temp))
    if "--record" in sys.argv:save("amounts",result)
    assert result==get("amounts")
