"""Bounded offline explanation of taken and untaken transfers, backed by execution."""
from pathlib import Path
from unittest.mock import patch
import sys, tempfile
import package_encoding as parent
from build_relocation import ROOT,BASE,BIN,DEST,ADDRESS,digest,execute,splice
from check_encoding import SAMPLE,driver,read

VIEW=BASE/"OMNIS_주소따라가기.html"
ZIP=BASE/"OMNIS_주소계산_Windows-x64.zip"
SCREEN=BASE/"screen.json"
REPORT=BASE/"kit.json"


def render(data):
    html=original_render(data).decode()
    html=splice(html,"다섯 번 연속 득점하면 왜 140점일까?","옴니스는 어디로 이동할까?")
    html=splice(html,"10 + 10 + 30 + 40 + 50 = 140",
                "‘다음 이동 후보’로 건너뛰고, 명령에 적힌 도착지와 실제 다음 위치를 비교해 보세요.")
    html=splice(html,'<button id="end">',
                '<button id="transfer">다음 이동 후보</button><button id="reverse">다음 역방향 이동</button><button id="end">')
    html=splice(html,'<div id="path"></div>','<div id="path"></div><p id="destination" aria-live="polite"></p>')
    html=splice(html," const row=data.forms",r""" const distance=r.fields[5],dest=$('destination');
 if(r.target!==undefined){
   const reached=next&&next.pc===r.target;
   const message=r.form==='J'?'도착지로 이동':r.target===r.pc+4?'도착지와 다음 명령이 같음':reached?'조건이 맞아 이동':'조건이 달라 바로 다음 명령 실행';
   dest.textContent=hex(r.pc)+(distance<0?' − ':' + ')+Math.abs(distance)+'바이트 → '+hex(r.target)+' · '+message;
 }else dest.textContent='';
 for(const id of ['transfer','reverse']){
   const i=seq.findIndex((s,k)=>k>pos&&word(k).target!==undefined&&(id==='transfer'||
     (k<last&&word(k+1).pc===word(k).target&&word(k).fields[5]<0)));
   $(id).disabled=i<0;$(id).onclick=()=>show(i);
 }
 const row=data.forms""")
    return html.encode()


def bundle(w):
    with patch.multiple(parent,BIN=BIN,DEST=DEST,BASE=BASE,VIEW=VIEW,
                        export=lambda folder:parent_export(folder,BIN),render=render):
        files,data=original_bundle(w)
    assert sum("target" in r for r in data["rows"])==27
    for r in data["rows"]:
        if "target" in r:
            assert r["target"]==r["pc"]+r["fields"][5]
    files[ADDRESS.name]=ADDRESS.read_bytes()
    files["주소계산.obc"]=(DEST/"relocation.obc").read_bytes()
    files["먼저읽기.txt"]=files["먼저읽기.txt"].replace("OMNIS_명령따라가기".encode(),"OMNIS_주소따라가기".encode())+r"""
‘다음 이동 후보’는 조건 검사 또는 점프 명령에 멈춥니다.
‘다음 역방향 이동’은 실제로 낮은 주소로 이동한 곳만 찾습니다.
출발과 도착은 16진수 주소로, 거리는 10진수 바이트로 표시합니다.

계산기를 별도로 실행해 볼 수 있습니다.
.\omnis.exe run 주소계산.obc 주소::위치표 --arg 8 --arg '[0,3,4]'
.\omnis.exe run 주소계산.obc 주소::이동표 --arg 32 --arg '[0,12,4,1,8,28]'

위치표는 시작 주소 8과 각 구간의 명령 수를 받아 성공([8, 20, 36])을 냅니다.
이동표는 파일 안에서 쓸 크기 32와 [종류, 출발, 도착] 묶음을 받습니다.
0은 점프이고 1은 조건부 이동입니다. 위 결과는 성공([-8, 20])입니다.
""".encode()
    return files,data


parent_export=parent.export
original_bundle=parent.bundle
original_render=parent.render


def check(record=False):
    with patch.multiple(parent,BASE=BASE,BIN=BIN,DEST=DEST,VIEW=VIEW,ZIP=ZIP,
                        SCREEN=SCREEN,REPORT=REPORT,bundle=bundle):
        result=parent.check(record)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        with parent.ZipFile(ZIP) as z:
            z.extractall(w)
        execute(w/"omnis.exe","build",w/ADDRESS.name,w/"rebuilt.obc")
        assert digest(w/"rebuilt.obc")==digest(w/"주소계산.obc")
        assert execute(w/"omnis.exe","run",w/"주소계산.obc","주소::위치표","--arg",8,
                       "--arg","[0,3,4]")=="성공([8, 20, 36])"
        assert execute(w/"omnis.exe","run",w/"주소계산.obc","주소::이동표","--arg",32,
                       "--arg","[0,12,4,1,8,28]")=="성공([-8, 20])"
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv))
