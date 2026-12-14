"""Add the OM-RV1 header writer to the verified address generator, separate from the reader."""
import sys
from unittest.mock import patch
import build_branches as previous
from build_branches import ROOT, digest, splice, execute

BASE=ROOT/"output/elf-0.23"
DEST=ROOT/"build/elf"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/elf"
SOURCE=INPUT/"실행머리.omni"
PROOF="8a08a1128d4b8cb41218027c5e3f330515f29a6f1d1f2228d1bfce98a250831d"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"조건과머리.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    def read(file):
        return (dest/file).read_text("utf8")
    def write(file,data):
        (dest/file).write_bytes(data.encode())
    vm=splice(read("address_vm.c"),"address_fn[3]={-1,-1,-1}","address_fn[4]={-1,-1,-1,-1}")
    vm=splice(vm,"    fold_require_pure(address_fn,3);",'''    address_fn[3]=find_callable("주소::실행머리");
    Function *hdr=functions+address_fn[3];
    require_generator(hdr->params==2 && hdr->result==expected &&
        hdr->inputs[0]->declared==TY_INTEGER && hdr->inputs[1]->declared==logic_pins);
    fold_require_pure(address_fn,4);''')
    write("address_vm.c",vm+"\n"+(INPUT/"header_vm.inc").read_text("utf8"))
    rv=read("rv64.inc")
    write("rv64.inc",splice(rv,rv[rv.index("static void rv_header("):rv.index("static void rv_word(")],
                            (INPUT/"header.inc").read_text("utf8")+"\n"))
    board=(ROOT/"src/seed/rv_board.inc").read_text("utf8")
    board=splice(board,"        unsigned char expected[RV_ELF];\n","")
    board=splice(board,"bytes-=RV_ELF; rv_header(expected,bytes);\n        if(memcmp(expected,rom,RV_ELF))",
                 "bytes-=RV_ELF;\n        if(!rv_header_valid(rom,bytes))")
    write("rv_board.inc",board)
    entry="stage/bootstrap/lower/expr_link.c"
    write(entry,splice(read(entry),"omnis-build run-rv64 파일",r"omnis-build inspect-rv64 파일.elf\nomnis-build run-rv64 파일"))
    # The embedded expression VM has its own old seed driver. Board file
    # commands must use the current compiler's independent header reader.
    main="int wmain(int argc,wchar_t **argv) {"
    write("compiler.c",splice(read("compiler.c"),main,main+"""
    int inspect=argc==3 && !wcscmp(argv[1],L"inspect-rv64");
    if(inspect || ((argc==3 || (argc==4 && !wcscmp(argv[3],L"--stats"))) && !wcscmp(argv[1],L"run-rv64"))) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        const char *path=utf8(argv[2]);
        int result=inspect?rv_inspect_image(path):rv_run(path,argc==4,NULL,NULL,0);
        if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","보드 결과를 출력하지 못했습니다.");
        return result;
    }"""))


def build(dest=DEST,source=SOURCE):
    stage(dest,source)
    def staged(d,s):
        assert d==dest and s==source and (d/"전체주소.omni").read_bytes()==combined(s)
    parent=previous.previous.parent
    with patch.multiple(parent,stage=staged,INPUT=dest):
        parent.build(dest,source)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--stage" in sys.argv:
        stage()
    else:
        build()
