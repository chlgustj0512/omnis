"""Exercise the actual VM, first-use CLI, stale references and hostile replies without AI."""
from trial_menu import OUT,EXE,ROOT,PRIOR,review,files,read,wire,json,Path,patch,digest,checked,save,get,sys,tempfile,shutil
import subprocess,itertools

def policy(w):
    raw=OUT/"편집순서.omni"
    image=OUT/"menu.obc"
    for i,binary in enumerate((EXE,PRIOR/"omnis.exe")):
        replay=w/f"again{i}.obc"
        checked(binary,"build",raw.name,replay,cwd=OUT)
        assert digest(replay)==digest(image)
    def expected(events):
        if len(events)>=4 or events.count("편집거절")>=2 or set(events)&{"종료","모름"}:return []
        lookups=[x for x in events if x.startswith("목록")]
        return review.MENU if lookups and lookups[-1]=="목록확인"else ["list","source","ask"]
    def query(events):
        menu=json.loads(checked(EXE,"run",image,review.ENTRY,"--arg",wire(events)).stdout)
        assert menu==expected(events)
        return menu
    examples=[dict(events=e,menu=query(e))for e in ([],["원문조회"],["목록확인"],["목록확인","목록미확인"],["편집거절"]*2,["종료"])]
    block=w/"batch.omni";out=w/"batch.obc"
    block.write_bytes(raw.read_bytes()+"""
2 함수 모아검사 모듈:편집순서 범위:공개
2-1 입력 묶음 종류:목록<목록<글자>>
2-2 출력 목록<목록<글자>>
2-3 변수 응답 종류:목록<목록<글자>> 값:[]
2-4 반복 방식:각각 모음:묶음 이름:사건들
2-4-1 바꾸기 대상:응답 값:목록.추가(응답,다음도구(사건들))
2-5 반환 응답
""".encode())
    checked(EXE,"build",block,out)
    alphabet=["원문조회","목록확인","목록미확인","편집거절","형식오류","종료","모름"]
    cases=[list(x)for n in range(5)for x in itertools.product(alphabet,repeat=n)]
    for j in range(0,len(cases),48):
        batch=cases[j:j+48]
        actual=json.loads(checked(EXE,"run",out,"편집순서::모아검사","--arg",wire(batch)).stdout)
        assert actual==list(map(expected,batch))
    return dict(digest=digest(image),examples=examples,histories=len(cases))

def check(w):
    data=policy(w)
    home=w/"장터"
    shutil.copytree(OUT/"장터",home)
    before=files(home)
    paths=[home/k for k in ("주문.omni","omnis.lock","창고.ons","연습.ons")]
    def fresh():return review.Review(paths[0],paths[1],paths[2:])
    args=["--source",paths[0],"--lock",paths[1],"--library",paths[2],"--library",paths[3],"--request","마지막 판매 13을 17로"]
    edit=dict(tool="edit",target="판매::수량",old=13,new=17,at=3)
    lookup=dict(tool="list")
    invalid=['{"tool":"ask","tool":"list"}',"NaN","null","{}","[1]","not json"," "*8193,
        wire(dict(edit,new=True)),wire(dict(edit,new=1.25)),wire(dict(edit,delta=1)),
        wire(dict(edit,old=1<<4096)),wire(dict(edit,target=7))]
    assert all(review.action(s)is None for s in invalid)
    def scripted(sequence):
        app=fresh()
        return app.run("검토",lambda m,s,i:dict(answer=wire(sequence[i])))
    early=scripted([dict(tool="source"),edit,edit])
    assert early["status"]=="rejected"and all(t["result"]=={"error":"E_ORDER"}for t in early["turns"][1:])
    assert scripted([lookup]*4)["status"]=="limit"
    assert scripted([dict(tool="ask")])["status"]=="ask"
    for bad in [dict(edit,old=11),dict(edit,target="기타::수량"),dict(edit,new=13),dict(edit,at=0)]:
        r=scripted([lookup,bad,edit])
        assert r["status"]=="review"and r["edits"]==2 and "error"in r["turns"][1]["result"]
    app=fresh()
    assert app.accept(lookup,app.tools())and "edit"in app.tools()
    doc=app.native("items",*app.args,"--context",1,128)
    for mode in ("partial-list","partial-values","duplicate","empty"):
        partial=json.loads(wire(doc))
        if mode=="partial-list":partial["moreSites"]=True
        if mode=="partial-values":partial["rows"][0]["moreValues"]=True
        if mode=="duplicate":partial["rows"][1]=partial["rows"][0]
        if mode=="empty":partial.update(rows=[],total=0)
        app=fresh()
        app.accept(lookup,app.tools())
        offered=app.tools()
        with patch.object(app,"native",return_value=partial):
            assert "error"in app.accept(lookup,offered)
        assert not app.refs and "edit"not in app.tools()
    for p in paths:
        app=fresh()
        app.accept(lookup,app.tools())
        offered=app.tools()
        a=p.read_bytes();p.write_bytes(a+b"\n")
        result=app.accept(edit,offered)
        assert result==dict(error="E_SNAPSHOT",status="stale")and not app.refs and not app.tools()
        p.write_bytes(a)
    def run(flags,stdin=""):
        p=subprocess.run([sys.executable,"-I","-X","utf8",OUT/"omnis_review.py",*flags],input=stdin.encode(),capture_output=True,timeout=30)
        assert not p.returncode and not p.stderr,(p.stdout,p.stderr)
        return [json.loads(s)for s in p.stdout.splitlines()]
    demo,=run(["--demo"])
    a,b,reviewed=run([*args,"--stdio"],wire(lookup)+"\n"+wire(edit)+"\n")
    assert demo==reviewed and not demo["saved"]and demo["status"]=="review"
    assert "edit"not in a["format"]["properties"]["tool"]["enum"]and b["format"]==review.SCHEMA
    assert a["messages"][1]["content"]==args[-1]and len(a["messages"])==2
    assert reviewed["proposal"]["change"]["new"]=="17"
    # Contract test only. No real prompt or project sent to an external address.
    with patch.object(review.http.client,"HTTPConnection")as connection:
        client=connection.return_value
        response=client.getresponse.return_value;response.status=200
        response.read.return_value=wire(dict(message=dict(content=wire(lookup)),prompt_eval_count=3,eval_count=4)).encode()
        assert review.local("llama3.1:8b",a["messages"],a["format"])==dict(answer=wire(lookup),input=3,output=4)
        connection.assert_called_once_with("127.0.0.1",11434,timeout=240)
        verb,uri,body,headers=client.request.call_args.args
        assert (verb,uri)==("POST","/api/chat")and json.loads(body)["format"]==a["format"]
        client.close.assert_called_once()
    assert files(home)==files(OUT/"장터")==before
    return dict(data,malformed=len(invalid),blockedEarly=2,recovered=4,stale=len(paths),badLookups=4,stdio=reviewed)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=check(Path(d))
    if "--record"in sys.argv:save("controls",r)
    assert r==get("controls")
    print("PASS",r["histories"],r["stale"],r["malformed"])
