"""Negative tests include identical output for different inputs and requests."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
from stream_edit import ROOT,SRC,OUT,EXE,IMAGE,LINES,command,call,request,save,vectors

def check(d):
    src=d/"입력 파일.txt"
    dst=d/"새 파일.txt"
    base=b"a"*511+"👩🏽‍💻".encode()+b'\r\n'+b"b"*513
    src.write_bytes(base)
    args=request(src,512,1,"꽃")
    preview=call("plan",args)
    ticket=preview["ticket"]
    assert not dst.exists() and call("plan",args)==preview
    refused={}
    def reject(code,req=None,expected=ticket):
        before=src.read_bytes()
        call("save",args if req is None else req,dst,expected,fail=code)
        assert src.read_bytes()==before and not dst.exists() and not list(d.glob(".omnis-*"))
        refused[code]=refused.get(code,0)+1
    reject("E_ARGUMENT",expected="x"*64)
    reject("E_STREAM_STALE",expected="0"*64)
    reject("E_STREAM_STALE",request(src,512,1,"별"))
    # The name and the content of the original are independent preconditions.
    other=d/"다른 파일.txt";other.write_bytes(base)
    reject("E_STREAM_STALE",request(other,512,1,"꽃"))
    src.write_bytes(base.replace("👩".encode(),"👨".encode()))
    assert call("plan",args)["plan"]["outputSha256"]==preview["plan"]["outputSha256"]
    reject("E_STREAM_STALE")
    src.write_bytes(base)
    copy=call("plan",request(src,1,0,""))
    reject("E_STREAM_STALE",request(src,2,0,""),copy["ticket"])
    reject("E_ENTRY_DATA",[*args[:7],"500+12",*args[8:]])
    reject("E_STREAM_TYPE",args[:6])
    reject("E_STREAM_TYPE",[IMAGE,args[1],"문자::누적",*args[3:]])
    reject("E_STREAM_PROGRAM",[OUT/"구간편집.omni",*args[1:]])
    for i,k in ((0,0),(-1,1),(20,-1),(1028,0),(1027,1),(1026,2),(1,1027)):
        reject("E_RANGE",request(src,i,k,""))
    invalid=[b"\x80",b"\xc0\xaf",b"\xe0\x80\x80",b"\xed\xa0\x80",b"\xf4\x90\x80\x80",
             b"\xf5\x80\x80\x80",b"\xf0",b"\xf0\x9f",b"\xf0\x9f\x98",b"\xf0\x9f\x98a",b"\x00"]
    for prefix in (0,509,510,511,512,1535):
        for data in invalid:
            src.write_bytes(b"a"*prefix+data)
            reject("E_TEXT_NUL" if data==b"\0" else "E_UTF8")
    src.write_bytes(base)
    for target,reason in [(src,"E_STREAM_EXISTS"),(d/"이름.txt:다른표시","E_STREAM_PATH")]:
        call("save",args,target,ticket,fail=reason)
        assert src.read_bytes()==base and not list(d.glob(".omnis-*"))
    with src.open("r+b"):
        reject("E_FILE_GRANT")
    # Two writers want the same name. At most one file may be published.
    procs=[subprocess.Popen(command("save",args,dst,ticket),stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE) for i in range(2)]
    outputs=[p.communicate(timeout=60) for p in procs]
    assert sorted(p.returncode for p in procs)==[0,2]
    error=next(err for out,err in outputs if err)
    assert b"E_STREAM_EXISTS" in error or b"E_STREAM_PUBLISH" in error,error
    expected=b"a"*511+"꽃".encode()+b'\r\n'+b'b'*513
    assert dst.read_bytes()==expected and src.read_bytes()==base
    call("save",args,dst,ticket,fail="E_STREAM_EXISTS")
    call("verify",args,dst,ticket)
    call("verify",args,src,ticket,fail="E_STREAM_COPY")
    for data,code in ((b"c"+expected[1:],"E_STREAM_MISMATCH"),(expected[:-1],"E_STREAM_READ"),(expected+b'\0',"E_STREAM_MISMATCH")):
        dst.write_bytes(data)
        call("verify",args,dst,ticket,fail=code)
        assert dst.read_bytes()==data
    # A second, unrelated plugin maps arbitrary bytes to newline markers.
    lines=d/"줄 종류.txt"
    src.write_bytes(b'\xff'*511+b'\r\nX\rX\n\r\r\n\r')
    scan=[LINES,"준비","줄표시","완료","--read-file",src]
    key=call("plan",scan)["ticket"]
    call("save",scan,lines,key);call("verify",scan,lines,key)
    assert lines.read_bytes()==b"CRLF\nCR\nLF\nCR\nCRLF\nCR\n"
    original=(SRC/"줄표시.omni").read_text("utf8")
    def compile_case(name,data):
        file=d/(name+".omni")
        file.write_bytes(data.encode())
        binary=file.with_suffix(".obc")
        vectors.cli("build",file,binary,exe=EXE)
        return [binary,*scan[1:]]
    extra=(ROOT/"examples/tasks/화면닫기.omni").read_text("utf8").partition("3 함수 주함수")[0]
    extra="\n".join(str(int(line[0])+4)+line[1:] if line else "" for line in extra.splitlines())
    nested=compile_case("중첩",original.replace("2-2 반환 성공(거짓)",
            "2-2 상수 번호 값:전파(화면(닫힘:거짓))\n2-3 반환 성공(번호=0)")+extra+"\n")
    # A pure alternative entry with identical behavior must not inherit the ticket.
    same=compile_case("다른판본",original+'\n5 함수 같은준비\n5-1 출력 결과<판정,글자>\n5-2 반환 준비()\n')
    finish=compile_case("마지막거절",original.replace('성공("CRLF / CR / LF")','실패("E_END_TEST")'))
    wrong=compile_case("칸순서",original.replace("직전 종류:판정\n1-2 칸 글 종류:글자","글 종류:글자\n1-2 칸 직전 종류:판정"))
    dst=d/"실패시없어야함.txt"
    reject("E_FOLD_EFFECT",nested,key)
    reject("E_STREAM_TYPE",wrong,key)
    reject("E_END_TEST",finish,key)
    reject("E_STREAM_STALE",same,key)
    reject("E_STREAM_STALE",[same[0],"같은준비",*same[2:]],call("plan",same)["ticket"])
    return dict(rejected=refused,failedSavesWithoutFiles=sum(refused.values()),damagedCopies=3,
                simultaneousWriters=2,published=1,inputAsCopyRejected=True,immutableOriginal=True,
                unchangedOutputStaleRejected=True,existingDestinationKept=True,
                alternateStreamRejected=True,arbitraryBytesToLineLabels=6)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="변경 보호 ") as tmp:
        result=check(Path(tmp))
        save(OUT/"guards.json",result)
        print("PASS",result)
