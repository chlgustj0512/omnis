"""End-to-end verification of native before/after executable examples."""
from trial_probes import *
import check_literals as lit
from source_fixture import pin
from concurrent.futures import ThreadPoolExecutor
import subprocess

BOOK=PRIOR/"요금"
GAME=OUT/"점수판"
def probe(entry,*args,rule=None):
    return ["--probe",entry,*[x for v in args for x in ("--arg",str(v))],
            *(["--keep"]if rule=="keep"else["--want",rule]if rule is not None else[])]
def run(*args,fail=None):
    r=checked(EXE,*map(str,args),fail=fail)
    if not fail:return json.loads(r.stdout)
def catalog(args,mode="literals"):
    return run(mode,*args,"--context",1,128)
def edit(context,site,old,new,at):
    return ["--session",context["session"],"--set",site,old,new,"--at",at]
def proposal(args,ops,cases,mode="literals"):
    result=run("preview-"+mode,*args,*ops,*cases)
    plain=run("preview-"+mode,*args,*ops)
    assert all(plain[k]==result[k]for k in plain if k not in ("format","ticket"))
    assert plain["ticket"]!=result["ticket"]
    assert result["format"]==("omnis-literal-plan/2"if mode=="literals"else"omnis-item-plan/3")
    assert result["checksPassed"]==all(v["pass"]for v in result["probes"])
    return result
def issue(w,args,ops,cases,plan,mode="literals"):
    dest=w/"output"
    receipt=run("save-"+mode,*args,*ops,*cases,"--out",dest,"--expect",plan["ticket"])
    assert receipt==plan and digest(dest/"program.obc")==receipt["imageSha256"]
    # Cross-check each in-memory execution with a fresh process on an image
    # rebuilt by the previous portable compiler, from different source folders.
    for src,phase in [(args,"before"),(lit.flags(dest),"after")]:
        folder=w/phase;folder.mkdir()
        image=folder/"program.obc"
        checked(BEFORE,"build",src[0],image,*src[1:])
        assert digest(image)==plan["beforeImageSha256"if phase=="before"else"imageSha256"]
        for case in plan["probes"]:
            inputs=[x for v in case["args"] for x in ("--arg",v)]
            line=checked(BEFORE,"run",image,case["entry"],*inputs).stdout.decode().strip()
            if case["type"]=="글자":line=wire(line)
            assert line==case[phase],(case,phase,line)
    return dest

def prepare_game(q):
    q.mkdir()
    (q/"program.omni").write_bytes((ROOT/"src/tools/점수판.omni").read_bytes())
    a=[]
    for i,k in enumerate(("경기","연습용"),1):
        src=q/f"unit{i}.omni";pkg=src.with_suffix(".ons")
        src.write_bytes(pin((ROOT/"src/tools/연속보너스.omni").read_text("utf8"),"점수판"+str(i),1,True).encode())
        checked(BEFORE,"pack",pkg,src)
        a.extend([pkg,"퍼즐",k])
    checked(BEFORE,"lock",q/"omnis.lock",*a)
    return lit.flags(q)

def game(w):
    args=prepare_game(w/"game")
    if not GAME.exists():shutil.copytree(w/"game",GAME)
    assert files(GAME)==files(w/"game")
    ctx=catalog(args)
    def find(label):
        r,=[r for r in ctx["rows"] if r["alias"]==label and r["values"]==["5","5"]]
        return r["site"]
    site=find("경기")
    cases=[]
    for r,k,rule in [("참",3,"keep"),("논리.모름",4,"keep"),("거짓",4,"keep"),("참",-1,"keep"),
                     ("참",4,"성공(확인(있음(129)))")]:
        cases+=probe("판::표시",r,k,100,rule=rule)
    cases+=probe("판::연습",4,100,rule="keep")+probe("판::합계","[3,4,5]",rule="78")
    ops=edit(ctx,site,5,9,2)
    plan=proposal(args,ops,cases)
    assert plan["checksPassed"]
    rows=plan["probes"]
    assert [v["sameState"] for v in rows]==[True,True,True,True,False,True,False]
    assert [v["after"]for v in rows]==["성공(확인(있음(115)))",'성공(미확인("판정 대기"))',
        '성공(확인(없음))','실패("음수 횟수")',"성공(확인(있음(129)))","125","78"]
    assert rows[4]["before"]=="성공(확인(있음(125)))"
    issue(w,args,ops,cases,plan)
    rejected=[]
    for wrong in (edit(ctx,site,5,9,1),edit(ctx,find("연습용"),5,9,2)):
        p=proposal(args,wrong,cases)
        assert not p["checksPassed"]
        run("save-literals",*args,*wrong,*cases,"--expect",p["ticket"],"--out",w/"bad",fail="E_PROBE")
        rejected.append([i+1 for i,v in enumerate(p["probes"])if not v["pass"]])
    assert not (w/"bad").exists() and rejected==[[5,7],[5,6,7]]
    assert files(GAME)==files(w/"game")
    return dict(plan=plan,rejected=rejected,files=files(GAME))

