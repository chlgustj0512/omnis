"""Checks of signed-off compiler images, NOT just example loop speed."""
import transfer_release as rel
from test_build_transfer import *
from test_build_isolation import DEMO
from random import Random
from transfer_release import OUT
RULE=ROOT/"src/bootstrap/bind/반복전달.omni"
def swap(n):
    return BAD+entry(simple,["var a type:task<integer,text> value:propagate(task.start(bad()))",
               "var b type:task<integer,text> value:propagate(task.start(bad()))",
               f"loop mode:times count:{n}\n3-4-1 const temp value:a\n3-4-2 set target:a value:b\n3-4-3 set target:b value:temp",
               walk("a","3-5"),"return ok(1)"])

def rotate(n):
    return BAD+entry(simple,[start,"var a type:boolean value:true","var b type:boolean value:false",
               "var c type:boolean value:false",
               f"loop mode:times count:{n}\n3-6-1 const temp value:a\n3-6-2 set target:a value:b\n3-6-3 set target:b value:c\n3-6-4 set target:c value:temp",
               "조건 값:a\n3-7-1 참일때\n3-7-1-1 "+walk("x","3-7-1-1")+"\n3-7-2 거짓일때","return ok(1)"])

def oracle(links,n):
    state=list(range(1,len(links)+1))
    for _ in range(n):state=[state[k-1] if k<=len(links) else k for k in links]
    return state

def run_vectors(w,old):
    rand=Random(3161)
    vectors=[]
    for n in range(129):
        width=rand.randrange(1,12)
        links=[rand.randint(1,width+2) for _ in range(width)]
        vectors.append((links,n))
    vectors.extend((list(range(2,33))+[1],n) for n in (1,2,31,32,33,127,128))
    vectors.extend([([],0),([],128),([1,1,2,3,4,5],128),([1,4,2],8)])
    outcomes=[]
    for pos in range(0,len(vectors),20):
        bunch=vectors[pos:pos+20]
        items=",".join(f"전파(끝자리(links:{json.dumps(links)},rounds:{n}))" for links,n in bunch)
        code=RULE.read_text(encoding="utf8")+f"""
44 함수 시험 모듈:반복전달 범위:공개
44-1 출력 결과<목록<목록<정수>>,글자>
44-2 반환 성공([{items}])
"""
        p=w/f"vector{pos}.omni";p.write_bytes(code.encode())
        images=[]
        for j,tool in enumerate((EXE,old,TOOL,FRESH,STRESS)):
            b=w/f"v{pos}-{j}.obc";ok(tool,"build",p,b);images.append(digest(b))
            value=ok(tool,"run",b,"반복전달::시험").decode().strip()
            assert value.startswith("성공(") and value.endswith(")")
            result=json.loads(value[3:-1])
            assert result==[oracle(links,n) for links,n in bunch]
        assert len(set(images))==1
        outcomes.append(dict(source=digest(p),image=images[0],vectors=bunch,answers=result))
    failures={}
    for j,(places,num,err) in enumerate([([1],129,"RANGE"),([1],-1,"RANGE"),([0],3,"PLACE"),([-1],1,"PLACE")]):
        p=w/f"bad{j}.omni"
        code=RULE.read_text(encoding="utf8")+f"""
44 함수 시험 모듈:반복전달 범위:공개
44-1 출력 결과<목록<정수>,글자>
44-2 반환 끝자리(links:{places},rounds:{num})
"""
        p.write_bytes(code.encode())
        b=w/f"invalid-{j}.obc";ok(TOOL,"build",p,b)
        v=ok(TOOL,"run",b,"반복전달::시험").decode().strip()
        assert v.startswith("실패(") and "E_REPEAT_"+err in v
        failures[str(j)]=v
    return dict(source=digest(RULE),total=len(vectors),outcomes=outcomes,failures=failures)

def programs(w,old):
    rows={}
    for n in (0,1,2,3,4,7,8,15,16,31,32,63,64,65,99,126,127,128,129):
        for key,src in [("swap",swap(n)),("rotate",rotate(n))]:
            if key=="swap":
                want=(["mixed","mixed"] if n>128 else ["drop","wait"] if n%2 else ["mixed","drop"])
                reads=[1-n%2,n%2]
            else:
                want=["mixed" if n>128 else "drop" if n%3 else "wait"]
                reads=[int(n%3==0)]
            tag=key+str(n)
            r=check_one(w,packed(w,tag,src),tag,old,want)
            assert labels(r["before"])==want
            assert [v["readTickets"] for v in r["actual"]]==reads
            if 2<=n<=128:
                assert r["flow"]["copyRounds"]==n and r["flow"]["scanStates"]<r["before"]["scanStates"]
            else:assert r["before"]==r["flow"]
            rows[tag]=r
    return rows

