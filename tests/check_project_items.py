"""Project transactions. All outcomes are cross-checked against independent
source edits assembled by the preceding compiler. Never use AI outputs here."""
from project_market import (ENTRY,VALUES,DEMO,EXE,BEFORE,ROOT,OUT,Path,save,get,sys,
         checked,invoke,digest,freeze,pin,wire,key,read,json,tempfile,inputs,materialize,label,expected)
from concurrent.futures import ThreadPoolExecutor
import subprocess
from copy import deepcopy

def check_release(folder,plan,values,consumer):
    docs={read(p)["packageId"]:p for p in folder.glob("*.ons")}
    assert all(p.stem==k for k,p in docs.items()) and len(docs)==2
    assert (folder/"program.omni").read_bytes()==consumer.read_bytes()
    assert digest(folder/"program.omni")==plan["sourceSha256"]
    assert digest(folder/"omnis.lock")==plan["nextLockSha256"]
    assert digest(folder/"program.obc")==plan["imageSha256"]
    flags=["--lock","omnis.lock",*[v for p in docs.values()for v in ("--library",p.name)]]
    for tool in (EXE,BEFORE):
        r=checked(tool,"run","program.obc",ENTRY,cwd=folder)
        assert json.loads(r.stdout)==expected(values)
        assert checked(tool,"go","program.omni",ENTRY,*flags,cwd=folder).stdout==r.stdout
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        f=Path(d)
        oracle=materialize(f,values)
        assert digest(oracle[2])==plan["nextLockSha256"]
        for p in (oracle[4],oracle[6]):
            assert p.read_bytes()==docs[read(p)["packageId"]].read_bytes()
        for i,tool in enumerate((BEFORE,EXE)):
            output=f/f"{i}.obc"
            checked(tool,"build","program.omni",output,*flags,cwd=folder)
            assert digest(output)==plan["imageSha256"]
    assert len(list(folder.iterdir()))==5
    return flags

