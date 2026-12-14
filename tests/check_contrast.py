"""Cross-check the language solver with exhaustive independent subset enumeration."""
from trial_spans import ROOT,TOOLS,call,read,wire,digest,Path,sys,tempfile,subprocess,json,driver,random
from regress_contrast import EXE,OUT
import check_batch as batch
from itertools import combinations
PRIOR=ROOT/"output/spans-0.23/omnis.exe"
KERNEL=ROOT/"src/bootstrap/구별입력.omni"
ENGINE=EXE.parent/"contrast.obc"
DEMO=TOOLS/"계산비교.omni"
STATES=TOOLS/"상태구별.omni"
NAMES=["보관::"+s for s in ("시작비","상자당","하루당","상자하루당")]
STATE_NAMES=["확인표::"+s for s in ("비어있음","대기","연결오류","영점")]
def fields(names,rows):
    return [*[v for n in names for v in ("--fn",n)],*[v for row in rows for v in ("--case",*[s for x in row for s in ("--arg",str(x))])]]
def oracle(data):
    n=len(data[0]);m=len(data)
    def labels(part):
        return {tuple(data[i][k] for i in part)for k in range(n)}
    size=len(labels(range(m)))
    for length in range(m+1):
        for indices in combinations(range(m),length):
            if len(labels(indices))==size:return [i+1 for i in indices]
    raise AssertionError(data)
def direct():
    rng=random.Random(67107)
    trials=[[[1,1],[1,1]],[[0,0,1],[0,1,0],[1,0,0]],[[int(i==j)for i in range(10)] for j in range(10)]]
    for _ in range(127):
        w,h=rng.randint(2,10),rng.randint(1,10)
        trials.append([[rng.randint(-1,2)for j in range(w)] for i in range(h)])
    pending=[("구별::고르기",[str(len(m[0])),wire(sum(m,[]))]) for m in trials]
    for pos in range(0,len(pending),20):
        docs=batch.many(ENGINE,pending[pos:pos+20],exe=EXE)
        for m,d in zip(trials[pos:pos+20],docs,strict=True):
            assert d["value"].startswith("성공(") and json.loads(d["value"][3:-1])==oracle(m),d
    for size,data,code in ((1,[0],"E_SIZE"),(4,[],"E_SIZE"),(11,[1]*11,"E_SIZE"),(2,[1]*22,"E_SIZE"),(3,[1]*5,"E_ROW")):
        assert call("run",ENGINE,"구별::고르기","--arg",str(size),"--arg",wire(data),exe=EXE)==f'실패("{code}")'
    return len(trials)
def compare(image,names,rows):
    raw=call("contrast",image,"--expect",digest(image),*fields(names,rows),exe=EXE)
    doc=json.loads(raw)
    assert doc["format"]=="omnis-contrast/1" and doc["entries"]==names
    assert doc["imageSha256"]==digest(image) and doc["selectorSha256"]==digest(ENGINE)
    control=batch.many(image,[(f,list(map(str,x)))for x in rows for f in names],exe=PRIOR)
    matrix=[]
    for i,(row,inputs) in enumerate(zip(doc["rows"],rows,strict=True)):
        assert row["args"]==list(map(str,inputs))
        values=[cell["state"] for cell in row["results"]]
        for j,cell in enumerate(row["results"]):
            expected=control[i*len(names)+j]
            assert doc["type"]==expected["type"]
            assert cell==dict(value=expected["value"],state=expected["state"],**{"class":values.index(cell["state"])+1})
        assert len(values)==len(names)
        matrix.append(values)
    assert doc["selected"]==oracle(matrix)
    assert doc["unresolved"]==[[i+1,j+1]for i,j in combinations(range(len(names)),2) if all(row[i]==row[j]for row in matrix)]
    return doc