def boundaries(w,old):
    src=swap(128)
    tests={
        "wait":entry(simple,[start,"loop mode:times count:3\n3-3-1 "+walk("x","3-3-1"),"return ok(1)"]),
        "call":entry(simple,[start,"loop mode:times count:3\n3-3-1 const a value:identity(1)",walk("x","3-4"),"return ok(1)"])+
               "4 function identity\n4-1 input h type:integer\n4-2 output integer\n4-3 return h\n",
        "issue":entry(simple,["loop mode:times count:3\n3-2-1 "+start,"return ok(1)"]),
        "branch":entry(simple,[start,"loop mode:times count:3\n3-3-1 조건 값:true\n3-3-1-1 참일때\n3-3-1-1-1 const tmp value:1\n3-3-1-2 거짓일때",
                  walk("x","3-4"),"return ok(1)"]),
        "wide":entry(simple,[start,*[f"const x{i} value:{i}" for i in range(32)],"loop mode:times count:128\n3-35-1 const tmp value:1",walk("x","3-36"),"return ok(1)"]),
        "unary":entry(simple,[start,"loop mode:times count:128\n3-3-1 const tmp value:not true",walk("x","3-4"),"return ok(1)"]),
    }
    found={}
    for tag,body in tests.items():
        row=check_one(w,packed(w,tag,BAD+body),tag,old)
        assert row["before"]==row["flow"],tag
        found[tag]=row
    excessive=BAD+entry(simple,[start,"loop mode:times count:128\n3-3-1 "+expensive("3-3-1"),walk("x","3-4"),"return ok(1)"])
    row=check_one(w,packed(w,"limit",excessive),"limit",old,["review"],run=False)
    assert not row["flow"]["scanComplete"] and row["flow"]["sites"][0]["reason"]=="analysis-limit" and not row["rejected"]
    found["limit"]=row
    return found

def mutations(w,old):
    base=(STAGE/"contracts.omni").read_text(encoding="utf8")
    folder=w/"fault";folder.mkdir()
    for f in FILES:
        if f!="contracts.obc":(folder/f).write_bytes((STAGE/f).read_bytes())
    exe=folder/FILES[0]
    p=packed(w,"check",swap(128))
    b=w/"normal.obc";ok(TOOL,"build",p,b)
    saved=w/"saved.obc";saved.write_bytes(b.read_bytes())
    expected=json.loads(ok(TOOL,"check-tasks",b))
    # A checker explicitly supplied from the last release can use the seed fallback.
    z=w/"legacy.obc"
    assert json.loads(ok(TOOL,"build",p,z,"--checker",old.parent/"contracts.obc","--review-tasks"))["taskFlow"]==expected
    assert digest(b)==digest(z)
    result={}
    for name,change in (("identity","성공(links)"),("wrong","성공([1,1,1])"),("short","성공([1])"),
                        ("invalid","성공([0,0,0])"),("refused",'실패("no")')):
        key="643-10 반환 성공(answer)"
        assert base.count(key)==1
        code=base.replace(key,"643-10 반환 "+change)
        spec=w/f"{name}.omni";spec.write_bytes(code.encode())
        image=w/f"{name}.obc";ok(FRESH,"build",spec,image)
        (folder/"contracts.obc").write_bytes(image.read_bytes())
        for args in (["check-tasks",b],["build",p,saved,"--review-tasks"]):
            r=execute(exe,*args)
            assert r.returncode and b"E_BIND_PROFILE" in r.stderr and not r.stdout and digest(saved)==digest(b),(name,r.stderr)
        result[name]=digest(image)
    return result

def collect(w):
    rel.setup();old=rel.previous(w)
    result=dict(toolSha256=tools(),prior=digest(PRIOR))
    for key,fn in (("vectors",run_vectors),("mutations",mutations),("boundaries",boundaries),("programs",programs)):
        result[key]=fn(w,old)
        print("PASS",key,len(result[key]),flush=True)
    return result

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:save("contract",collect(Path(folder)))
