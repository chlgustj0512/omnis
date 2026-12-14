"""Build the next portable executable, leaving both earlier source trees sealed."""
import os
import subprocess
import tempfile
from pathlib import Path
import build_encoding as parent
from build_encoding import ROOT, SRC, BUILD, digest, splice
from check_encoding import execute

DEST=ROOT/"build/relocation"
BASE=ROOT/"output/relocation-0.23"
BIN=DEST/"omnis.exe"
PARENT=parent.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/relocation"
ADDRESS=INPUT/"주소계산.omni"


def stage(dest,source):
    assert digest(parent.BASE/"verification.json")=="6686886a037e1327f6b436c9a1b8ab96373132545c01fdfe69546fdedcd633a4"
    assert digest(PARENT)==digest(parent.BIN)
    parent.stage(dest,parent.LAYOUT)
    obj=dest/"relocation.obc"
    with tempfile.TemporaryDirectory(dir=ROOT/'tmp') as tmp:
        temp=Path(tmp)/obj.name
        execute(PARENT,'build',source,temp)
        obj.write_bytes(temp.read_bytes())
    def write(name,text):
        (dest/name).write_bytes(text.encode())
    write("address_id.h",f'#define RV_ADDRESS_ID "{digest(obj)}"\n')
    write("data.c",'''#include "logic_data.c"
static const unsigned char address_program[]={
#embed "relocation.obc"
};
const char *om_address_data(size_t *bytes) {
    *bytes=sizeof(address_program);
    return (const char *)address_program;
}
''')
    write("relocation.inc",(INPUT/"relocation.inc").read_text("utf8"))
    rv=(dest/"rv64.inc").read_text("utf8")
    for a,b in [
        ("int pc,operands;","int pc,operands,measured;\n    struct RvFixups *fixups;"),
        ('#include "fields.inc"','#include "fields.inc"\n#include "relocation.inc"'),
        ("""    int delta=target-e->pc;
    core_require(delta>=-1048576&&delta<1048576&&!(delta&3));
    rv_fields(e,FORM_J,0,rd,0,0,0,delta);""","    rv_transfer(e,0,rd,0,0,0,target);"),
        ("rv_fields(e,FORM_B,0,0,fn,a,b,skip);","rv_transfer(e,1,0,fn,a,b,e->pc+skip);"),
        ("l->start=e->pc;","rv_boundary(e,&l->start);"),
        ("l->offset[pc]=e->pc;","rv_boundary(e,l->offset+pc);"),
        ("l->offset[f->count]=e->pc;","rv_boundary(e,l->offset+f->count);"),
        ("    e.code=file+prefix;", """    rv_positions(&e);
    RvFixups fixups={.total=(int)size};
    e.fixups=&fixups;
    e.code=file+prefix;"""),
        ("core_require((unsigned)e.pc==size);","core_require((unsigned)e.pc==size);\n    rv_resolve(&e);\n    e.fixups=NULL;")]:
        rv=splice(rv,a,b)
    write("rv64.inc",rv)
    fields=(dest/"fields.inc").read_text("utf8")
    fields=splice(fields,"rv_witness+rv_rows++;","rv_witness+(index-rv_first);\n            rv_rows++;")
    fields=splice(fields,'fputs("]}",stdout);',r'''putchar(']');
        if(item->format==FORM_B || item->format==FORM_J)
            printf(",\"target\":%d",(int)(RV_ROM+4*(rv_first+i))+item->args[5]);
        putchar('}');''')
    fields=splice(fields,'fputs("],\\"map\\":",stdout);',
                  r'''printf("],\"addressRules\":\"%s\",\"map\":",RV_ADDRESS_ID);''')
    write("fields.inc",'#include "address_id.h"\n'+fields)


def build(dest=DEST,source=ADDRESS):
    stage(dest,source)
    exe=dest/'omnis.exe'
    zig=ROOT/".tools/zig-x86_64-windows-0.17.0/zig.exe"
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(ROOT/".tools/zig-cache/global"),
             ZIG_LOCAL_CACHE_DIR=str(ROOT/".tools/zig-cache/local"))
    flags=[zig,"cc","-target","x86_64-windows-gnu","-mcpu=x86_64","-Wall","-Wextra","-Werror","-pedantic","-O2","-g0"]
    obj=dest/"embedded.o"
    subprocess.run([*flags,"-std=c23","--embed-dir="+str(BUILD),"-I"+str(SRC),"-c",dest/"data.c","-o",obj],env=env,check=True)
    includes=["-I"+str(x) for x in (dest,SRC,ROOT/"src/seed",ROOT/"src/bootstrap/lower",ROOT/"src")]
    more=[SRC/(k+".c") for k in ("checker","checker_number","generator_number")]+[INPUT/"address_vm.c"]
    subprocess.run([*flags,"-s","-std=c11",*includes,"-DOMNIS_PORTABLE=1",dest/"compiler.c",*more,
                    ROOT/"src/seed/number.c",obj,"-municode","-lnormaliz","-lbcrypt","-o",exe],check=True,env=env)
    print(digest(exe))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    build()
