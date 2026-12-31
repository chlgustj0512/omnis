"""Produce verified source spans in Omnis; count guest instructions only on demand."""
from unittest.mock import patch
import sys
import build_elf as previous
from build_elf import ROOT, digest, splice, execute

BASE=ROOT/"output/profile-0.23"
DEST=ROOT/"build/profile"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/profile"
SOURCE=INPUT/"원문구간.omni"
PROOF="d04317f1b4142b6fde62cf331112ebdf8d91a692fb370f59de2b993fee5ebc08"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"머리와원문.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    def read(file):
        return (dest/file).read_text("utf8")
    def write(file,data):
        (dest/file).write_bytes(data.encode())
    vm=splice(read("address_vm.c"),"address_fn[4]={-1,-1,-1,-1}","address_fn[5]={-1,-1,-1,-1,-1}")
    vm=splice(vm,"    fold_require_pure(address_fn,4);",'''    address_fn[4]=find_callable("주소::원문표");
    Function *site=functions+address_fn[4];
    require_generator(site->params==2 && site->result==expected &&
        site->inputs[0]->declared==TY_INTEGER && site->inputs[1]->declared==logic_pins);
    fold_require_pure(address_fn,5);''')
    write("address_vm.c",vm+"\n"+(INPUT/"origin_vm.inc").read_text("utf8"))
    rv=read("rv64.inc")
    marker="static void rv_map(RvEmit *e) {"
    rv=splice(rv,marker,(INPUT/"origins.inc").read_text("utf8")+"\n"+marker+"""
    RvTrace trace=rv_trace_plan(e);
    int at=0;""")
    old=rv[rv.index("        const CoreInst *prev=NULL;"):rv.index('        fputs("]}",stdout);',rv.index(marker))]
    rv=splice(rv,old,r'''        int comma=0;
        while(at<trace.length && trace.rows[at].first<l->offset[f->count]) {
            const RvRange *row=trace.rows+at++;
            if(!row->instruction) continue;
            rv_origin_require(row->fn==k);
            if(comma++) putchar(',');
            printf("{\"pc\":%u,",RV_ROM+row->first);
            print_origin(row->instruction->source,row->instruction->line);
            putchar('}');
        }
''')
    write("rv64.inc",rv)
    board="static RvTrace rv_record;\n"+read("rv_board.inc")
    board=splice(board,'        rv_debug=e.functions;',"""        if(rv_profile) rv_record=rv_profile_begin(&e);
        rv_debug=e.functions;""")
    board=splice(board,'        uint32_t w=(uint32_t)rv_read(rom+(pc-RV_ROM),4);',"""        if(rv_record.visits) rv_record.visits[(pc-RV_ROM)/4]++;
        uint32_t w=(uint32_t)rv_read(rom+(pc-RV_ROM),4);""")
    board=splice(board,'    if(stats) {',"""    if(rv_record.visits) rv_profile_end(&rv_record,value,count,stack,switches);
    else if(stats) {""")
    write("rv_board.inc",board)
    entry="stage/bootstrap/lower/expr_link.c"
    write(entry,splice(read(entry),"omnis-build verify-rv64 파일",
        r"omnis-build profile-rv64 파일.elf|파일.bin 원본 [시작함수] [연산 옵션] [--lock 잠금 --library 패키지]\nomnis-build verify-rv64 파일"))
    main="int wmain(int argc,wchar_t **argv) {"
    write("compiler.c",splice(read("compiler.c"),main,main+"""
    if(argc>=2 && !wcscmp(argv[1],L"profile-rv64")) {
        if(argc<4 || !*argv[2] || !*argv[3] || !wcsncmp(argv[2],L"--",2) || !wcsncmp(argv[3],L"--",2)) {
            SetConsoleOutputCP(CP_UTF8);
            om_fail("E_ARGUMENT","profile-rv64 파일 원본 [함수]를 지정하세요.");
        }
        rv_profile=1;
        argv[1]=L"verify-rv64";
        return previous_board_main(argc,argv);
    }"""))


def build(dest=DEST,source=SOURCE):
    stage(dest,source)
    def staged(d,s):
        assert d==dest and s==source and (d/"전체주소.omni").read_bytes()==combined(s)
    parent=previous.previous.previous.parent
    with patch.multiple(parent,stage=staged,INPUT=dest):
        parent.build(dest,source)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--stage" in sys.argv:
        stage()
    else:
        build()
