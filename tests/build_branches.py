"""Replace byte counts at every conditional site with forward labels."""
from pathlib import Path
from unittest.mock import patch
import sys
import build_blocks as previous
from build_blocks import ROOT, digest, splice, execute

DEST=ROOT/"build/branches"
BASE=ROOT/"output/branches-0.23"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/branches"
SOURCE=INPUT/"조건이동.omni"
PROOF="f46711f2d966765c50dd8c4cc219b5fa4467cb1d2ad396b96b5710c3903a3ed1"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"도달과조건.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    def write(file,data):
        (dest/file).write_bytes(data.encode())
    def read(file):
        return (dest/file).read_text("utf8")
    vm=splice(read("address_vm.c"),'find_callable("주소::이동표")','find_callable("주소::연결표")')
    vm=splice(vm,"    require_generator(reply.tag==V_OK && result.length==(unsigned)count);\n    for(int i=0;i<count;++i) {",
              """    int expected_count=mode?2*count:count;
    require_generator(reply.tag==V_OK && result.length==(unsigned)expected_count);
    for(int i=0;i<expected_count;++i) {""")
    write("address_vm.c",vm)
    rel=read("relocation.inc")
    assert rel.count("typedef struct RvFixups {")==1
    write("relocation.inc",rel.split("typedef struct RvFixups {")[0]+(INPUT/"branches.inc").read_text("utf8"))
    rv=read("rv64.inc")
    rv=splice(rv,rv[rv.index("static void rv_j("):rv.index("static void rv_stop(")],"")
    edits=[
        ("rv_guard(RvEmit *e,int fn","rv_guard(RvEmit *e,enum RvTest fn"),
        ("rv_if(e,fn,a,b,12); rv_stop(e,reason);","RV_OVER(fn,a,b,rv_stop(e,reason));"),
        ("rv_if(e,1,T0,A0,12); rv_if(e,0,T1,A1,8); rv_addi(e,T2,0,2);",
         """RvLocal outer=rv_when(e,RV_DIFFERENT,T0,A0);
            RV_OVER(RV_SAME,T1,A1,rv_addi(e,T2,0,2));
            rv_here(e,&outer);"""),
        ("rv_if(e,0,T0,A0,8); rv_if(e,1,T1,A0,8); rv_addi(e,T2,0,2);",
         """RvLocal first=rv_when(e,RV_SAME,T0,A0);
            RvLocal second=rv_when(e,RV_DIFFERENT,T1,A0);
            rv_here(e,&first);
            rv_addi(e,T2,0,2);
            rv_here(e,&second);"""),
        ("rv_if(e,0,T0,0,16); rv_guard(e,1,T1,T0,RV_RANGE);",
         "RV_OVER(RV_SAME,T0,0,rv_guard(e,1,T1,T0,RV_RANGE));"),
        ("""if(t==TY_LOGIC) { rv_addi(e,T1,0,2); rv_if(e,0,T0,T1,8); }
                rv_i(e,0x13,T0,4,T0,1); rv_set(e,top,T0);""",
         """RvLocal unknown={0};
                if(t==TY_LOGIC) { rv_addi(e,T1,0,2); unknown=rv_when(e,RV_SAME,T0,T1); }
                rv_i(e,0x13,T0,4,T0,1);
                if(t==TY_LOGIC) rv_here(e,&unknown);
                rv_set(e,top,T0);"""),
        ("rv_if(e,0,12,0,20);\n            rv_epilogue(e);","RV_OVER(RV_SAME,12,0,rv_epilogue(e));"),
        ("    rv_resolve(&e);","    rv_branch_check(!fixups.pending);\n    rv_resolve(&e);")]
    for a,b,c in [("T0","T1","b"),("12","0","a"),("T0","0","a"),("T0","T1","c"),("T0","0","c")]:
        edits.append((f"rv_if(e,1,{a},{b},8); rv_goto(e,i->{c});",f"RV_OVER(RV_DIFFERENT,{a},{b},rv_goto(e,i->{c}));"))
    for old,new in edits:
        rv=splice(rv,old,new)
    rx=read("rv_exact.inc")
    for a,b in [
        ("rv_if(e,1,x,y,8); rx_jump(e,0,RX_##n,1);","RV_OVER(RV_DIFFERENT,x,y,rx_jump(e,0,RX_##n,1));"),
        ("rv_if(e,0,x,y,8); rx_jump(e,0,RX_##n,1);","RV_OVER(RV_SAME,x,y,rx_jump(e,0,RX_##n,1));"),
        ("rv_if(e,5,x,0,8); rx_jump(e,0,RX_##n,1);","RV_OVER(RV_AT_LEAST,x,0,rx_jump(e,0,RX_##n,1));"),
        ("rv_if(e,0,A1,0,8); rv_fields(e,FORM_I,115,0,0,0,0,1);","RV_OVER(RV_SAME,A1,0,rv_fields(e,FORM_I,115,0,0,0,0,1));"),
        ("rv_if(e,0,T0,T1,8); rv_j(e,0,loop);","RV_OVER(RV_SAME,T0,T1,rv_j(e,0,loop));"),
        ("rv_if(e,1,T1,0,12); QM(T2,0); QI(T1,0,1);","RV_OVER(RV_DIFFERENT,T1,0,QM(T2,0); QI(T1,0,1));"),
        ("rv_if(e,1,T1,0,12); rv_if(e,5,T2,T0,8); QM(T0,T2);",
         "RvLocal large=rv_when(e,RV_DIFFERENT,T1,0);\n    RV_OVER(RV_AT_LEAST,T2,T0,QM(T0,T2));\n    rv_here(e,&large);")]:
        rx=splice(rx,a,b)
    seed=ROOT/"src/seed"
    bits=splice((seed/"rv_bits.inc").read_text("utf8"),
                'rv_if(e,1,12,0,8);\n        rv_r(e,equal(op,"shift_left")?1:5,0,T2,T0,T1);',
                'RV_OVER(RV_DIFFERENT,12,0,rv_r(e,equal(op,"shift_left")?1:5,0,T2,T0,T1));')
    fixed=splice((seed/"rv_fixed.inc").read_text("utf8"),
                 "rv_if(e,0,12,0,8); rv_addi(e,T0,14,0);","RV_OVER(RV_SAME,12,0,rv_addi(e,T0,14,0));")
    for file,data in [("rv64.inc",rv),("rv_exact.inc",rx),("rv_fixed.inc",fixed),("rv_bits.inc",bits)]:
        for value,kind in [(0,"RV_SAME"),(1,"RV_DIFFERENT"),(5,"RV_AT_LEAST")]:
            data=data.replace(f"rv_guard(e,{value},",f"rv_guard(e,{kind},")
        assert "rv_if(" not in data and "rv_transfer(" not in data
        write(file,data)
    fields=splice(read("fields.inc"),r'''        putchar('}');''',r'''        if(item->format==FORM_B) {
            int fn=item->args[2];
            printf(",\"test\":\"%s\",\"next\":%u,\"skippedWords\":%d",
                   fn==0?"same":fn==1?"different":"atLeast",RV_ROM+4*(rv_first+i+1),item->args[5]/4-1);
        }
        putchar('}');''')
    write("fields.inc",fields)


def build(dest=DEST,source=SOURCE):
    stage(dest,source)
    def staged(d,s):
        assert d==dest and s==source and (d/"전체주소.omni").read_bytes()==combined(s)
    with patch.multiple(previous.parent,stage=staged,INPUT=dest):
        previous.parent.build(dest,source)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--stage" in sys.argv:
        stage()
    else:
        build()
