"""Build an offline replay of a real execution, not a hand-animated example."""
from pathlib import Path
from hashlib import sha256
import json
import sys
import tempfile
from check_encoding import (ROOT,BASE,BIN,LAYOUT,SECOND,DEST,driver,digest,execute,export,read,SAMPLE,segment)
from test_rv64 import uc, independent, R, UC_RISCV_REG_PC
import unicorn.riscv_const as const
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

VIEW=BASE/"OMNIS_명령따라가기.html"
TEMPLATE=Path(__file__).with_name("encoding.html")
ZIP=BASE/"OMNIS_기계어_Windows-x64.zip"
SCREEN=BASE/"screen.json"
REPORT=BASE/"kit.json"


def live(raw):
    machine=uc.Uc(uc.UC_ARCH_RISCV,uc.UC_MODE_RISCV64)
    machine.mem_map(R,(len(raw)+4095)&~4095,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
    machine.mem_write(R,raw)
    machine.mem_map(0x200000,0x20000,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
    regs=[getattr(const,"UC_RISCV_REG_X"+str(i)) for i in range(32)]
    frames=[]
    def capture(cpu,pc,size,context):
        assert size==4 and R<=pc<R+len(raw) and not pc%4
        frames.append((pc,[cpu.reg_read(r) for r in regs]))
    machine.hook_add(uc.UC_HOOK_CODE,capture)
    try:
        machine.emu_start(R,R+len(raw),timeout=4000000,count=5000)
    except uc.UcError as e:
        assert e.errno==uc.UC_ERR_INSN_INVALID
    else:
        raise AssertionError("Missing stop")
    end=machine.reg_read(UC_RISCV_REG_PC)
    assert frames[-1][0]==end and raw[end-R:end-R+4]==bytes.fromhex("73001000")
    assert frames[-1][1][10]==140
    def signed(x):
        return str(x if x<2**63 else x-2**64)
    record=[]
    for i,(pc,values) in enumerate(frames):
        following=frames[i+1][1] if i+1<len(frames) else values
        changed=[[j,signed(a),signed(b)] for j,(a,b) in enumerate(zip(values,following)) if a!=b]
        assert len(changed)<=1
        record.append(dict(i=(pc-R)//4,changes=changed))
    return record


def snapshot(w,tool,src):
    image=w/"test.elf"
    execute(tool,"build",src,image,"--rv64")
    raw=segment(image)
    stat=json.loads(execute(tool,"run-rv64",image,"--stats"))
    assert stat["value"]==independent(raw)[0]=="140"
    assert execute(tool,"go",src)=="140"
    records=live(raw)
    assert len(records)==stat["instructions"]
    rows=[]
    for n in range(1,(len(raw)+127)//128+1):
        r=json.loads(execute(tool,"explain-rv64","--page",n,src))
        assert r["map"]["sha256"]==sha256(raw).hexdigest()
        rows.extend(r["instructions"])
    assert r["words"]==len(rows)==len(raw)//4
    functions=r["map"]["functions"]
    for i,item in enumerate(rows):
        pc=item["pc"]
        assert pc==R+4*i and item["word"]==f"{int.from_bytes(raw[4*i:4*i+4],'little'):08x}"
        item.update(name="시작 준비",line=0,path="")
        for f in functions:
            if f["start"]<=pc<f["end"]:
                site=next((s for s in reversed(f["sites"]) if s["pc"]<=pc),f)
                item.update(name=f["name"],line=site["line"],path=site["path"])
    for frame in records:
        item=rows[frame["i"]]
        if frame["changes"]:
            assert item["fields"][1]==frame["changes"][0][0]
    rules=json.loads(execute(tool,"run",DEST/"fields.obc","주함수"))
    return dict(rows=rows,trace=records,stats=stat,source=src.read_text("utf-8-sig").splitlines(),
                forms=dict(zip("IRSJB",rules,strict=True)),sha256=r["map"]["sha256"])


def render(data):
    blob=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__PAYLOAD__",blob).encode()


def bundle(w):
    data=snapshot(w,BIN,SAMPLE)
    source,checker=export(w)
    assert digest(checker)==read(BASE/"layouts.json")["table"]["checker"]
    guide="""옴니스 · 연속 득점에서 140점이 나오기까지

먼저 OMNIS_명령따라가기.html을 여세요. 실측 기록을 담은 파일입니다.
진행 막대와 ‘다음 문장’으로 실제 실행 순서를 살펴볼 수 있습니다.
점수 계산과 기계어 생성을 다시 해 보려면 Windows x64 PowerShell에서 아래 명령을 실행하세요.

.\\omnis.exe go 연속득점.omni
.\\omnis.exe build 연속득점.omni 경기.elf --rv64
.\\omnis.exe verify-rv64 경기.elf 연속득점.omni
.\\omnis.exe run-rv64 경기.elf --stats

140점이 나옵니다. 경기.elf는 옴니스 시험 보드용입니다.
출력 이름이 이미 있으면 새 이름으로 지정하세요.

첫 페이지와 다음 페이지를 보는 방법입니다.

.\\omnis.exe explain-rv64 연속득점.omni
.\\omnis.exe explain-rv64 --page 2 연속득점.omni

첫 명령을 옴니스로 다시 조립할 수도 있습니다. PowerShell 7.3 이상에서 실행합니다.

.\\omnis.exe run 명령검산.obc 명령검산 --arg '"I"' --arg '[19,2,0,0,0,1088]'

성공(1140850963)은 16진수로 44000113입니다.
명령검산.omni에 배치 규칙과 필드별 검산 함수가 모두 들어 있습니다.
별도의 모델이나 외부 어셈블러는 필요하지 않습니다.
"""
    return {VIEW.name:render(data),"먼저읽기.txt":guide.encode(),"omnis.exe":BIN.read_bytes(),
            SAMPLE.name:SAMPLE.read_bytes(),source.name:source.read_bytes(),checker.name:checker.read_bytes()},data


def check(record=False):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        files,data=bundle(work)
        if record:
            if not VIEW.exists():
                VIEW.write_bytes(files[VIEW.name])
            if not ZIP.exists():
                with ZipFile(ZIP,"x") as archive:
                    for name,raw in sorted(files.items()):
                        archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),raw,compress_type=ZIP_DEFLATED)
        assert VIEW.read_bytes()==files[VIEW.name]
        kit=work/"옴니스 실습"
        with ZipFile(ZIP) as archive:
            assert archive.testzip() is None and sorted(files)==sorted(archive.namelist())
            assert all(archive.read(k)==v for k,v in files.items())
            archive.extractall(kit)
        exe=kit/"omnis.exe"
        assert snapshot(kit,exe,kit/SAMPLE.name)==data
        assert execute(exe,"verify-rv64",kit/"test.elf",kit/SAMPLE.name)=="140"
        assert execute(exe,"run",kit/"명령검산.obc","명령검산","--arg",'"I"',"--arg","[19,2,0,0,0,1088]")=="성공(1140850963)"
        meta=dict(zip=digest(ZIP),view=digest(VIEW),binary=digest(exe),files=sorted(files),
                  stats=data["stats"],executions=len(data["trace"]),words=len(data["rows"]),
                  visited=len(set(t["i"] for t in data["trace"])),sha256=data["sha256"])
        if record and not REPORT.exists():
            driver.sealed(REPORT,meta)
        assert meta==read(REPORT)
        return meta


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    print(check("--record" in sys.argv))
