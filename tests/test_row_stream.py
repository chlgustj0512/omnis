"""Independent CSV/TSV checks, typed Omnis reducers and end-to-end VM failure cases."""
from pathlib import Path
from hashlib import sha256
import csv, io, json, os, random, subprocess, tempfile
from source_fixture import pin
from test_standalone_build import ROOT,STAGE,FILES,digest,single_process
from test_files import fn

OUT=ROOT/"output/row-stream-0.23"
SOURCES=ROOT/"src/tools"
SEED=ROOT/"build/omnis.exe";TOOL=STAGE/FILES[0];STRESS=ROOT/"build/omnis-gc-stress.exe"
PROBE=ROOT/"build/omnis-file-probe.exe"
LIB=SOURCES/"조건찾기.omni"; APP=SOURCES/"표누적.omni"; EXAMPLE=SOURCES/"주문현황.csv"
PROGRAM=OUT/"표처리.obc";PACKAGE=OUT/"표처리.ons"
SEARCH=("검색시작","검색누적","검색완료")
COUNT=("집계시작","집계누적","집계완료")
READ=("begin","reduce","finish")
def wire(obj):return json.dumps(obj,separators=(",",":"),ensure_ascii=False)
def save(name,obj):(OUT/(name+".json")).write_bytes((json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode())
def get(name):return json.loads((OUT/(name+".json")).read_bytes())
def run(*args,code=0,error=None):
    p=subprocess.run(args,capture_output=True,timeout=100,env={**os.environ,"PATH":""})
    assert p.returncode==code,(args[:9],p.returncode,p.stderr[:550],p.stdout[:240])
    if error:assert error.encode() in p.stderr and not p.stdout,(args,error,p.stderr,p.stdout[:200])
    else:assert not p.stderr,p.stderr
    return p.stdout

def cmd(exe,image,calls,path,*args):
    return [exe,"fold-rows",image,*calls,"--read-file",path,*args]

def table(data,sep=",",line="\r\n",end=True,bom=False):
    buf=io.StringIO(newline="")
    out=csv.writer(buf,delimiter=sep,lineterminator=line)
    out.writerows(data)
    txt=buf.getvalue()
    if not end:txt=txt[:-len(line)]
    raw=txt.encode()
    if bom:raw=b"\xef\xbb\xbf"+raw
    return raw
def terms(pairs):
    return "["+",".join("일치(열:"+wire(k)+",내용:"+wire(v)+")" for k,v in pairs)+"]"
def groups(requests):
    return "["+",".join("정확히(개수:"+str(n)+",조건들:"+terms(t)+")" for n,t in requests)+"]"
def report(exe,image,calls,path,*args,code=0):
    data=json.loads(run(*cmd(exe,image,calls,path,*args),code=code))
    assert data["format"]=="omnis-fold-rows/1"
    if data["root"]["tag"]=="ok":
        assert data["phase"]=="finish" and data["bytesConsumed"]==path.stat().st_size
    return data

def val(d):
    p=d["root"]["payload"]
    if "list" in p:return [int(k["value"]) for k in p["list"]]
    if p["type"]=="integer":return int(p["value"])
    return p["value"]

def bundle(w,write=False):
    src=[]
    for j,f in enumerate((LIB,APP)):
        x=w/f.name
        x.write_bytes(pin(f.read_text(encoding="utf8"),"omnis-row-stream-1",j,not j).encode())
        src.append(x)
    pkg=w/PACKAGE.name;bin=w/PROGRAM.name
    run(TOOL,"pack",pkg,*src)
    run(TOOL,"build",pkg,bin)
    # Same package, bytecode and entry on pre-existing compilers (new CLI not required).
    for j,exe in enumerate((SEED,OUT/"previous/standalone"/TOOL.name,OUT/"previous"/SEED.name)):
        y=w/f"test{j}.obc"
        run(exe,"build",pkg,y)
        assert y.read_bytes()==bin.read_bytes()
    if write:
        for src,dst in [(pkg,PACKAGE),(bin,PROGRAM)]:dst.write_bytes(src.read_bytes())
    assert digest(pkg)==digest(PACKAGE) and digest(bin)==digest(PROGRAM)
    assert PROGRAM.name!="generator.obc"
    return dict(revision=json.loads(pkg.read_bytes())["revision"],image=digest(bin),package=digest(pkg))

def parsed(data):
    reader=csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
    return list(reader)
def programs(w):
    actual=parsed(EXAMPLE.read_bytes())
    assert len(actual)==7 and actual[2][-1]=="두 줄에 걸친\n주문 메모"
    a=[("상품","차")];b=[("주문","추가")]
    tasks=[("count",COUNT,terms(a),3),("search",SEARCH,groups([(2,a+b)]),[2,5]),
        ("over",SEARCH,groups([(1,a+b)]),"E_QUERY_MANY"),("few",SEARCH,groups([(3,a+b)]),"E_QUERY_FEW"),
        ("zero",COUNT,terms([("상품","없음")]),0),
        ("line",SEARCH,groups([(1,[("메모",actual[2][-1])])]),[2]),
        ("blank",SEARCH,groups([(1,[("메모","")])]),[4]),
        ("two",SEARCH,groups([(1,[("상품","물")]),(2,a+b)]),[2,3,5]),
        ("overlap",SEARCH,groups([(3,a),(3,b)]),"E_QUERY_OVERLAP"),
        ("same",COUNT,terms(a+a),"E_QUERY_REPEAT"),
        ("unknown",COUNT,terms([("다른열","차")]),"E_QUERY_COLUMN"),
        ("empty",SEARCH,"[]","E_QUERY_EMPTY")]
    results={}
    for name,callbacks,request,want in tasks:
        answers=[]
        for exe,image in [(TOOL,PROGRAM),(SEED,PROGRAM),(SEED,PACKAGE),(STRESS,PROGRAM)]:
            rec=report(exe,image,callbacks,EXAMPLE,"--arg",request)
            assert val(rec)==want and rec["root"]["tag"]==("err" if type(want) is str else "ok"),(name,rec)
            answers.append(rec)
        assert all(x==answers[0] for x in answers)
        rec=report(TOOL,PROGRAM,callbacks,EXAMPLE,"--arg",request,"--require-ok",code=int(type(want) is str))
        assert rec==answers[0];results[name]=rec
    single_process(cmd(TOOL,PROGRAM,COUNT,EXAMPLE,"--arg",terms(a)),w)
    return results

def collect_source():
    col="list<text>";rows="list<list<text>>";result="result<"+rows+",text>"
    return (fn(1,"begin",[("header",col)],result,["return ok([header])"])+
            fn(2,"reduce",[("saved",rows),("row",col)],result,["return ok(list.append(saved,row))"])+
            fn(3,"finish",[("saved",rows)],result,["return ok(saved)"]))

def compare_random(w):
    src=w/"collect.omni";src.write_bytes(collect_source().encode())
    image=w/"collect.obc";run(TOOL,"build",src,image)
    inputs=w/"sample.txt";seed=random.Random(751241)
    symbols=["","한","한","🙂","中","no","N/A",'0',' ',",","\t",'\n','"',"\r\n","a,b","한\n글","🍵","-\\"]
    rows=[]
    for i in range(52):
        sep="\t" if i%2 else ","
        n=seed.randint(2,6);data=[[f"col{j}" for j in range(n)]]
        for _ in range(seed.randrange(1,12)):
            data.append(["".join(seed.choices(symbols,k=seed.randrange(0,6))) for _ in range(n)])
        raw=table(data,sep,"\n" if i&2 else "\r\n",bool(i&4),bool(i&8))
        reference=list(csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),delimiter=sep,strict=True))
        assert reference==data
        inputs.write_bytes(raw)
        opts=["--tsv"] if sep=="\t" else []
        got=report(TOOL,image,READ,inputs,*opts)
        assert got["rows"]==len(data)-1 and got["columns"]==n
        restored=[[v["value"] for v in item["list"]] for item in got["root"]["payload"]["list"]]
        assert restored==data
        if i<8:
            for exe,pg in [(STRESS,image),(SEED,src)]:assert report(exe,pg,READ,inputs,*opts)==got
        j=seed.randrange(n);target=seed.choice(data[1:])[j]
        matches=[k for k,row in enumerate(data[1:],1) if row[j]==target]
        params=[(data[0][j],target)]
        query=groups([(len(matches),params)])
        q=report(TOOL,PROGRAM,SEARCH,inputs,*opts,"--arg",query)
        assert val(q)==matches,(q,matches)
        count=report(TOOL,PROGRAM,COUNT,inputs,*opts,"--arg",terms(params))
        assert val(count)==len(matches)
        # Same Omnis search using the old materialized table convention.
        old=run(OUT/"previous/standalone"/TOOL.name,"run",PROGRAM,"--arg",wire(data[0]),"--arg",wire(data[1:]),"--arg",query)
        assert old.decode().strip()=="성공("+str(matches)+")"
        rows.append(dict(input=sha256(raw).hexdigest(),size=len(raw),tsv=bool(opts),rows=got["rows"],
                         field=j,matched=matches,table=sha256(wire(restored).encode()).hexdigest()))
    return rows