def tests(w):
    def build(src,exe=EXE):
        dest=w/(str(len(list(w.iterdir())))+".obc")
        call("build",src,dest,exe=exe)
        return dest
    assert digest(build(KERNEL))==digest(ENGINE)==digest(build(KERNEL,PRIOR))
    count=direct()
    demo=build(DEMO)
    state=build(STATES)
    examples=compare(demo,NAMES,[[1,1],[2,1],[1,3]])
    assert examples["selected"]==[2,3]
    assert compare(demo,NAMES,[[1,1]])["selected"]==[]
    assert compare(demo,NAMES,[[1,1],[2,1],[1,3],[2,3],[2,3]])["selected"]==[4]
    assert compare(demo,NAMES,[[10**35,10**25],[2,2]])["selected"]==[1]
    ambiguous=compare(demo,NAMES,[[2,2],[3,3]])
    assert ambiguous["unresolved"]==[[2,3]]
    states=compare(state,STATE_NAMES,[["참"],["거짓"]])
    assert states["selected"]==[2]
    assert [v["value"]for v in states["rows"][1]["results"]]==[
        "성공(확인(없음))",'성공(미확인("대기"))','실패("연결")',"성공(확인(있음(0)))"]
    f=w/"typed.omni"
    f.write_text('''1 함수 첫째
1-1 입력 수 종류:분수
1-2 출력 분수
1-3 반환 수/3
2 함수 둘째
2-1 입력 수 종류:분수
2-2 출력 분수
2-3 반환 수/6+수/6
3 함수 셋째
3-1 입력 수 종류:분수
3-2 출력 분수
3-3 반환 수/4
4 함수 정수입력
4-1 입력 수 종류:정수
4-2 출력 분수
4-3 반환 수/4
5 함수 정수출력
5-1 입력 수 종류:분수
5-2 출력 정수
5-3 반환 2
6 함수 비움
6-1 출력 정수
6-2 반환 0
7 함수 채움
7-1 출력 정수
7-2 반환 1
''',encoding='utf8')
    typed=build(f)
    exact=compare(typed,["첫째","둘째","셋째"],[[0],["2/7"]])
    assert exact["unresolved"]==[[1,2]] and exact["rows"][1]["results"][0]["value"]=="2/21"
    assert compare(typed,["비움","채움"],[[]])["selected"]==[1]
    allnames=[f"계산{i}" for i in range(1,11)]
    f.write_text("\n".join(f"{i} 함수 {n}\n{i}-1 입력 수 종류:정수\n{i}-2 출력 판정\n{i}-3 반환 수={i}"
                      for i,n in enumerate(allnames,1)),encoding="utf8")
    ten=build(f)
    assert compare(ten,allnames,[[i]for i in range(1,11)])["selected"]==list(range(1,10))
    bad=[]
    def reject(code,image,*args):
        r=subprocess.run([EXE,"contrast",image,*map(str,args)],capture_output=True,timeout=30)
        assert r.returncode and not r.stdout and code in r.stderr.decode(),(args,r.returncode,r.stderr[:140])
        bad.append(code)
    reject("E_EXPECT",demo,"--expect","0"*64,*fields(NAMES,[[1,1]]))
    reject("E_DUPLICATE",demo,*fields([NAMES[1],NAMES[1]],[[1,1]]))
    reject("E_ARGUMENT",demo,*fields(NAMES[:1],[[1,1]]))
    reject("E_ARGUMENT",demo,*fields(NAMES,[[1,1]]),"--keep")
    reject("E_ENTRY",demo,*fields(NAMES,[[1,1],[2]]))
    reject("E_ENTRY_DATA",demo,*fields(NAMES,[[1,1],["2+3",1]]))
    reject("E_NAME",demo,*fields([*NAMES,"모름"],[[1,1]]))
    reject("E_COUNT",demo,*fields(NAMES,[[1,1]]*11))
    reject("E_COUNT",ten,*fields(allnames+["계산11"],[[1]]))
    reject("E_CONTRACT",typed,*fields(["첫째","정수입력"],[[2]]))
    reject("E_CONTRACT",typed,*fields(["첫째","정수출력"],[[2]]))
    task=build(ROOT/"examples/tasks/한칸전달.omni")
    reject("E_BATCH_EFFECT",task,*fields(["두값보내기","두값보내기"],[[]]))
    return dict(binary=digest(EXE),engine=digest(ENGINE),matrices=count,directErrors=5,demos=examples,
                states=states,ambiguous=ambiguous,exact=exact,rejected=bad)
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=tests(Path(d))
    if "--record"in sys.argv:driver.sealed(OUT/"checks.json",r)
    assert read(OUT/"checks.json")==r
    print("PASS",r["matrices"],len(r["rejected"]))
