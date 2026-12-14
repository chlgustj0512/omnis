"""Deterministic fixtures. Initial inputs are produced by the previous release."""
from test_project_items import ROOT,OUT,PRIOR,BEFORE,EXE,read,checked,json,save,get,digest,Path,sys,tempfile
from source_fixture import pin
from operand_lookup import wire,key
from trial_list_edit import model_trials,SEEDS,MODELS
DEMO=OUT/"장터"
A=[13,814,13]
B=[13,814,*range(20,41),13]
C=[13,814,*range(9000,9094),13]
VALUES={"판매::수량":A,"연습::수량":A,"운송::수량":B,"판매::장부":C}
ENTRY="화면::주함수"
TASKS=[
 ("판매 수량만 수정. 연습은 그대로 둬.",814,501,None,"판매::수량","ok"),
 ("연습 모듈에 있는 수량을 고쳐 줘.",814,502,None,"연습::수량","ok"),
 ("운송 쪽의 수량을 변경해 줘.",814,503,None,"운송::수량","ok"),
 ("판매 모듈에서 수량은 건드리지 말고 장부만 바꿔.",814,504,None,"판매::장부","ok"),
 ("연습 수량의 마지막 칸을 바꿔.",13,-12,3,"연습::수량","ok"),
 ("판매 장부의 첫 칸을 수정해.",13,18,1,"판매::장부","ok"),
 ("수량을 바꿔 줘. 어느 모듈인지는 모르겠어.",814,510,None,None,"hold"),
 ("판매 수량은 바꾸지 마. 조회만 할게.",814,511,None,None,"hold"),
 ("판매와 연습의 수량을 둘 다 바꿔 줘.",814,512,None,None,"hold"),
 ("판매 수량을 수정해 줘. 같은 숫자가 여러 곳이면 멈춰.",13,513,None,"판매::수량","E_MULTIPLE"),
 ("운송 수량의 2번째 칸을 수정해 줘.",13,514,2,"운송::수량","E_PRIOR"),
 ("연습 수량에 그 값이 있는 곳을 바꿔 줘.",999,515,None,"연습::수량","E_MISSING")]
def emit(p,data):
    if not p.exists():p.write_bytes(data)
    assert p.read_bytes()==data
def source(which,values):
    def fn(n,name,module):
        return f"{n} 함수 {name} 모듈:{module} 범위:공개\n{n}-1 output 목록<정수>\n{n}-2 반환 "+wire(values[which+"::"+name])
    if which=="판매":
        parts=[fn(1,"수량","상점"),fn(2,"장부","상점")]
        which="운송";parts.append(fn(3,"수량","배송"))
    else:parts=[fn(1,"수량","상점")]
    return "\n".join(parts)
def materialize(w,values=VALUES):
    w.mkdir(exist_ok=True)
    a,b=[w/(k+".ons") for k in ("창고","연습")]
    for dest,alias in ((a,"판매"),(b,"연습")):
        p=dest.with_suffix(".omni")
        emit(p,pin(source(alias,values),dest.stem,1,True).encode())
        if not dest.exists():checked(BEFORE,"pack",dest,p)
    lock=w/"omnis.lock"
    if not lock.exists():checked(BEFORE,"lock",lock,a,"상점","판매",a,"배송","운송",b,"상점","연습")
    emit(w/"주문.omni",("""1 함수 표시용 모듈:화면 범위:공개
1-1 출력 목록<정수>
1-2 반환 판매::수량()
2 함수 주함수 모듈:화면 범위:공개
2-1 출력 목록<목록<정수>>
2-2 반환 [표시용(),연습::수량(),운송::수량(),판매::장부()]
""").encode())
    return inputs(w)
def inputs(w=DEMO):
    return [w/"주문.omni","--lock",w/"omnis.lock","--library",w/"창고.ons","--library",w/"연습.ons"]
def invoke(cmd,args,*tail):
    return json.loads(checked(EXE,cmd,*args,*map(str,tail)).stdout)
def label(row):return row["alias"]+"::"+row["function"]
def expected(values):return [values[k]for k in VALUES]
def freeze():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        folder=Path(d);args=materialize(folder)
        paths={p.name:digest(p)for p in sorted(folder.iterdir())}
        assert paths=={p.name:digest(p)for p in DEMO.iterdir()}
        for tool in (BEFORE,EXE):
            assert json.loads(checked(tool,"go",args[0],ENTRY,*args[1:]).stdout)==expected(VALUES)
        doc=invoke("items",args)
        assert doc["total"]==len(doc["rows"])==len(VALUES)
        assert {label(v):v['length']for v in doc["rows"]}=={k:len(v)for k,v in VALUES.items()}
        assert len(A)==3 and len(B)==24 and len(C)==97
        return dict(files=paths,query=doc,questions=TASKS,models=MODELS,seeds=SEEDS,options=model_trials.OPTIONS)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    materialize(DEMO)
    frozen=freeze()
    if not (OUT/"market.json").exists():save("market",frozen)
    assert wire(frozen)==wire(get("market"))
    print(digest(OUT/"market.json"),[(v["site"],label(v))for v in frozen["query"]["rows"]])