def check_edges(w):
    f=w/"data.csv";allcases={}
    def bad(name,raw,reason,*opts):
        f.write_bytes(raw)
        data=cmd(TOOL,PROGRAM,COUNT,f,"--arg",terms([("a","v")]),*opts)
        run(*data,code=2,error=reason)
        allcases[name]=reason
    for name,case,reason in [
        ("empty",b"","HEADER"),("bom",b"\xef\xbb\xbf","HEADER"),
        ("nul",b"a\nx\0","NUL"),("quotedNul",b'a\n"\0"',"NUL"),("cutText",b"a\n\xe2\x83","UTF8"),
        ("invalid",b"a\n\xff\n","UTF8"),("overlong",b"a\n\xc0\x81\n","UTF8"),
        ("surrogate",b"a\n\xed\xa0\x80\n","UTF8"),("prefix",b"\xef\xbb","UTF8"),
        ("open",b'a\n"ab\n',"QUOTE"),("inner",b'a\na"b',"QUOTE"),
        ("after",b'a\n"x"  ',"QUOTE"),("cr",b"a\nv\r","NEWLINE"),("crMid",b"a\rv","NEWLINE"),
        ("more",b"a\nv,z\n","WIDTH"),("less",b"a,b\nv","WIDTH"),
        ("columns",b"a,"*4096+b"b\n","COLUMNS"),
        ("late",b"a\nv\n"+b"w\n"*6500+b"\xf8\n","UTF8"),
        ("limit",b"a\n"+b"v"*(1024*1024+1),"SIZE")]:
        bad(name,case,"E_ROWS_"+reason)
    bad("local",b'a\n"v"\n',"E_ROWS_SIZE","--row-bytes","2")
    for j,args in enumerate([["--row-bytes","0"],["--row-bytes","1048577"],["--tsv","--tsv"],
                         ["--row-bytes","1","--row-bytes","2"],["--row-bytes","-3"],["--read-file","x"]]):
        bad("flags"+str(j),b"a\nv\n","E_ARGUMENT",*args)
    for data in [b'a\n"v"\r\n',b"a\nv\n",b"\xef\xbb\xbfa\nv",b'a\n"v"',b"\xef\xbb\xbfa\r\nv\r\n"]:
        f.write_bytes(data)
        assert val(report(TOOL,PROGRAM,COUNT,f,"--arg",terms([("a","v")]),"--row-bytes","3"))==1
    q=groups([(1,[("a","v")])])
    for label,ending in (("lateDuplicate",b"v"),("lateWrongWidth",b"v,r"),("lateQuote",b'"bad'),("lateUtf8",b"\xf0\x90")):
        data=b"a\nv\n"+b"n\n"*10009+ending
        f.write_bytes(data)
        args=cmd(TOOL,PROGRAM,SEARCH,f,"--arg",q,"--require-ok")
        if label=="lateDuplicate":
            r=json.loads(run(*args,code=1))
            assert val(r)=="E_QUERY_MANY" and r["rows"]==10011 and r["bytesConsumed"]==len(data)
            allcases[label]=r
        else:
            code={"lateWrongWidth":"E_ROWS_WIDTH","lateQuote":"E_ROWS_QUOTE","lateUtf8":"E_ROWS_UTF8"}[label]
            run(*args,code=2,error=code)
            allcases[label]=code
    for header in ("a,a","a,"):
        f.write_bytes((header+"\n").encode())
        rec=report(TOOL,PROGRAM,COUNT,f,"--arg",terms([("a","v")]))
        assert rec["phase"]=="start" and val(rec)=="E_QUERY_HEADER"
    f.write_bytes(b"a\n")
    assert val(report(TOOL,PROGRAM,COUNT,f,"--arg",terms([("a","v")])))==0
    for v in ("Ｚ","", "가","가","x,y","\r\n",'"',"a\tb","😀","v"*1048576):
        f.write_bytes(table([["a"],[v]],end=False))
        want=v if len(v)<1024 else "z"
        r=report(TOOL,PROGRAM,COUNT,f,"--arg",terms([("a",want)]))
        assert val(r)==int(v==want)
    # Each significant byte of each token straddles the 4096-byte boundary.
    boundary=0
    for v in ["가","🌸",'""',"\r\n",",",'"차"']:
        for delta in range(len(v.encode())+3):
            padding="x"*(4096-len(b"a,b\r\n")-delta-1)
            text=table([["a","b"],[padding,v],["끝",v]])
            f.write_bytes(text)
            r=report(TOOL,PROGRAM,COUNT,f,"--arg",terms([("b",v)]))
            assert val(r)==2 and r["rows"]==2 and r["reads"]>=2,(v,delta,r)
            boundary+=1
    return dict(refused=allcases,boundaries=boundary)

