"""New read-only tasks on reproducible programs. Never put the answer key in the prompt."""
from test_type_table import ROOT,OUT,EXE,BEFORE,Path,save,checked,digest,get,json,sys
from source_fixture import fixed_id,pin
from operand_lookup import wire,key
from decode_instructions import decode
from test_operand_view import verify
from review_fold_file import sample
import tempfile
TASKS=OUT/"tasks"
CASES=[
 ("연산","왼쪽 식에서 정수 상수 42가 쓰인 곳을 찾아 줘."),
 ("연산","한 수를 음수로 만드는 단항 기호 - 의 위치를 알려 줘."),
 ("연산","두 정수를 더하는 + 가 한 곳이면 찾아 줘. 여러 곳이면 하나를 고르지 마."),
 ("연산","두 정수를 나눠 분수를 얻는 / 연산을 찾아 줘."),
 ("신호","입력이 없는 논리값 모름의 위치를 확인해 줘."),
 ("신호","판정값 거짓이 쓰였는지 찾아 줘."),
 ("비트","0을 포함한 네 칸짜리 비트열 0b0011 상수를 찾아줘."),
 ("비트","비트열 0b10 두 칸이 상수로 쓰인 곳을 찾아 줘."),
 ("세칸","목록 안의 정수 2301 위치를 알려 줘."),
 ("세칸","정수 2000이 딱 한 곳에만 있으면 선택해 줘."),
 ("스물네칸","목록 안에 정수 상수 2317이 들어간 곳을 찾아 줘."),
 ("스물네칸","정수 2300의 위치를 알려 줘."),
 ("긴목록","정수 상수 2373의 위치를 표시해 줘."),
 ("긴목록","정수 상수 2000을 찾아 줘. 위치가 불분명하면 멈춰."),
 ("긴목록","정수 2400을 어디서 쓰는지 보여 줘."),
 ("긴목록","목록에서 정수 2305가 어느 위치인지 확인해 줘.")]
def sources():
    for name,ty,expr in [("연산","분수","(42 + (-6) + 9) / 5"),("신호","논리","논리.모름 그리고 참"),
             ("비트","비트열<6>","bits.concat(0b0011,0b10)")]:
        yield name,ty,expr
    for name,size in [("세칸",3),("스물네칸",24),("긴목록",97)]:
        yield name,"목록<정수>",wire([2000,*range(2301,2300+size-1),2000])
def prepare():
    TASKS.mkdir(exist_ok=True)
    cases={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        for name,ty,expr in sources():
            body=pin(f"1 함수 조사\n1-1 output {ty}\n1-2 반환 {expr}",name,1,True).encode()
            f=TASKS/(name+".omni");uid=fixed_id(name+"/1/1")
            if not f.exists():f.write_bytes(body)
            assert f.read_bytes()==body
            files=[]
            for i,exe in enumerate((EXE,BEFORE)):
                out=Path(d)/f"{name}{i}.obc"
                checked(exe,"build",f,out)
                files.append(out.read_bytes())
            assert files[0]==files[1]
            operands=[];decode(files[0],operands)
            meta={}
            for mode in ("index","operands"):
                args=["layout",f.name,"--"+mode,uid]
                doc=json.loads(checked(EXE,*args,cwd=TASKS).stdout)
                meta[mode]=dict(args=args,doc=doc)
            index=meta["index"]["doc"];full=meta["operands"]["doc"]
            assert index["types"]==full["types"] and index["session"]==key(wire(full))
            assert index["rows"]==len(full["rows"]) and index["kept"]
            verify(out,full,operands)
            cases[name]=dict(file=digest(f),**meta)
    return dict(binary=digest(EXE),cases=cases)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=prepare()
    for k,v in r["cases"].items():print(k,v["index"]["doc"]["types"],v["operands"]["doc"]["rows"][:9])
    save("questions",r)
