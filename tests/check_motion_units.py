"""Physical dimensions across two libraries with no local anchors."""
from choices_lab import *
from check_units import fill
VELOCITY="""1 함수 속력 모듈:측정 범위:공개
1-1 입력 이동량 종류:정수
1-2 입력 간격 종류:정수
1-3 출력 분수
1-4 반환 이동량/간격"""
TRAVEL="""1 함수 거리 모듈:예측 범위:공개
1-1 입력 빠르기 종류:분수
1-2 입력 경과 종류:정수
1-3 출력 분수
1-4 반환 빠르기*경과"""
CONSUMER="""1 함수 이동 모듈:장면 범위:공개
1-1 입력 원거리 종류:정수
1-2 입력 원시간 종류:정수
1-3 입력 새시간 종류:정수
1-4 출력 분수
1-5 반환 화면::거리(경과:새시간,빠르기:기록::속력(간격:원시간,이동량:원거리))
"""
def create(p):
    p.mkdir();links=[]
    for i,(text,module,alias)in enumerate([(VELOCITY,"측정","기록"),(TRAVEL,"예측","화면")]):
        src=p/f"unit{i}.omni";pkg=src.with_suffix(".ons")
        src.write_bytes(last.pin(text,"dimensions/motion/"+str(i),1,True).encode())
        call("pack",pkg,src,exe=EXE)
        table=src.with_suffix(".units")
        call("units",pkg,"--template",table,exe=EXE)
        invoke("units",pkg,"--check",table,fail="E_UNIT_AMBIGUOUS")
        links.extend([pkg,module,alias])
    call("lock",p/"omnis.lock",*links,exe=EXE)
    (p/"program.omni").write_bytes(CONSUMER.encode())
    table=p/"app.units"
    call("project-units",*flags(p),"--template",table,exe=EXE)
    table.write_bytes(fill(table.read_text("utf8"),{'"원거리"':"m",'"원시간"':"s",'"새시간"':"s"," output":"m"}).encode())
def test(w):
    p=w/"motion"
    create(p);before=signature(p)
    args=adapter.project_args(p)
    result=invoke("project-units",*args)
    assert adapter.validate_graph(p,result,adapter.bindings(p))
    d=result["documents"];assert [doc["inferred"]for doc in d]==[0,3,3]
    inferred={(s["function"],s.get("name","result")):s["powers"] for doc in d[1:]for s in doc["sites"]}
    assert inferred=={("속력","이동량"):{"m":1},("속력","간격"):{"s":1},("속력","result"):{"m":1,"s":-1},
                      ("거리","빠르기"):{"m":1,"s":-1},("거리","경과"):{"s":1},("거리","result"):{"m":1}}
    images=[]
    for i,exe in enumerate((earlier.EXE,EXE)):
        image=w/f"motion{i}.obc"
        call("build",args[0],image,*args[1:7],exe=exe)
        assert call("run",image,"장면::이동","--arg","2","--arg","3","--arg","1",exe=exe)=="2/3"
        images.append(digest(image))
    assert images[0]==images[1]
    a=p/"app.units";old=a.read_bytes()
    a.write_bytes(old.replace(b" m #",b" s #",1))
    invoke("project-units",*args,fail="E_UNIT_MISMATCH")
    a.write_bytes(old.replace(b" s #",b" ? #"))
    invoke("project-units",*args,fail="E_UNIT_AMBIGUOUS")
    a.write_bytes(old)
    assert signature(p)==before
    return dict(documents=d,unchanged=before,result="2/3",image=images[0],binary=digest(EXE))
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=test(Path(d))
    if "--record"in sys.argv:driver.sealed(OUT/"motion.json",r)
    assert read(OUT/"motion.json")==r
    print("PASS 6 inferred sites, exact result and image parity")