BASIC="""1 function begin
1-1 input header type:list<text>
1-2 output result<integer,text>
1-3 return ok(0)
2 function reduce
2-1 input prev type:integer
2-2 input row type:list<text>
2-3 output result<integer,text>
2-4 return ok(prev+1)
3 function finish
3-1 input prev type:integer
3-2 output result<integer,text>
3-3 return ok(prev)
"""

def contracts(w):
    f=w/"records.csv";f.write_bytes(b"a,b\n1,2\n3,4\n")
    answers={}
    # A separate reducer uses no search logic and accepts typed starting arguments.
    custom=BASIC.replace("1-2 output","1-2 input scale type:integer\n1-3 input factor type:integer\n1-4 output").replace("1-3 return ok(0)","1-5 return ok(scale*factor)")
    pure=BASIC.replace("ok(prev+1)","runHelper(prev)") + (
        "4 function runHelper\n4-1 input n type:integer\n4-2 output result<integer,text>\n"
        "4-3 match value:task.start(worker())\n4-3-1 case pattern:err(why)\n4-3-1-1 return err(\"start\")\n"
        "4-3-2 case pattern:ok(handle)\n4-3-2-1 match value:task.wait(handle)\n"
        "4-3-2-1-1 case pattern:ok(value)\n4-3-2-1-1-1 return ok(value)\n"
        "4-3-2-1-2 case pattern:err(reason)\n4-3-2-1-2-1 return err(\"wait\")\n"
        "5 function worker\n5-1 output result<integer,text>\n5-2 return ok(1)\n")
    cases=[
      ("simple",BASIC,[],2),("args",custom,["--arg","9","--arg","7"],65),
      ("missing",custom,["--arg","7"],"E_FOLD_TYPE"),
      ("wrong",custom,["--arg","true","--arg","9"],"E_TYPE"),
      ("code",custom,["--arg","begin([])","--arg","3"],"E_ENTRY_DATA"),
      ("controls",pure,[],"E_FOLD_EFFECT"),
      ("badRow",BASIC.replace("row type:list<text>","row type:integer"),[],"E_FOLD_TYPE"),
      ("badHeader",BASIC.replace("header type:list<text>","header type:text"),[],"E_FOLD_TYPE"),
      ("badEnd",BASIC.replace("3-2 output result<integer,text>","3-2 output result<integer,integer>"),[],"E_FOLD_TYPE"),
      ("fuel",BASIC.replace("2-4 return ok(prev+1)","2-4 loop mode:times count:2000000\n2-4-1 const n value:1\n2-5 return ok(prev)"),[],"E_RESOURCE")]
    for name,source,args,want in cases:
        src=w/(name+".omni");src.write_bytes(source.encode())
        b=w/(name+".obc");run(TOOL,"build",src,b)
        for exe,image in [(TOOL,b),(SEED,src)]:
            params=cmd(exe,image,READ,f,*args)
            if type(want) is str:run(*params,error=want,code=3 if want=="E_RESOURCE" else 2)
            else:assert val(json.loads(run(*params)))==want
        answers[name]=want
    for phase,piece in [("start","ok(0)"),("step","ok(prev+1)"),("finish","ok(prev)")]:
        src=w/(phase+".omni");src.write_bytes(BASIC.replace(piece,'err("stop")').encode())
        b=w/(phase+".obc");run(TOOL,"build",src,b)
        r=report(TOOL,b,READ,f,"--require-ok",code=1)
        assert r["phase"]==phase and val(r)=="stop" and r["rows"]=={"start":0,"step":1,"finish":2}[phase]
        answers[phase]=r
    for typ,expr,want in [("option<integer>","none","none"),("observation<integer>",'unknown_value("not observed")',"unknown_value")]:
        src=w/(want+".omni");src.write_bytes(BASIC.replace("3-2 output result<integer,text>",f"3-2 output result<{typ},text>").replace("3-3 return ok(prev)",f"3-3 return ok({expr})").encode())
        b=w/(want+".obc");run(TOOL,"build",src,b)
        r=report(TOOL,b,READ,f)
        assert r["root"]["tag"]=="ok" and r["root"]["payload"]["tag"]==want
        answers[want]=r
    bad=w/"corrupt.obc";bad.write_bytes(PROGRAM.read_bytes()[:-1])
    run(*cmd(TOOL,bad,READ,f),code=2,error="E_OBC")
    run(*cmd(TOOL,PACKAGE,READ,f),code=2,error="E_ARGUMENT")
    run(*cmd(TOOL,PROGRAM,COUNT,w/"missing.csv","--arg","[]"),code=2,error="E_FILE_GRANT")
    return answers

