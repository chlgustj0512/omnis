"""Exact Omnis re-count of the actual recorded numbers. Input is one row per session."""
import sys,json,tempfile,subprocess
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from test_row_stream import pin,table
from trial_approval import ROOT,BIN,OUT,LOCK,SUITE,LOG,read,lines,digest,seal

SOURCE=ROOT/"src/tools"
MODULES=[SOURCE/(n+".omni") for n in ("조건찾기","표누적","수읽기","열합계","과제비용","편집실측")]
HEADER="집단 방식 시도 판정 입력토큰 출력토큰 도구호출 마이크로초 조회수 거절수 재시도 빌드수".split()
KEYS=("input","output","tools","ms","lookups","denied","retries","builds")
NAMES=dict(open="미지정",located="지정",ask="질문")
ARMS=dict(focus="기존",split="후보")
OLD=ROOT/"output/dense-0.23/omnis.exe"
CSV=OUT/"시도기록.csv"
PACKAGE=OUT/"편집실측.ons"
IMAGE=OUT/"편집실측.obc"
def cmd(*args,fail=False):
    r=subprocess.run(args,capture_output=True,timeout=90)
    assert bool(r.returncode)==fail,(r.returncode,r.stderr.decode()[:500],r.stdout.decode()[:260])
    return r.stdout.decode().strip()

def compile_sources(folder):
    paths=[]
    for j,file in enumerate(MODULES):
        src=folder/file.name
        src.write_bytes(pin(file.read_text(encoding="utf8"),"omnis-number-read-1",j,not j).encode())
        paths.append(src)
    pkg=folder/PACKAGE.name
    img=folder/IMAGE.name
    cmd(BIN,"pack",pkg,*paths)
    cmd(BIN,"build",pkg,img)
    old=folder/"before.ons"
    cmd(OLD,"pack",old,*paths)
    cmd(OLD,"build",pkg,folder/"before.obc")
    assert digest(pkg)==digest(old) and digest(img)==digest(folder/"before.obc")
    return pkg,img

def query(tool,img,source,group,arm,plan,err=None):
    args=[tool,"fold-rows",img,"실측시작","실측누적","실측완료","--read-file",source]
    for value in [group,arm,plan]:
        args.extend(["--arg",json.dumps(value,ensure_ascii=False,separators=(',',':'))])
    raw=cmd(*args,"--require-ok",fail=bool(err))
    doc=json.loads(raw)
    assert doc["format"]=="omnis-fold-rows/1" and doc["root"]["type"]=="result<실측표,표문제>"
    fields=doc["root"]["payload"]["fields"]
    if err:
        assert doc["root"]["tag"]=="err" and fields["코드"]["value"]==err,fields
        return err
    assert doc["phase"]=="finish" and doc["root"]["tag"]=="ok" and doc["bytesConsumed"]==source.stat().st_size
    def scalar(q):
        if "fields" in q: return {k:scalar(v) for k,v in q["fields"].items()}
        if q.get("tag")=="none": return None
        if q.get("tag")=="some": return q["payload"]["value"]
        return q["value"]
    return {k:scalar(v) for k,v in fields.items()}

def controls(folder,img):
    f=folder/"control.csv"
    one=["미지정","기존","1-17","수정성공",14,3,2,3151,1,0,0,2]
    two=["미지정","기존","1-91","실패",22,4,3,1983,1,1,1,0]
    empty=["미지정","기존","1-17","실패",0,0,0,8,0,0,0,0]
    plan=["1-17","1-91"]
    def read_rows(rows,error=None,names=plan,header=HEADER):
        f.write_bytes(table([header,*rows]))
        return query(BIN,img,f,"미지정","기존",names,error)
    scores=read_rows([one,two])
    assert scores["건당초"]=="2567/500000"
    assert scores["건당입력"]=="36" and scores["건당도구"]=="5" and scores["통과율"]=="1/2"
    zero=read_rows([empty,two])
    assert zero["통과수"]=="0" and zero["전체비용"]==zero["실패비용"]
    assert all(zero["건당"+m] is None for m in ("초","입력","출력","도구"))
    probes=[read_rows([one],"E_MEASURE_MISSING"),read_rows([one,one],"E_MEASURE_SEQUENCE"),
            read_rows([two,one],"E_MEASURE_SEQUENCE"),read_rows([one,two],"E_MEASURE_DUPLICATE",["1-17","1-17"]),
            read_rows([one,two],"E_MEASURE_HEADER",header=HEADER[::-1])]
    for j,value,err in [(3,"보류정답","E_MEASURE_STATUS"),(3,"성공","E_MEASURE_STATUS"),
                        (4,-1,"E_COST_NEGATIVE"),(7,0,"E_MEASURE_COUNT"),(8,6,"E_MEASURE_COUNT")]:
        bad=two.copy()
        bad[j]=value
        probes.append(read_rows([one,bad],err))
    return dict(failedIncluded=scores,noSuccess=zero,refusals=probes)

