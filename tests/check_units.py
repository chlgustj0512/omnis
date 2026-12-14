"""Exercise the native pass independently of any model or project glossary."""
import hashlib,json,random,subprocess,tempfile,unicodedata
from pathlib import Path
from source_fixture import pin

ROOT=Path(__file__).resolve().parents[1]
PREV=ROOT/"output/segments-0.23"
OUT=ROOT/"output/units-0.23"
EXE=ROOT/"build/units/omnis.exe"
SAMPLE=ROOT/"src/tools/단위계산.omni"
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def call(*args,fail=None,exe=EXE):
    p=subprocess.run([exe,*args],capture_output=True,timeout=30)
    stdout=p.stdout.decode().strip()
    stderr=p.stderr.decode().strip()
    if fail:
        assert p.returncode==2 and ("] "+fail+":") in stderr and not stdout,(args,p.returncode,stderr,stdout[:100])
        return stderr
    assert p.returncode==0 and not stderr,(args,p.returncode,stderr)
    return stdout

def pinned(folder,body,case):
    folder.mkdir()
    src=folder/"program.omni"
    src.write_bytes(pin(body,case,1,True).encode())
    pkg=folder/"program.ons"
    call("pack",pkg,src)
    return pkg
def template(pkg,file):
    call("units",pkg,"--template",file)
    return file.read_text("utf8")
def fill(s,labels):
    lines=s.splitlines()
    for i,line in enumerate(lines[2:],2):
        found=[v for k,v in labels.items()if k in line]
        assert len(found)<=1
        if found:lines[i]=line.replace(" ? #"," "+found[0]+" #")
    return "\n".join(lines)+"\n"
def lesson(folder):
    pkg=pinned(folder,SAMPLE.read_text("utf8"),"units-demo")
    raw=template(pkg,folder/"blank.units")
    spec=fill(raw,{'"수량"':"상자",'"거리"':"m",'"시간"':"s"})
    spec="\n".join(x.replace(" ? #"," 원 #")if '"주문액"'in x and x.endswith(" output")else x for x in spec.splitlines())+"\n"
    (folder/"program.units").write_bytes(spec.encode())
    return pkg

