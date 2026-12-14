"""A separate workflow: the editor provides one trusted verbatim spelling.
No hidden model fallback and no guessing a span in a general request.
"""
from test_signatures import EXE,BEFORE,ROOT,OUT,get,save,Path,checked,digest,json,sys,tempfile,shutil
from test_signature_queries import invoke,wire,key,Counts
from signature_cases import TASKS,EDIT
import re,subprocess
SRC=ROOT/"src/tools/고정검색.omni"
ADAPTER=ROOT/"src/tools/Find-OmnisLiteral.ps1"
HELPER=OUT/"literal.obc"
def adapter(folder,source,uid,text,failed=None):
    args=[shutil.which("pwsh"),"-NoLogo","-NoProfile","-NonInteractive","-File",folder/ADAPTER.name,
          "-Source",source,"-FunctionId",uid,"-Literal",text]
    r=subprocess.run(args,capture_output=True)
    if failed:
        assert r.returncode and failed in r.stderr.decode()and not r.stdout,(r.stdout,r.stderr)
        return failed
    assert not r.returncode and not r.stderr,(r.stdout,r.stderr)
    return json.loads(r.stdout)
def table(entries):
    return "["+",".join(f"비트자료(번호:{i},폭:{width})"for i,width in entries)+"]"
def direct(tool,literal,entries):
    args=["run",HELPER,"고정검색","--arg",wire(literal),"--arg",table(entries)]
    text=checked(tool,*args).stdout.decode().strip()
    return [args[0],HELPER.name,*args[2:]],text
def widths(menu):
    out=[]
    for idx,ty in menu["types"]:
        m=re.fullmatch(r"bits<([1-9][0-9]?)>",ty)
        if m:out.append((idx,int(m[1])))
    return out
def run(w):
    assert digest(OUT/ADAPTER.name)==digest(ADAPTER) and digest(EXE)==digest(OUT/"omnis.exe")
    count=Counts()
    for j,tool in enumerate([EXE,BEFORE]):
        p=w/f"helper{j}.obc";checked(tool,"build",SRC,p)
        assert digest(p)==digest(HELPER)
    cases=[]
    for i,(name,prompt,t,value,ins,goal)in enumerate(get("frozen")["questions"]):
        if ins or not re.fullmatch(r"0b[01]+|[0-9]+",value):continue
        # Deliberately selected fields from the literal part of the question.
        assert value in prompt
        p=TASKS/(name+".omni")
        info=get("questions")["fixtures"][name]["signatures"]
        menu=info["doc"];uid=menu["target"]
        assert invoke("layout",p,"--signatures",uid)==menu
        args,text=direct(EXE,value,widths(menu))
        assert text==f"성공({t})"
        find=["layout",p.name,"--find",uid,menu["session"],str(t),"[]",value]
        r=invoke("layout",p,*find[2:])
        assert r.get("pc",r.get("reason"))==goal
        if r.get("pc"):assert r["type"]==t and r["inputs"]==[]and r["value"]==value
        assert adapter(OUT,p,uid,value)==r
        journal=[info["args"],menu,args,text,find,r]
        cases.append(dict(index=i,literal=value,returned=r,transport=count(wire(journal))))
    checks=[]
    entries=[(j+5,j)for j in range(1,65)]
    for literal,ids,truth in [
        *(("0b"+"0"*(w-1)+"1",entries,f"성공({w+5})") for w in range(1,65)),
        ("0",[],"성공(1)"),("9"*100,[],"성공(1)"),
        *((s,[],'실패("E_LITERAL")')for s in ["","01","0B11","+4","-5"," 2","1.0","1/2","1e3","0b02","1_2","０"]),
        ("0b",[],'실패("E_WIDTH")'),("0b"+"0"*65,[],'실패("E_WIDTH")'),
        ("0b11",[(7,5)],'실패("E_WIDTH_UNAVAILABLE")'),
        ("0b11",[(7,2),(8,2)],'실패("E_AMBIGUOUS")'),
        *(("0b11",v,'실패("E_TYPES")')for v in [[(5,2)],[(6,0)],[(4096,2)],[(6,65)],[(7,2),(6,3)],[(6,2),(6,3)]])]:
        a,text=direct(EXE,literal,ids)
        assert text==truth,(literal,text,truth)
        checks.append(dict(input=key(wire(a)),result=text))
    p=TASKS/"채널.omni";uid=get("frozen")["programs"]["채널"]["uid"]
    guarded=[adapter(OUT,p,uid,token,err)for token,err in [
        ("0b111","E_WIDTH_UNAVAILABLE"),("0b1102","E_LITERAL"),("05","E_LITERAL"),("6+3","E_LITERAL")]]
    assert len(cases)==11 and [c["index"]for c in cases if c["literal"]=="0b11"]==[11]
    return dict(binary=digest(EXE),helper=digest(HELPER),source=digest(SRC),adapter=digest(ADAPTER),
                cases=cases,checks=checks,guarded=guarded,newModelCalls=0)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("literals",r);print("PASS",len(r["cases"]),len(r["checks"]),len(r["guarded"]))
