"""Check the direct source command against saved output and explicit contracts."""
from test_portable import (ROOT,EXE,OUT,STAGE,FILES,Path,tempfile,checked,execute,native_run,copy_exe,
                           get,save,digest,sys,json,sha256,re)
from test_files import fn
from source_fixture import pin
from collections import Counter

def compare(w):
    exe=copy_exe(w);result={};calls={}
    baseline=get("corpus")["observations"]
    for i,(path,meta) in enumerate(baseline["byteIdentical"].items()):
        f=ROOT/path;image=w/(str(i)+".obc")
        checked(exe,"build",f,image)
        assert digest(image)==meta["sha256"]
        opts=[]
        for j in range(3):
            old=execute(STAGE/FILES[0],"run",image,*opts,cwd=w)
            live=execute(exe,"go",f,*opts,cwd=exe.parent)
            assert (old.returncode,old.stdout)==(live.returncode,live.stdout),(path,old,live)
            if not old.returncode:
                assert not old.stderr and not live.stderr
                reply=["ok",sha256(old.stdout).hexdigest()]
                break
            def error(p):
                s=re.search(rb":\d+ \[.*",p.stderr)
                assert s,(path,p.stderr)
                return s.group().decode().rstrip()
            assert error(old)==error(live),(path,old.stderr,live.stderr)
            reply=[re.search(rb"\bE_[A-Z_]+\b",old.stderr).group().decode(),error(live)]
            if reply[0]!="E_ENTRY" or j==2 or "/files/" not in path:break
            opts+=["--read-file",ROOT/"examples/files/인사.txt"]
        calls[path]=dict(contracts=j+1,grants=len(opts)//2,result=reply,source=digest(f))
    for name,typ,val,want in [
        ("big","integer","-"+"9"*80,"-"+"9"*80),
        ("rational","rational","-3/10","-3/10"),
        ("fixed","signed<8>","-128","-128"),
        ("bits","bits<4>","0b00_11","0b0011"),
        ("unknownBool","logic","논리.모름","모름"),
        ("bool","boolean","참(true)","참"),
        ("text","text",'"--read-file, 한글"',"--read-file, 한글"),
        ("empty","text",'""',""),
        ("lists","list<list<integer>>","[[1,2],[]]","[[1, 2], []]"),
        ("none","option<integer>","none","없음"),
        ("some","option<integer>","some(0)","있음(0)"),
        ("unknown","관측<정수>",'관측.미확인("경기 전")','미확인("경기 전")'),
        ("error","result<integer,text>",'err("종료")','실패("종료")'),
        ("array","array<integer,2>","배열<정수,2>.만들기(1,2)","배열[1, 2]"),
        ("cards","list<Card>","[Card(nums:[2,1/4]),Card(nums:[])]",
         "[Card(nums: [2, 1/4], note: 없음), Card(nums: [], note: 없음)]")]:
        src=w/(name+".omni")
        record="1 record Card\n1-1 field nums type:list<rational>\n1-2 field note type:option<text>\n"
        code=(record if name=="cards" else "")+fn(2,"main",[("v",typ)],typ,["return v"])
        src.write_bytes(code.encode())
        # Test canonical packages with explicit stable IDs as well as plain source.
        marked=w/(name+"-nodes.omni")
        marked.write_bytes(pin(code,"direct-"+name,0,True).encode())
        pkg=w/(name+".ons")
        checked(exe,"pack",pkg,marked)
        for item in [src,pkg]:
            dst=w/(item.name+".obc")
            checked(exe,"build",item,dst)
            pair=native_run(exe,item,dst,["--arg",val])
            assert pair==[0,want],(item,pair)
        result[name]=want
    assert list(exe.parent.iterdir())==[exe]
    return dict(binary=digest(exe),programs=calls,outcomes=dict(Counter(v["result"][0]for v in calls.values())),
                cases=sum(v["contracts"] for v in calls.values()),values=result,forms=2)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:result=compare(Path(folder))
    save("values",result)
    print("PASS",len(result["programs"]),result["cases"],result["outcomes"],len(result["values"]))