def scalar(expr,b="정수",extra=""):
    return f"""1 함수 측정
1-1 입력 x 종류:정수
1-2 입력 y 종류:정수
1-3 출력 {b}
1-4 반환 {expr}
{extra}"""
def verify(w):
    case=0
    def check(body,labels,err=None):
        nonlocal case
        case+=1
        folder=w/str(case)
        pkg=pinned(folder,body,"unit-check/"+str(case))
        if err=="E_UNIT_UNSUPPORTED":
            call("units",pkg,"--template",folder/"new",fail=err)
            assert not(folder/"new").exists()
            return
        f=folder/"s.units"
        s=template(pkg,f)
        lines=s.splitlines()
        assert len(labels)<=len(lines)-2
        for i,label in enumerate(labels,2):
            assert " ? #"in lines[i]
            lines[i]=lines[i].replace(" ? #"," "+label+" #")
        s="\n".join(lines)+"\n"
        f.write_bytes(s.encode())
        out=folder/"new.obc"
        result=call("units",pkg,"--check",f,"--out",out,fail=err)
        assert out.exists()==(not err)
        if err:return
        old=folder/"old.obc"
        call("build",pkg,old,exe=PREV/"omnis.exe")
        assert old.read_bytes()==out.read_bytes()
        return json.loads(result)["sites"]
    folder=w/"연습"
    pkg=lesson(folder)
    f=folder/"program.units"
    out=folder/"program.obc"
    args=("units",pkg,"--check",f)
    doc=json.loads(call(*args,"--out",out))
    original=digest(pkg)
    assert doc["contract"]==digest(f)and doc["inferred"]==7
    assert doc["revision"]==json.loads(pkg.read_bytes())["revision"]
    call("build",pkg,w/"old.obc",exe=PREV/"omnis.exe")
    assert (w/"old.obc").read_bytes()==out.read_bytes()
    assert call("run",out,"정산::합산","--arg","2","--arg","3")=="462"
    assert call("run",out,"운동::속력","--arg","2","--arg","3")=="2/3"
    costs=[x for x in doc["sites"]if x.get("value")=="66"]
    assert [x["powers"]for x in costs]==[{"원":1},{"원":1,"상자":-1}]
    assert [x["powers"]for x in doc["sites"]if x["kind"]=="var"]==[{"원":1}]
    assert [x["powers"]for x in doc["sites"]if x["function"]=="속력"and x["kind"]=="output"]==[{"m":1,"s":-1}]
    for site,unit in zip(costs,["원","원/상자"]):
        assert json.loads(call(*args,"--expect-unit",site["node"],site["path"],unit))==doc
    bad=w/"never.obc"
    for i in range(2):
        call(*args,"--expect-unit",costs[i]["node"],costs[i]["path"],["원/상자","원"][i],"--out",bad,fail="E_UNIT_EXPECT")
        assert not bad.exists()
    s=f.read_text("utf8");lines=s.splitlines()
    errors={"E_UNIT_STALE":[s.replace(doc["revision"],"a"*64),s.replace(doc["package"],"b"*36)],
            "E_UNIT_MISSING":["\n".join(lines[:-1])],
            "E_UNIT_SITE":[s.replace("$.R.L","$.R.R")],
            "E_UNIT_DUPLICATE":[s+lines[2]],
            "E_UNIT_SYNTAX":["",s.replace(" 상자 #","  #"),s.replace(" 상자 #"," 상자^0 #"),
                             s.replace(" 원 #"," 원//개 #"),s.replace(" 원 #"," 원 원 #"),s.replace(" m #"," 22 #")],
            "E_UNIT_LIMIT":[s.replace(" m #"," m^1025 #")],
            "E_UNIT_MISMATCH":[s.replace("$.R.L ?","$.R.L 원")],
            "E_UTF8":[s+"\0"]}
    for code,texts in errors.items():
        for text in texts:
            f.write_bytes(text.encode())
            call(*args,"--out",bad,fail=code)
            assert not bad.exists()and digest(pkg)==original
    for text in (unicodedata.normalize("NFD",s),"\n".join(lines[:2]+lines[:1:-1]),"\ufeff"+s.replace("\n","\r\n")):
        f.write_bytes(text.encode())
        assert json.loads(call(*args))["sites"]==doc["sites"]
    f.write_bytes(s.encode())
    call("units",folder/"program.omni","--template",bad,fail="E_UNIT_PACKAGE")
    call("units",pkg,"--check",w/"missing","--out",bad,fail="E_IO")
    assert not bad.exists()
    for action in [("units",pkg,"--template",f),(*args,"--out",out)]:
        p=subprocess.run([EXE,*action],capture_output=True,timeout=20)
        assert p.returncode==2 and not p.stdout
    assert f.read_bytes()==s.encode()and digest(out)==digest(w/"old.obc")and digest(pkg)==original
    check(scalar("x+y"),["원","상자","원"],"E_UNIT_MISMATCH")
    check(scalar("x%y"),["m","s"],"E_UNIT_MISMATCH")
    check(scalar("x<y","판정"),["m","s"],"E_UNIT_MISMATCH")
    check(scalar("x*y"),["?","?","원"],"E_UNIT_AMBIGUOUS")
    check(scalar("x^y","분수"),["m","1","m"],"E_UNIT_POWER")
    check(scalar("x*x"),["?","1","m"],"E_UNIT_FRACTION")
    check(scalar("x^2"),["m","1","m^2","m"],"E_UNIT_MISMATCH")
    assert check(scalar("x^2"),["?","1","m^2"])[0]["powers"]=={"m":1}
    assert check(scalar("x^(-2)","분수"),["m","1"])[2]["powers"]=={"m":-2}
    assert check(scalar("x+(-2.75)","분수"),["m","s"])[-1]["powers"]=={"m":1}
    assert check(scalar("x/y","분수"),["원","원"])[2]["powers"]=={}
    assert check(scalar("x*y"),["원/상자","상자"])[2]["powers"]=={"원":1}
    assert check(scalar("x%y"),["m","m"])[2]["powers"]=={"m":1}
    check(scalar("[x,y]","목록<정수>"),[],"E_UNIT_UNSUPPORTED")
    loop="""1 함수 누적
1-1 입력 x 종류:정수
1-2 입력 n 종류:정수
1-3 출력 정수
1-4 변수 v 종류:정수 값:0
1-5 loop mode:times count:n
1-5-1 바꾸기 대상:v 값:v+x
1-6 반환 v"""
    assert check(loop,["원","1"])[2]["powers"]=={"원":1}
    check(loop,["원","상자"],"E_UNIT_MISMATCH")
    check(loop,["원","1","상자"],"E_UNIT_MISMATCH")
    # Exercise reordered arguments. Both inputs have identical primitive types.
    reordered=scalar("비용(수:y,단가:x)",extra="""2 함수 비용
2-1 입력 단가 종류:정수
2-2 입력 수 종류:정수
2-3 출력 정수
2-4 반환 단가*수""")
    q=pinned(w/"호출",reordered,"reordered")
    raw=template(q,w/"order")
    role=fill(raw,{'"x"':"원/상자",'"y"':"상자",'"단가"':"원/상자",'"수"':"상자"})
    (w/"order").write_bytes(role.encode())
    proof=json.loads(call("units",q,"--check",w/"order"))
    assert [r["powers"]for r in proof["sites"]if r["kind"]=="output"]==[{"원":1}]*2
    (w/"order").write_bytes(fill(raw,{'"x"':"원/상자",'"y"':"상자",'"단가"':"상자",'"수"':"원/상자"}).encode())
    call("units",q,"--check",w/"order",fail="E_UNIT_MISMATCH")
    # Independently calculate integer exponents, then force an inconsistent result.
    rng=random.Random(9601)
    for i in range(12):
        a,b,c,d=[rng.choice([-5,-3,-1,1,2,4])for _ in range(4)]
        n=rng.randint(1,6)
        labels=[f"m^{a}*s^{b}",f"m^{c}*s^{d}"]
        expr=scalar(f"(x^({n}))/y","분수")
        result=check(expr,labels)[2]["powers"]
        assert result=={k:v for k,v in [("m",a*n-c),("s",b*n-d)]if v}
        check(expr,labels+["kg"],"E_UNIT_MISMATCH")
    return dict(scalarCases=case,generatedPairs=12,reordered=2,badTables=sum(map(len,errors.values())),
                equivalentTables=3,duplicateNumbers=costs,binary=digest(EXE),original=digest(PREV/"omnis.exe"))
def save(name,data):
    p=OUT/(name+".json")
    if not p.exists():p.write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())
    assert json.loads(p.read_bytes())==data
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        r=verify(Path(d))
        save("checks",r)
        print("PASS",r["scalarCases"],r["badTables"])
