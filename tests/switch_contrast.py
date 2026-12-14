"""Omnis library use and independent comparison of three one-bit circuits."""
from trial_contrast import *
from itertools import product
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
SEED=ROOT/"build/omnis.exe"
SWITCH=TOOLS/"두스위치.omni"
CLIENT=TOOLS/"스위치검사.omni"
ZIP=OUT/"OMNIS_스위치와구별입력_Windows-x64.zip"
FUNCS=["스위치::"+k for k in ("모두켬","하나이상","하나만")]
PORTS=list(product([0,1],repeat=2))
CASES=[[f"0b{x}",f"0b{y}"]for x,y in PORTS]
GUIDE="""옴니스 · 두 스위치와 세 가지 불빛

같은 두 스위치로 등을 켜는 세 가지 회로가 있습니다.
두 스위치를 모두 켜야 하는 등, 하나 이상 켜면 되는 등, 하나만 켜야 하는 등입니다.
네 가지 입력을 차례대로 00, 01, 10, 11이라 할 때, 몇 번째 입력을 사용하면 세 회로를 구별할 수 있을까요?

압축을 푼 곳에서 PowerShell 7.3 이상을 열어 아래 명령을 실행합니다. Windows x64용입니다.

./omnis.exe go 스위치검사.omni --lock 연결.lock --library 구별.ons --library 스위치.ons
./omnis.exe build 두스위치.omni 불빛.obc
./omnis.exe contrast 불빛.obc --fn 스위치::모두켬 --fn 스위치::하나이상 --fn 스위치::하나만 --case --arg 0b0 --arg 0b0 --case --arg 0b0 --arg 0b1 --case --arg 0b1 --arg 0b0 --case --arg 0b1 --arg 0b1

첫 번째 방법은 스위치검사.omni가 두 꾸러미를 불러 계산합니다. 두 번째 방법은 실행기에 내장된 비교 기능을 사용합니다.
모두 [2, 4]를 고릅니다. 01에서 순서대로 0, 1, 1이고 11에서 1, 1, 0이므로 세 조합이 다릅니다.
다른 프로젝트에서도 구별.ons의 구별 모듈을 가져와 고르기를 쓸 수 있습니다. 비교할 함수 개수와 같은 행에
속한 결과의 정수 번호를 한 줄씩 이어 붙인 표를 전달합니다. 행마다 같은 상태에는 같은 번호를 붙입니다.

회로 폴더에는 초기 옴니스 컴파일러가 만든 세 가지 Verilog 파일을 담았습니다. 같은 모듈 이름을
쓰므로 각 파일은 따로 검사합니다. 실행판은 소프트웨어로 비교하며 회로 변환 명령은 포함하지 않습니다.
모의실험으로 확인한 회로이며 실제 반도체 제작이나 동작 시점 검증은 포함하지 않습니다.
"""
def make(w,simulate):
    root=w/"kit";root.mkdir()
    for x in (EXE,SWITCH,CLIENT):shutil.copyfile(x,root/x.name)
    (root/"먼저읽기.txt").write_text(GUIDE,encoding="utf8",newline="\n")
    for name,tag,f in (("구별","a",checks.KERNEL),("스위치","b",SWITCH)):
        source=root/(name+".omni")
        source.write_text(prev.last.pin(f.read_text("utf8"),"omnis-library-107/"+tag,1,True),encoding="utf8",newline="\n")
        call("pack",source.with_suffix(".ons"),source,exe=EXE)
    call("lock",root/"연결.lock",root/"구별.ons","구별","선택기",root/"스위치.ons","스위치","불빛",exe=EXE)
    circuits=root/"회로";circuits.mkdir()
    emitted={}
    for j,entry in enumerate(FUNCS):
        dest=circuits/(entry.split("::")[1]+".v")
        call("build-circuit",SWITCH,entry,dest,exe=SEED)
        assert call("verify-circuit",root/"스위치.ons",entry,dest,exe=SEED)=="OK"
        net=json.loads(call("netlist",root/"스위치.ons",entry,exe=SEED))
        assert digest(dest)==net["sha256"] and net["logic"][0]["id"] and net["gates"]==1
        vals=[(a&b,a|b,a^b)[j]for a,b in PORTS]
        assert [call("sim-circuit",SWITCH,entry,*pins,exe=SEED)for pins in CASES]==[f"0b{i}"for i in vals]
        if simulate:
            test_hdl(w,dest,vals)
        emitted[entry]=dict(truth=vals,net=net)
    return root,emitted
def test_hdl(w,dest,vals):
    from test_clock import iv
    tb=w/"tb.v"
    tb.write_text("""module tb;
reg [1:0] p;
wire result;
integer i;
omnis dut (.in0(p[1]),.in1(p[0]),.out(result));
initial begin
    for (i=0;i<4;i=i+1) begin
        p=i;
        #1 $display("%b", result);
    end
end
endmodule
""",encoding="ascii")
    shutil.copyfile(dest,w/"gate.v")
    iv(w,"iverilog",["-B","-g2005","-s","tb","-o","out.vvp","gate.v","tb.v"])
    observed=iv(w,"vvp",["-M","out.vvp"])
    assert observed.split()==[str(x)for x in vals],observed
def run(w,pack=False,simulate=False):
    root,emitted=make(w,simulate)
    files={p.relative_to(root).as_posix():p.read_bytes()for p in root.rglob("*")if p.is_file()}
    if pack:
        with ZipFile(ZIP,"w")as z:
            for name,b in sorted(files.items()):
                z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)
    fresh=w/"새 폴더"
    with ZipFile(ZIP)as z:
        assert z.testzip() is None and sorted(z.namelist())==sorted(files)
        for k,v in files.items():assert z.read(k)==v
        z.extractall(fresh)
    results=[]
    for line in GUIDE.splitlines():
        if line.startswith("./"):
            p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",line],cwd=fresh,capture_output=True,timeout=40)
            assert not p.returncode and not p.stderr,p.stderr
            results.append(p.stdout.decode().strip())
    assert results[0]=="성공([2, 4])"
    doc=json.loads(results[2])
    assert doc["selected"]==[2,4] and doc["unresolved"]==[]
    for j,f in enumerate(FUNCS):
        assert [r["results"][j]["value"]for r in doc["rows"]]==["0b"+str(v) for v in emitted[f]["truth"]]
    return dict(seed=digest(SEED),compiler=digest(EXE),selected=doc["selected"],archive=digest(ZIP),cases=emitted,
                sources={k:digest(x)for k,x in (("iverilog",ROOT/".tools/iverilog/ucrt64/bin/iverilog.exe"),
                    ("vvp",ROOT/".tools/iverilog/ucrt64/bin/vvp.exe"))})
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        report=run(Path(d),"--build"in sys.argv,True)
    driver.sealed(OUT/"switch.json",report)
    print("PASS",report["selected"],report["archive"])
