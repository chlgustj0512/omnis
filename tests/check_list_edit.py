"""Differential oracle for replace-item. No model output is ever interpreted as code."""
from test_list_edit import ROOT,EXE,BEFORE,PRIOR,OUT,checked,read,digest,save,get,Path,sys,tempfile,json
from source_fixture import fixed_id,pin
from operand_lookup import wire,key
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import random,subprocess

def doc(folder,tag,src):
    p=folder/(tag+".omni");o=p.with_suffix(".ons")
    p.write_bytes(pin(src,tag,1,True).encode());checked(BEFORE,"pack",o,p)
    j=read(o)
    return o,j,j["revision"],fixed_id(tag+"/1/1-2")

def test(w):
    good={};bad={};rng=random.Random(77714)
    def refuse(tag,code,p,r,out,uid,*args):
        prior=digest(p);exists=out.exists();original=digest(out)if exists else None
        result=checked(EXE,"replace-item",p,r,out,uid,*args,fail=code)
        assert digest(p)==prior and out.exists()==exists and (not exists or digest(out)==original)
        assert not list(w.glob("*.omnis-*"))
        assert tag not in bad
        bad[tag]=code
        return result.stderr.decode()
    def success(tag,raw,vs,pos,new,explicit=False,entry="가져오기"):
        p,j,r,uid=doc(w,tag,raw);out=w/(tag+"수정.ons");control=w/(tag+"대조.ons")
        args=["replace-item",p,r,out,uid,str(vs[pos]),str(new)]
        if explicit:args.extend(["--at",str(pos+1)])
        expected=vs[:];expected[pos]=new
        prior=digest(p)
        prior_set=set(w.iterdir())
        plan=["preview-item",p,r,*args[4:]]
        receipt=json.loads(checked(EXE,*plan).stdout)
        assert set(w.iterdir())==prior_set and digest(p)==prior
        assert receipt==json.loads(checked(EXE,*args,"--expect",receipt["revision"]).stdout)
        assert receipt==dict(revision=read(out)["revision"],id=uid,position=pos+1,old=str(vs[pos]),new=str(new))
        assert receipt["revision"]!=r and digest(p)==prior
        new_doc=deepcopy(j);new_doc["revision"]=receipt["revision"]
        target=next(n for n in new_doc["nodes"] if n["id"]==uid)
        leaf=["integer",str(abs(new))]
        if new<0:leaf=["unary","-",leaf]
        target["attributes"]["value"][2][pos]=leaf
        assert new_doc==read(out)
        checked(BEFORE,"patch",p,r,control,uid,"value",wire(expected))
        assert out.read_bytes()==control.read_bytes()
        for tool in (BEFORE,EXE):
            assert json.loads(checked(tool,"go",out,entry).stdout)==expected
        a=w/(tag+"A.obc");b=w/(tag+"B.obc")
        checked(BEFORE,"build",out,a);checked(EXE,"build",out,b)
        assert a.read_bytes()==b.read_bytes()
        good[tag]=dict(items=len(vs),receipt=receipt,base=prior,package=digest(out),image=digest(a))
        return p,r,uid,out
    def source(v):return "1 함수 가져오기\n1-1 출력 목록<정수>\n1-2 반환 "+wire(v)
    seq=[13,814,13]
    for length in [1,2,3,24,97,127,128,129,260,512,1024]:
        values=rng.sample(range(-5000,5000),length)
        success("크기"+str(length),source(values),values,rng.randrange(length),-1000000-length)
    for i,s in enumerate([0,2]):
        success("반복"+str(i),source(seq),seq,s,-(10**140+1),True)
    success("큰수",source([10**140+1,-10**140,0]),[10**140+1,-10**140,0],1,10**140+3)
    success("상수","1 함수 조회\n1-1 출력 목록<정수>\n1-2 상수 수량 값:[-5,0,7]\n1-3 반환 수량",[-5,0,7],0,0,entry="조회")
    success("모듈","1 함수 조회 모듈:상점 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 [1,2,3]\n"
            "2 함수 주함수 모듈:입구 범위:공개\n2-1 출력 목록<정수>\n2-2 반환 상점::조회()",[1,2,3],1,99,entry="입구::주함수")
    p,r,uid,dest=success("기준",source(seq),seq,1,0)
    out=w/"없어야함.ons"
    reviewed=json.loads(checked(EXE,"preview-item",p,r,uid,"13","1","--at","1").stdout)["revision"]
    checked(EXE,"preview-item",p,r,uid,"13","1",fail="E_MULTIPLE")
    checked(EXE,"preview-item",p,r,uid,"13","1","--expect",reviewed,fail="E_ARGUMENT")
    for tag,code,values in [
        ("changedPosition","E_EXPECT",["13","1","--at","3","--expect",reviewed]),
        ("changedValue","E_EXPECT",["13","2","--at","1","--expect",reviewed]),
        ("forged","E_EXPECT",["814","1","--expect","0"*64]),
        ("twiceExpect","E_ARGUMENT",["814","1","--expect",reviewed,"--expect",reviewed]),
        ("duplicate","E_MULTIPLE",["13","1"]),("missing","E_MISSING",["99","2"]),
        ("prior","E_PRIOR",["814","0","--at","1"]),("same","E_SAME",["814","814"]),
        ("sameAt","E_SAME",["13","13","--at","3"]),("long","E_ARGUMENT",["814","1","--at","1","2"]),
        ("flags","E_ARGUMENT",["814","1","--pos","1"]),("short","E_ARGUMENT",["814"]),
        ("twice","E_ARGUMENT",["13","1","--at","1","--at","3"])]:
        result=refuse(tag,code,p,r,out,uid,*values)
        if code!="E_ARGUMENT":assert uid in result
    for j,n in enumerate(["0","4","-1","+2","02","2.0","4294967296","2x",""]):
        refuse("index"+str(j),"E_INDEX",p,r,out,uid,"814","1","--at",n)
    for j,n in enumerate(["01","+2","-0","1e3","true","１","１2","1.0","1,2","3+2","-","", "1\n2"]):
        for side,pair in enumerate([(n,"1"),("814",n)]):
            refuse(f"syntax{j}_{side}","E_PATCH",p,r,out,uid,*pair)
    for tag,code,inp,base,output,addr in [
        ("id","E_ID",p,r,out,fixed_id("missing")),("path","E_ID",p,r,out,"1-2"),
        ("declaration","E_PATCH",p,r,out,fixed_id("기준/1/1")),
        ("stale","E_REVISION",dest,r,out,uid),("digest","E_REVISION",p,"0"*64,out,uid),
        ("overwrite","E_IO",p,r,p,uid),("existing","E_IO",p,r,dest,uid),
        ("plain","E_PATCH",p.with_suffix(".omni"),r,out,uid)]:
        refuse(tag,code,inp,base,output,addr,"814","0")
    for k,raw,err in [
        ("식",source(seq).replace("814","814+0"),"E_PATCH"),
        ("계산",source(seq).replace("13,814","(13+0),814"),"E_PATCH"),
        ("빈칸",source([]),"E_MISSING"),
        ("중첩","1 함수 N\n1-1 출력 목록<목록<정수>>\n1-2 반환 [[814]]","E_PATCH"),
        ("다른형","1 함수 N\n1-1 출력 목록<글자>\n1-2 반환 [\"814\"]","E_PATCH"),
        ("스칼라","1 함수 N\n1-1 출력 정수\n1-2 반환 814","E_PATCH")]:
        x,_,base,addr=doc(w,k,raw);refuse(k,err,x,base,out,addr,"814","1")
    # The name of the entry exists, but executing it would fail. An edit only checks it.
    f,_,base,addr=doc(w,"미실행",source(seq)+"\n2 함수 중단\n2-1 출력 분수\n2-2 반환 1 / 0")
    checked(EXE,"replace-item",f,base,out,addr,"814","9")
    a=subprocess.run([EXE,"go",out,"중단"],capture_output=True)
    assert a.returncode and not a.stdout and b"E_" in a.stderr
    race=w/"동시.ons"
    def attempt(new):
        return subprocess.run([EXE,"replace-item",p,r,race,uid,"814",str(new)],capture_output=True)
    with ThreadPoolExecutor(max_workers=6)as pool:results=list(pool.map(attempt,range(61,67)))
    winner,=[i for i,v in enumerate(results)if not v.returncode]
    assert all(i==winner or (not v.stdout and b"E_IO" in v.stderr) for i,v in enumerate(results))
    assert json.loads(checked(EXE,"go",race,"가져오기").stdout)==[13,winner+61,13]
    assert not list(w.glob("*.omnis-*")) and digest(p)==good["기준"]["base"]
    return dict(binary=digest(EXE),good=good,bad=bad,concurrent=dict(written=1,refused=5),nonExecuting=True,previewed=len(good))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:data=test(Path(d))
    if "--record"in sys.argv:save("proof",data)
    assert get("proof")==data
    print("PASS",len(data["good"]),len(data["bad"]),data["concurrent"])