def tests(w):
    assert wire(freeze())==wire(get("market"))
    home=w/"원문 & 복사";args=materialize(home)
    initial={p.name:digest(p)for p in home.iterdir()}
    doc=invoke("items",args);session=doc["session"];refs={label(v):str(v["site"])for v in doc["rows"]}
    x,y,z,h=[refs[a]for a in VALUES]
    assert invoke("items",args[:3]+args[5:]+args[3:5])==doc
    short=invoke("items",args,"--match",814,"--alias","판매")
    assert short["total"]==4 and {str(r["site"])for r in short["rows"]}=={x,h}
    assert all(r["matches"]==1 and r["position"]==2 for r in short["rows"])
    assert all(r["matches"]==2 and "position"not in r for r in invoke("items",args,"--match",13)["rows"])
    assert invoke("items",args,"--match",999)["rows"]==[]
    for which,nums in VALUES.items():
        for start in (1,len(nums)):
            row=invoke("items",args,"--session",session,"--read",refs[which],start,4)["row"]
            assert row["values"]==[str(v)for v in nums[start-1:start+3]] and label(row)==which
    prefix=["--session",session]
    single=["--set",x,"13","808","--at","3"]
    main=[*single,"--set",z,"814","21","--set",h,"9000","-25","--set",x,"814","13"]
    plan=invoke("preview-items",args,*prefix,*main)
    assert [r["position"] for r in plan["changes"]]==[3,2,3,2]
    assert set(a["name"]for a in plan["affectedRoots"]if not a["unit"])=={"주함수","표시용"}
    assert sum(p["before"]!=p["after"]for p in plan["packages"])==1
    wanted=deepcopy(VALUES);wanted["판매::수량"]=[13,13,808];wanted["판매::장부"][2]=-25;wanted["운송::수량"][1]=21
    out=w/"저장 성공"
    assert invoke("save-items",args,*prefix,*main,"--expect",plan["ticket"],"--out",out)==plan
    flags=check_release(out,plan,wanted,args[0])
    next_args=[out/"program.omni",flags[0],out/flags[1],flags[2],out/flags[3],flags[4],out/flags[5]]
    new=invoke("items",next_args)
    assert new["rows"]==doc["rows"] and new["session"]!=session
    before={p.name:digest(p)for p in out.iterdir()}
    # A second change also affects the independent library with the same name.
    more=[*main,"--set",y,"814","99"]
    both=invoke("preview-items",args,*prefix,*more)
    target=w/"두 패키지"
    assert invoke("save-items",args,*prefix,*more,"--expect",both["ticket"],"--out",target)==both
    wanted["연습::수량"]=[13,99,13]
    check_release(target,both,wanted,args[0])
    assert all(p["before"]!=p["after"]for p in both["packages"])
    refused={}
    def reject(name,code,tail,files=args,op="save-items",target=None):
        dest=w/"실패"
        extra=(["--expect",plan["ticket"],"--out",target or dest]if op=="save-items"else [])
        checked(EXE,op,*files,*tail,*extra,fail=code)
        assert not dest.exists() and not list(w.glob("*.omnis-*"))
        assert name not in refused
        refused[name]=code
    for name,code,fields in [
        ("number","E_SITE",["--set","9","13","9"]),("zero","E_INDEX",["--set","0","13","9"]),
        ("signed","E_PATCH",["--set",x,"+13","7"]),("malformed","E_PATCH",["--set",x,"13","9e1"]),
        ("fraction","E_PATCH",["--set",x,"13","1/2"]),("query","E_ARGUMENT",["--match","13"]),
        ("unknown","E_ARGUMENT",["--update","3"]),("missing","E_MISSING",["--set",x,"808","1"]),
        ("position","E_INDEX",["--set",x,"13","7","--at","4"]),
        ("badPrior","E_PRIOR",["--set",x,"13","7","--at","2"]),
        ("duplicate","E_MULTIPLE",["--set",x,"13","7"]),("same","E_SAME",["--set",x,"814","814"]),
        ("collision","E_OVERLAP",single),("sameDifferentSelector","E_OVERLAP",["--set",x,"814","9","--at","2"])]:
        reject(name,code,[*prefix,*main,*fields])
    reject("otherSession","E_SNAPSHOT",[*prefix,*main],next_args)
    reject("wrongTicket","E_EXPECT",[*prefix,*single])
    reject("swappedOrders","E_EXPECT",[*prefix,*main[6:],*single])
    reject("wrongSite","E_EXPECT",[*prefix,"--set",y,*main[2:]])
    reject("wrongPosition","E_EXPECT",[*prefix,*main[:5],"1",*main[6:]])
    reject("editedValue","E_EXPECT",[*prefix,*main[:-1],"7"])
    reject("noSession","E_ARGUMENT",main)
    reject("twoSessions","E_ARGUMENT",[*prefix,*prefix,*main])
    reject("occupied","E_IO",[*prefix,*main],target=out)
    reject("noSaveFlag","E_ARGUMENT",[*prefix,*main,"--out",w/"실패"],op="preview-items")
    reject("readUnbound","E_ARGUMENT",["--read",x,"1","1"],op="items")
    reject("readRange","E_INDEX",[*prefix,"--read",x,"4","1"],op="items")
    reject("readSize","E_ARGUMENT",[*prefix,"--read",x,"1","129"],op="items")
    reject("omittedPackage","E_IMPORT",[*prefix,*main],args[:-2])
    reject("repeatPackage","E_IMPORT",[*prefix,*main],args[:-1]+[args[4]])
    updated=next(p for p in out.glob("*.ons")if read(p)["packageId"]==read(args[4])["packageId"])
    reject("replacedLibrary","E_REVISION",[*prefix,*main],args[:4]+[updated]+args[5:])
    lock=w/"다른별명.lock";checked(BEFORE,"lock",lock,args[4],"상점","연습",args[4],"배송","운송",args[6],"상점","판매")
    reject("removedName","E_NAME",[*prefix,*main],args[:2]+[lock]+args[3:])
    lock=w/"잘못된연결.lock";checked(BEFORE,"lock",lock,args[4],"상점","판매",args[4],"배송","연습",args[6],"상점","운송")
    rebound=args[:2]+[lock]+args[3:]
    assert invoke("items",rebound)["session"]!=session
    reject("rebound","E_SNAPSHOT",[*prefix,*main],rebound)
    changed=w/"다른원문.omni";changed.write_bytes(args[0].read_bytes()+b"\n")
    reject("layout","E_SNAPSHOT",[*prefix,*main],[changed,*args[1:]])
    changed.write_bytes(b"\xef\xbb\xbf"+args[0].read_bytes())
    reject("bom","E_SNAPSHOT",[*prefix,*main],[changed,*args[1:]])
    corrupt=w/"훼손.ons";corrupt.write_bytes(args[4].read_bytes().replace(b'"814"',b'"815"'))
    reject("tamper","E_PACKAGE",[*prefix,*main],args[:4]+[corrupt]+args[5:])
    failed=w/"실패"
    for field in (["--out",failed],["--expect",plan["ticket"]]):
        checked(EXE,"save-items",*args,*prefix,*main,*field,fail="E_ARGUMENT")
        assert not failed.exists()
        refused["only"+field[0]]="E_ARGUMENT"
    # Every operation must be checked on the same unmodified snapshot.
    long=deepcopy(VALUES);long["판매::수량"]=list(range(129))
    long_args=materialize(w/"길이",long);large=invoke("items",long_args)
    lid=next(v["site"] for v in large["rows"]if label(v)=="판매::수량")
    ops=["--session",large["session"]]
    for j in range(128):ops.extend(["--set",str(lid),str(j),str(j+1)])
    limit=invoke("preview-items",long_args,*ops)
    assert [c["position"]for c in limit["changes"]]==list(range(1,129))
    long["판매::수량"]=[*range(1,129),128]
    invoke("save-items",long_args,*ops,"--out",w/"한도","--expect",limit["ticket"])
    check_release(w/"한도",limit,long,long_args[0])
    reject("limit","E_COUNT",[*ops,"--set",str(lid),"128","129"],long_args)
    race=w/"경쟁"
    def publish(_):
        return subprocess.run([EXE,"save-items",*args,*prefix,*main,"--expect",plan["ticket"],"--out",race],capture_output=True)
    with ThreadPoolExecutor(max_workers=4)as pool:results=list(pool.map(publish,range(4)))
    assert sum(r.returncode==0 for r in results)==1
    assert all((r.returncode==0 and json.loads(r.stdout)==plan)or(not r.stdout and b"E_IO" in r.stderr)for r in results)
    assert not list(w.glob("*.omnis-*"))
    assert {p.name:digest(p)for p in race.iterdir()}==before=={p.name:digest(p)for p in out.iterdir()}
    assert initial=={p.name:digest(p)for p in home.iterdir()}
    return dict(binary=digest(EXE),plan=plan,both=both,refused=refused,limit=len(limit["changes"]),concurrent=[1,3],files=before)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=tests(Path(d))
    save("transactions",r)
    print("PASS",len(r["refused"]),r["limit"],r["concurrent"])
