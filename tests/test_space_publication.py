"""Full-candidate recheck and exclusive publication with competing writers."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
import tempfile
from pathlib import Path
from test_build_space import OUT,ROOT,STAGE,FILES,TOOL,packed,key,request,digest,execute,rejected,revision,ok

def scopes(work):
    # An otherwise type-correct substitution into an earlier statement must
    # fail when rechecking the complete candidate, even if the first edit fits.
    body="""1 function main
1-1 output list<integer>
1-2 const a value:3
1-3 const b value:4
1-4 const x value:a+b
1-5 const later value:8
1-6 return [a,x,b]
2 function f
2-1 output integer
2-2 const b value:64
2-3 return b
"""
    base=packed(work,"late",body)
    rev=revision(base)
    before=digest(base)
    a,b,x,other=[key(v,"late") for v in ("1-2","1-3","1-4","1-6")]
    errors={}
    for p in ("1-4","1-5","2-2"):
        candidate=work/("rejected-"+p+".ons")
        change=[other,"0",a,"int","999",x,"1",b,"ref",key(p,"late")]
        for cmd in ("edit-reads","verify-reads"):
            message=rejected("E_ID",TOOL,cmd,base,rev,candidate,*change)
            assert x in message and not candidate.exists()
        errors[p]="E_ID"
    dest=work/"valid.ons"
    req=[other,"0",a,"int","999",x,"1",b,"ref",a]
    ok(TOOL,"edit-reads",base,rev,dest,*req)
    proof=json.loads(ok(TOOL,"verify-reads",base,rev,dest,*req,"--stats"))
    assert proof["candidateWordReads"]==2 and proof["candidateWordReuses"]==9
    assert before==digest(base)
    img=work/"later.obc"
    ok(TOOL,"build",dest,img)
    assert json.loads(ok(TOOL,"run",img))==[999,6,4]
    return {"rejected":errors,"proof":proof}

def competing(work):
    src=OUT/"세경기.ons"
    before=digest(src)
    rev=revision(src)
    def check(n,label):
        dst=work/(label+".ons")
        commands=[request() for _ in range(n)]
        if label=="different":
            for i,c in enumerate(commands): c[4]=str(70+i)
        gate=Barrier(n)
        def publish(args):
            gate.wait(timeout=60)
            return execute(TOOL,"edit-reads",src,rev,dst,*args)
        with ThreadPoolExecutor(max_workers=n) as pool: results=list(pool.map(publish,commands))
        winners=[i for i,p in enumerate(results) if p.returncode==0]
        assert len(winners)==(n if label=="same" else 1)
        for i,r in enumerate(results):
            if i in winners: assert r.stdout.decode().strip()==revision(dst) and not r.stderr
            else: assert not r.stdout and b"E_CONFLICT" in r.stderr
        receipt=json.loads(ok(TOOL,"verify-reads",src,rev,dst,*commands[winners[0]]))
        assert receipt["revision"]==revision(dst) and receipt["count"]==2
        assert not list(work.glob(label+".ons.omnis-*"))
        return {"writers":n,"acknowledged":len(winners),"conflicts":n-len(winners),
                "revision":revision(dst),"chosen":commands[winners[0]][4]}
    result={label:check(4,label) for label in ("same","different")}
    assert before==digest(src)
    return result

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        data={"toolSha256":{n:digest(STAGE/n) for n in FILES},"scope":scopes(work),"races":competing(work)}
        (OUT/"publication.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS full recheck",data["scope"]["rejected"],data["races"])