def rates(w):
    snap=files(BOOK);args=lit.flags(BOOK);ctx=catalog(args)
    cases=[]
    for n in (7,8,9):
        cases+=probe("앱::예약계산",n,rule="keep"if n==7 else str(n*3+6))
        cases+=probe("앱::연습계산",n,rule="keep")
    cases+=probe("앱::비교",8,rule="[30,27]")+probe("앱::검사",-1,rule="keep")
    ops=edit(ctx,2,3,6,2)
    plan=proposal(args,ops,cases)
    assert plan["checksPassed"]and plan["imageSha256"]==last.get("proof")["demo"]["plans"][1]["plan"]["imageSha256"]
    out=issue(w,args,ops,cases,plan)
    seen={}
    def reject(name,code,cfg,cmd="save-literals",p=plan,change=ops,inputs=args):
        extra=[]if cmd.startswith("preview")else ["--expect",p["ticket"],"--out",w/"bad"]
        run(cmd,*inputs,*change,*cfg,*extra,fail=code)
        assert name not in seen and not (w/"bad").exists()and not list(w.glob("*.omnis-*"))
        seen[name]=code
    wrong=edit(ctx,2,3,6,1)
    unsound=proposal(args,wrong,cases)
    assert not unsound["checksPassed"] and unsound["probes"][2]["after"]=="51"
    reject("wrong multiplier","E_PROBE",cases,p=unsound,change=wrong)
    many=ops+edit(ctx,5,3,6,2)[2:]
    both=proposal(args,many,cases)
    assert not both["checksPassed"]and both["probes"][3]["after"]=="30"
    reject("other package also changed","E_PROBE",cases,p=both,change=many)
    reject("old session","E_SNAPSHOT",cases,inputs=lit.flags(out))
    reject("remove all","E_EXPECT",[])
    reject("weaken to observe","E_EXPECT",probe("앱::예약계산",8))
    reject("change input","E_EXPECT",[*cases[:3],6,*cases[4:]])
    reject("weaken one","E_EXPECT",[*cases[:4],*cases[5:]])
    reject("extra example","E_EXPECT",[*cases,*probe("앱::예약계산",7)])
    reject("change expectation","E_EXPECT",[v if v!="30"else"31"for v in cases])
    reject("add after review","E_EXPECT",cases,p=run("preview-literals",*args,*ops))
    for name,code,flags in [
         ("effect","E_PROBE_EFFECT",probe("앱::완료",1)),("missing input","E_ENTRY",probe("앱::비교")),
         ("unknown","E_NAME",probe("앱::없는곳",2)),("bad input","E_TYPE",probe("앱::비교","참")),
         ("bad expectation","E_TYPE",probe("앱::비교",7,rule="18")),
         ("executable input","E_ENTRY_DATA",probe("앱::비교","7+1")),
         ("executable expectation","E_ENTRY_DATA",probe("앱::예약계산",8,rule="27+3")),
         ("duplicate check","E_ARGUMENT",[*probe("앱::비교",7,rule="keep"),"--want","[18,18]"]),
         ("no permissions","E_ARGUMENT",[*probe("앱::비교",7),"--read-file",args[0]]),
         ("missing expected","E_ENTRY",[*probe("앱::비교",7),"--want"]),
         ("too many","E_COUNT",probe("앱::비교",8)*129)]:
        reject(name,code,flags,"preview-literals")
    assert len(proposal(args,ops,probe("앱::비교",8)*128)["probes"])==128
    # One test alone cannot distinguish the multiplier from the fixed fee.
    assert proposal(args,wrong,probe("앱::비교",7,rule="keep"))["checksPassed"]
    weak=proposal(args,wrong,probe("앱::비교",8))
    assert weak["checksPassed"] and not weak["probes"][0]["sameState"]
    stage=w/"concurrent"
    def compete(_):
        p=subprocess.run([EXE,*map(str,["save-literals",*args,*ops,*cases,"--expect",plan["ticket"],"--out",stage])],capture_output=True)
        if not p.returncode:assert json.loads(p.stdout)==plan
        else:assert b"E_IO"in p.stderr and not p.stdout
        return int(p.returncode==0)
    with ThreadPoolExecutor(4)as pool:assert sum(pool.map(compete,range(4)))==1
    assert files(stage)==files(out)and files(BOOK)==snap
    return dict(plan=plan,wrong=unsound,scope=both,rejected=seen,concurrent=[1,3])

def mixed(w):
    body="""1 함수 단위 모듈:표 범위:공개
1-1 출력 목록<정수>
1-2 반환 [4,4,1]"""
    src="""1 함수 단위 모듈:환산 범위:공개
1-1 출력 목록<정수>
1-2 반환 자료::단위()
2 함수 절반 모듈:환산 범위:공개
2-1 입력 값수 종류:분수
2-2 출력 분수
2-3 반환 값수/2
3 함수 모름값 모듈:환산 범위:공개
3-1 출력 논리
3-2 반환 논리.모름
4 함수 안내 모듈:환산 범위:공개
4-1 입력 문구 종류:글자
4-2 출력 글자
4-3 반환 문구"""
    args=lit.build_one(w/"mixed",body,src)
    ctx=catalog(args,"items")
    huge=10**75+5
    ops=edit(ctx,1,4,huge,2)
    cases=(probe("환산::단위",rule=f"[4,{huge},1]")+probe("환산::절반","2/3",rule="2/6")+
           probe("환산::모름값",rule="keep")+probe("환산::안내",'"별  3"',rule='"별  3"'))
    plan=proposal(args,ops,cases,"items")
    assert plan["checksPassed"]
    assert plan["probes"][1]["after"]=="1/3"and plan["probes"][2]["after"]=="모름"
    issue(w,args,ops,cases,plan,"items")
    return plan

def test(w):
    def part(k):
        base=w/k;base.mkdir();return base
    return dict(game=game(part("game")),rates=rates(part("rates")),mixed=mixed(part("mixed")))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=test(Path(d))
    if "--record"in sys.argv:save("proof",r)
    assert r==get("proof")
    print("PASS",len(r["rates"]["rejected"]),len(r["game"]["plan"]["probes"]))
