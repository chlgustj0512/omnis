"""Design cases and independent rebuild oracles, shared by tests and trials."""
from unittest.mock import patch
from pathlib import Path
import sys,shutil,json,random,tempfile
import trial_rebind as before
import rebind_fixture as fixture
from check_units import call,pin,digest,ROOT
from check_measured import terms,encode

OUT=ROOT/"output/callflow-0.23"
EXE=OUT/"omnis.exe"
IMAGE=OUT/"callflow.obc"
SOURCE=ROOT/"src/tools/호출계산.omni"
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_callflow as client
assert client.ui.HERE==OUT and client.ui.editor.beh.ui.HERE==OUT
assert before.ui.editor.choose!=client.ui.editor.choose

def layout(c,v):
    shape=c["shape"]
    if shape not in ("chain","nested","locals","curve","dual"):return fixture_layout(c,v)
    a,b,d=v
    root=c["func"]
    lines=[]
    mapping={}
    def fn(i,name,rows):
        lines.extend([f"{i} 함수 {name} 모듈:규정"+(" 범위:공개"if name==root else ""),
                      f"{i}-1 입력 수 종류:정수",f"{i}-2 출력 정수"])
        for j,(s,slots)in enumerate(rows,3):
            lines.append(f"{i}-{j} "+s)
            if slots:mapping[f"{i}-{j}"]=[(k,0)for k in slots]
    if shape=="dual":
        fn(1,"단계합",[(f"반환 수*{a}+{b}",[0,1])])
        fn(2,root,[(f"반환 단계합(수:수)+{d}",[2])])
    elif shape=="locals":
        fn(1,"단계합",[(f"상수 배율 값:{a}",[0]),("변수 부분합 종류:정수 값:수*배율",[]),
                    (f"바꾸기 대상:부분합 값:부분합+{b}",[1]),("반환 부분합",[])])
        fn(2,root,[("상수 소계 값:단계합(수:수)",[]),(f"반환 소계-{d}",[2])])
    elif shape=="nested":
        fn(1,"수량값",[(f"반환 {a}*수",[0])])
        fn(2,"단계합",[(f"반환 {b}+수량값(수:수)",[1])])
        fn(3,root,[(f"반환 단계합(수:수)-{d}",[2])])
    else:
        fn(1,"단계합",[(f"반환 {'수*수'if shape=='curve'else '수'}*{a}",[0])])
        fn(2,root,[(f"반환 단계합(수:수)+{b}-{d}",[1,2])])
    return "\n".join(lines),mapping

fixture_layout=fixture.layout
def expected(c,values,x):
    shape={"dual":"two","curve":"square"}.get(c["shape"],c["shape"])
    return fixture_expected(dict(c,shape=shape),values,x)
fixture_expected=fixture.expected

def build(p,c):
    with patch.multiple(fixture,layout=layout,expected=expected,EXE=EXE):
        fixture.build(p,c)

def grade(actor,c,receipt,w,run):
    # The old oracle assumed the literal owner was the public function. Check
    # the real owner from independent source layout, then reuse its byte-for-byte
    # package reconstruction, lock, original app, unit, async and scope checks.
    if receipt:
        change=receipt["change"]
        source=layout(c,c["values"][0])[0]
        number=change["statement"]["path"].split("-")[0]
        owner,=[s.split()[2]for s in source.splitlines()if s.startswith(number+" 함수 ")]
        assert owner==change["function"]
        receipt=dict(receipt,change=dict(change,function=c["func"]))
    with patch.multiple(fixture,layout=layout,expected=expected,EXE=EXE):
        return fixture.grade(actor,c,receipt,w,run)

def episode(p,w,c,arm,model,respond):
    assert arm in ("current","flow")
    api=client.ui if arm=="flow"else before.ui
    with patch.multiple(before,ui=api,grade=grade),patch.object(client.editor,"read_request",client.app.original):
        return before.episode(p,w,c,arm,model,respond)

def make_demo(folder,helper="수*9",body="도우미(수:수)+9",extra="",plain=False):
    folder.mkdir()
    c=dict(func="참가비",roles=["정규반수강료","체험반수강료"],names=["봄빛","여름빛"],variant=1)
    source=folder/"program.omni"
    source.write_bytes(fixture.program(c))
    lock=folder/"omnis.lock"
    args=[]
    for i,n in enumerate(c["names"],1):
        lib=folder/f"unit{i}.ons"
        src=lib.with_suffix(".omni")
        code=f"""1 함수 도우미 모듈:규정
1-1 입력 수 종류:정수
1-2 출력 정수
1-3 반환 {helper}
2 함수 참가비 모듈:규정 범위:공개
2-1 입력 수 종류:정수
2-2 출력 정수
2-3 반환 {body}
{extra if i==1 else ''}"""
        src.write_bytes(pin(code,"flow/"+str(i),1,True).encode())
        call("pack",lib,src,exe=EXE)
        args.extend([lib,"규정",n])
    call("lock",lock,*args,exe=EXE)
    if not plain:(folder/"terms.json").write_bytes(encode(terms(folder)))
    return folder

SHARED="""3 함수 남은반 모듈:규정 범위:공개
3-1 입력 수 종류:정수
3-2 출력 정수
3-3 반환 도우미(수:수)"""
Q="정규반 수강단가 9원을 14원으로 바꿔 줘."