def micro(value):
    raw=Decimal(str(value))*1000
    assert raw==int(raw)
    return int(raw)

def source_rows(log,lock,suite):
    cfg=read(lock)
    cases=read(suite)["cases"]
    plans={g:[str(i+1)+"-"+str(seed) for i,c in enumerate(cases) if c["group"]==g
              for seed in cfg["seeds"]] for g in NAMES}
    rows=[]
    for r in lines(log):
        v=r["verdict"]
        group=r["group"]
        if v["complete"]:
            assert v["behavior"] and v["scope"] and v["saved"]
            result="수정성공"
        elif v["saved"]:
            result="오저장"
        elif v["asked"] and group=="ask":
            result="보류정답"
        else:
            result="실패"
        stats=r["stats"]
        ident=str(r["project"]+1)+"-"+str(r["seed"])
        cost=[stats[k] if k!="ms" else micro(stats[k]) for k in KEYS]
        assert all(type(n) is int for n in cost)
        rows.append((r["project"],cfg["seeds"].index(r["seed"]),cfg["arms"].index(r["arm"]),
                     [NAMES[group],ARMS[r["arm"]],ident,result,*cost]))
    assert len(rows)==len(cases)*len(cfg["seeds"])*len(cfg["arms"])
    return plans,table([HEADER,*[row for i,j,a,row in sorted(rows)]])

def reconcile(data,source):
    assert data["통과수"]==str(source["done"]) and data["시도수"]==str(source["count"])
    assert data["오저장"]==str(source["wrong"])
    for ko,eng in [("전체비용","totals"),("실패비용","failed")]:
        expected={col:str(micro(source[eng].get(k,0)) if k=="ms" else source[eng].get(k,0))
                  for col,k in zip(HEADER[4:],KEYS,strict=True)}
        assert data[ko]==expected,(data[ko],expected)
    assert data["통과율"]==str(Fraction(source["done"],source["count"]))
    for name,k in zip(("건당입력","건당출력","건당도구","건당초"),KEYS[:4],strict=True):
        total=Fraction(str(source["totals"][k]))
        if k=="ms": total/=1000
        ratio=str(total/source["done"]) if source["done"] else None
        assert data[name]==ratio,(name,ratio,data[name])

def count(folder,log,lock,suite,reference):
    pkg,img=compile_sources(folder)
    old=read(ROOT/"output/number-reader-0.23/과제비용.ons")
    new=read(pkg)
    nodes={n["id"]:n for n in new["nodes"]}
    assert new["packageId"]==old["packageId"] and new["revision"]!=old["revision"]
    assert all(nodes[n["id"]]==n for n in old["nodes"])
    assert [k for k in new["roots"] if k in old["roots"]]==old["roots"]
    tests=controls(folder,img)
    plans,source=source_rows(log,lock,suite)
    file=folder/CSV.name
    file.write_bytes(source)
    result={}
    for group,label in NAMES.items():
        result[group]={}
        for arm,title in ARMS.items():
            data=query(BIN,img,file,label,title,plans[group])
            assert data["집단명"]==label and data["방식명"]==title
            reconcile(data,reference["groups"][group][arm])
            result[group][arm]=data
    return dict(binary=digest(BIN),predecessor=digest(OLD),log=digest(log),manifest=digest(suite),
                stableNodes=len(old["nodes"]),inputs={p.name:digest(p) for p in MODULES},
                plans=plans,checks=tests,groups=result,files={p.name:digest(p) for p in (pkg,img,file)})

def check(record=False):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp",prefix="실측비용 ") as tmp:
        folder=Path(tmp)
        data=count(folder,LOG,LOCK,SUITE,read(OUT/"accounting.json"))
        for n,h in data["files"].items():
            p=OUT/n
            if record and not p.exists(): p.write_bytes((folder/n).read_bytes())
            assert digest(p)==h
        return data

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    record="--record" in sys.argv
    data=check(record)
    if record: seal(OUT/"native.json",data)
    assert data==read(OUT/"native.json")
    print("PASS 6 groups",data["stableNodes"],data["groups"]["open"]["focus"]["건당초"])
