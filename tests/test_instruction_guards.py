"""Alternate checker images, invalid layouts and batch selection at actual boundaries."""
from test_instruction import EXE,ROOT,OUT,digest,checked,Path,tempfile,json,save,sys,base,trace
from test_instruction_links import SAMPLE
from decode_instructions import OPS
from random import Random
from collections import Counter
import re

def direct():
    def invoke(name,*args):
        return checked(EXE,"run",EXE.parent/"contracts.obc","명령배치::"+name,
                       *[x for v in args for x in ("--arg",v)]).stdout.decode().strip()
    table=invoke("기록순서")
    assert re.findall(r'operation: "([^"]+)"',table)==OPS
    def batch(n,rows):
        args=",".join(f'명령배치::호출후보(target:{j},queued:{"참" if q else "거짓"})'for j,q in rows)
        return invoke("다음호출",str(n),"["+args+"]")
    rnd=Random(2904);trials=[]
    for n in [1,2,13,97,1365]:
        for size in [0,1,2,7,32,63,64]:
            letters=[rnd.randint(1,n)for i in range(size)]
            before=set(rnd.sample(range(1,n+1),n//3))
            answer=batch(n,[(i,i in before)for i in letters])
            expected=[j+1 for j,i in enumerate(letters)if i not in before and letters.index(i)==j]
            assert answer.startswith("성공(") and json.loads(answer[3:-1])==expected
            trials.append(dict(n=n,size=size,kept=len(expected)))
    assert batch(64,[(i,False)for i in range(1,65)])=="성공("+str(list(range(1,65)))+")"
    for size,rows,code in [(0,[],"LIMIT"),(2,[(1,False)]*65,"LIMIT"),(2,[(0,True)],"TARGET"),
                          (2,[(3,False)],"TARGET"),(1,[(-1,False)],"TARGET")]:
        assert batch(size,rows)==f'실패("E_EDGE_{code}")'
    return dict(valid=len(trials)+1,refused=5,opcodes=len(OPS),batches=trials)

def faults(w):
    checker=(EXE.parent/"contracts.omni").read_text("utf8")
    src=w/"checker.omni"
    cases=[
      ("missing","    명령꼴(operation:\"return\",operands:[]),\n",""),
      ("name",'operation:"step"','operation:"typo"'),
      ("args","\"function\",\"args\"]","\"function\",\"args\",\"a\"]"),
      ("unset",'operation:"call",operands:["function","args"]','operation:"call",operands:["a","args"]'),
      ("order",'operation:"call",operands:["function","args"]','operation:"call",operands:["args","function"]'),
      ("shift",'operation:"field.get",operands:["a","b"]','operation:"field.get",operands:["b","a"]'),
      ("untrusted",'operation:"step",operands:[]','operation:"step",operands:["literal"]'),
      ("duplicate",'operation:"branch",operands:["a","b","c"]','operation:"branch",operands:["a","b","a"]'),
      ("unknown",'operation:"branch",operands:["a","b","c"]','operation:"branch",operands:["a","b","other"]'),
      ("wide",'operation:"branch",operands:["a","b","c"]','operation:"branch",operands:["a","b","c","b"]'),
      ("tail",'operation:"end",operands:[]','operation:"end",operands:["a"]'),
      ("lost","923-9 반환 성공(selected)","923-9 반환 성공([])"),
      ("excess","923-9 반환 성공(selected)","923-9 반환 성공(목록.추가(selected,1))"),
      ("wrong","목록.추가(selected,ordinal)","목록.추가(selected,0)"),
      ("already","923-8-3 조건 값:item.queued=거짓","923-8-3 조건 값:참"),
      ("refuse","923-9 반환 성공(selected)",'923-9 반환 실패("bad")')]
    faults={}
    for name,old,new in cases:
        assert checker.count(old)==1,(name,checker.count(old))
        src.write_bytes(checker.replace(old,new).encode())
        img=w/(name+".obc")
        checked(ROOT/"build/omnis.exe","build",src,img)
        dest=w/"rejected.obc"
        p=base.execute(EXE,"build",SAMPLE,dest,*trace.example()[1:],"--checker",img)
        assert p.returncode==2 and not p.stdout and not dest.exists()and not list(w.glob("*.omnis-*")),(name,p.stderr)
        err=re.search(rb"\bE_[A-Z_]+\b",p.stderr).group().decode()
        assert err in ("E_INSTRUCTION","E_LAYOUT","E_OBC"),(name,err)
        faults[name]=dict(code=err,image=digest(img))
    return faults
def run(w):return dict(binary=digest(EXE),invalid=faults(w),selection=direct())
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("edge-tests",r)
    print("PASS",len(r["invalid"]),r["selection"]["valid"])
