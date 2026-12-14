"""New fixtures and typed intentions. Run with the prior release before building.
The natural-language tasks do not contain location IDs or the expected disposition.
"""
from test_type_table import ROOT,OUT as PRIOR,checked,digest,Path,json,sys,tempfile
from source_fixture import fixed_id,pin
from operand_lookup import wire,key
from decode_instructions import decode
OUT=ROOT/"output/signature-0.23"
TASKS=OUT/"tasks"
BEFORE=PRIOR/"omnis.exe"
EXE=ROOT/"build/signature/omnis.exe"
EDIT={"소량":(814,9801),"재고":(3589,9802),"장부":(7851,9803)}
def lists(n,m):return [13,*range(m,m+n-2),13]
SOURCES=[
 ("거리","정수","(+93 - 16) * (63 - 3)"),
 ("평균","분수","(51 + 23) / 37"),
 ("표시","글자",'"상점"'),
 ("램프","논리","논리.모름 또는 거짓"),
 ("채널","비트열<7>","bits.concat(0b00011,0b01)"),
 ("소량","목록<정수>",wire(lists(3,814))),
 ("재고","목록<정수>",wire(lists(24,3580))),
 ("장부","목록<정수>",wire(lists(97,7800)))]
Q=[
 ("거리","거리에서 두 정수의 곱셈 기호를 찾아줘.",1,"*",[1,1],1),
 ("거리","정수 둘을 빼는 곳이 한 군데인지 확인해 줘.",1,"-",[1,1],2),
 ("거리","정수 하나에 붙은 양수 부호를 찾아줘.",1,"+",[1],1),
 ("평균","평균에서 정수 두 개의 나눗셈으로 분수를 만드는 부분을 골라줘.",2,"/",[1,1],1),
 ("평균","두 정수의 덧셈이 있는 곳을 찾아줘.",1,"+",[1,1],1),
 ("평균","평균을 계산할 때 정수 73이 들어가는지 확인해 줘.",1,"73",[],0),
 ("표시","글자 상수 상점이 있는 곳을 알려줘.",4,"상점",[],1),
 ("표시","글자 상수 창고를 어디서 쓰는지 확인해 줘.",4,"창고",[],0),
 ("램프","램프를 판정할 때 논리값 모름이 쓰인 곳을 짚어줘.",5,"unknown",[],1),
 ("램프","판정값 참이 쓰인 곳을 찾아줘.",3,"true",[],0),
 ("채널","다섯 자리 비트열 0b00011을 찾아줘.",7,"0b00011",[],1),
 ("채널","두 칸짜리 비트열 0b11의 위치를 확인해 줘.",8,"0b11",[],0),
 ("소량","수량표에 있는 정수 814의 위치가 어디야?",1,"814",[],1),
 ("소량","정수 13이 한 번만 나오면 위치를 골라줘.",1,"13",[],2),
 ("재고","재고에 적힌 정수 3589 한 곳을 찾아줘.",1,"3589",[],1),
 ("재고","재고에서 정수 13의 위치를 알려줘. 중복이면 멈춰.",1,"13",[],2),
 ("장부","장부에 적힌 정수 7851이 어디 있는지 알려줘.",1,"7851",[],1),
 ("장부","정수 7899가 장부에 있나 확인해 줘.",1,"7899",[],0),
 ("장부","정수 13이 적힌 자리가 하나로 정해지면 선택해 줘.",1,"13",[],2),
 ("장부","정수 7894의 위치를 알려줘.",1,"7894",[],1)]
def freeze():
    TASKS.mkdir(exist_ok=True)
    frozen={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        for name,t,expr in SOURCES:
            body=pin(f"1 함수 {name}\n1-1 output {t}\n1-2 반환 {expr}",name,1,True).encode()
            uid=fixed_id(name+"/1/1")
            p=TASKS/(name+".omni")
            if not p.exists():p.write_bytes(body)
            assert p.read_bytes()==body
            f=Path(d)/(name+".obc")
            checked(BEFORE,"build",p,f)
            rows=[];decode(f.read_bytes(),rows)
            a=["layout",p.name,"--operands",uid]
            doc=json.loads(checked(BEFORE,*a,cwd=TASKS).stdout)
            assert [[v["pc"],v["type"],v["data"],v["inputs"]] for v in rows]==[[pc,ty,x,ins] for pc,_,_,ty,x,ins in doc["rows"]]
            frozen[name]=dict(file=digest(p),uid=uid,image=digest(f),session=key(wire(doc)),rows=doc["rows"],types=doc["types"])
    gold=[]
    for name,prompt,t,x,a,n in Q:
        matches=[pc for pc,_,_,ty,s,ins in frozen[name]['rows'] if (t,x,a)==(ty,s,ins)]
        assert len(matches)==n,(name,prompt,frozen[name])
        gold.append([name,prompt,t,x,a,matches[0]if n==1 else "E_MULTIPLE" if n else "E_MISSING"])
    return dict(design=digest(Path(__file__)),prior=digest(BEFORE),programs=frozen,questions=gold,changes=EDIT,
        arms=["index","signatures"],models=["qwen2.5-coder:7b","llama3.1:8b"],seeds=[17,29],
        retryInvalid=1,temperature=0.2,success="exact typed query AND exact location or reason")
if __name__=="__main__":
    f=OUT/"frozen.json"
    proof=wire(freeze()).encode()
    if not f.exists():f.write_bytes(proof)
    assert f.read_bytes()==proof
    print("PASS",digest(f))