def host_checks(w):
    f=w/"host.csv";data=table([["이름","기타"],["가","여러\r\n줄"]]+[["차","문자,🍵"]]*400,end=False,bom=True)
    f.write_bytes(data);resp={}
    query=["--arg",terms([("이름","차")])]
    def probe(mode):
        return [PROBE,mode,*cmd(TOOL,PROGRAM,COUNT,f,*query)[1:]]
    for mode,error in [("real",None),("short-chunks",None),("single-byte",None),("early-end","E_FILE_READ"),
                       ("read-second","E_FILE_READ"),("row-cancel","E_ROWS_CANCELLED"),("close","E_FILE_GRANT_CLOSE")]:
        p=subprocess.run(probe(mode),capture_output=True,timeout=60)
        assert p.returncode==(2 if error else 0),(mode,p.returncode,p.stderr[:500])
        audit=json.loads(p.stderr.splitlines()[-1])
        assert audit["acquired"]==1 and audit["remaining"]==int(mode=="close") and audit["closed"]==int(mode!="close")
        if error:assert error.encode() in p.stderr and not p.stdout
        else:
            payload=json.loads(p.stdout)
            size={"real":4096,"short-chunks":7,"single-byte":1}[mode]
            assert val(payload)==400 and payload["rows"]==401 and payload["bytesConsumed"]==len(data)
            assert payload["reads"]==audit["reads"]==(len(data)+size-1)//size
        resp[mode]=dict(kernel=audit,error=error)
    with subprocess.Popen(probe("barrier"),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        assert p.stderr.readline().strip()==b"FOLD-READY"
        try:
            try:
                with f.open("r+b"):pass
            except PermissionError:pass
            else:raise AssertionError("opened concurrent writer")
        finally:out,err=p.communicate(b"1\n",timeout=60)
        assert p.returncode==0 and val(json.loads(out))==400 and json.loads(err)["closed"]==1
    with f.open("r+b"):
        run(*cmd(TOOL,PROGRAM,COUNT,f,*query),code=2,error="E_FILE_GRANT")
    assert f.read_bytes()==data
    resp["sharing"]=dict(writerDuringRead=False,readerDuringWrite=False,afterClose=True)
    return resp

def check(w,write=False):
    res=dict(tools={p:digest(STAGE/p) for p in FILES},package=bundle(w,write))
    for test in (programs,compare_random,check_edges,contracts,host_checks):
        res[test.__name__]=test(w)
        print("PASS",test.__name__,len(res[test.__name__]),flush=True)
    return res

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data=check(Path(d),True)
    save("rows",data)
