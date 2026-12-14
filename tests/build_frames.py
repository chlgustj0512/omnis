"""Delegate RV64 call and frame planning to the embedded Omnis compiler component."""
from unittest.mock import patch
import sys
import build_widths as previous
import build_relocation as host
from build_constants import ROOT, digest, splice, execute

BASE=ROOT/"output/frames-0.23"
DEST=ROOT/"build/frames"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/frames"
SOURCE=INPUT/"함수호출.omni"
PROOF="78c7c4e8416c49e00de4fc90079b8dfae2f135befd6f1b1041c9b7afe6078915"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"폭과호출.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    vm=dest/"address_vm.c"
    updated=splice(vm.read_text("utf8"),"address_fn[9]={-1,-1,-1,-1,-1,-1,-1,-1,-1}",
                   "address_fn[11]={-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1}")
    check="""    address_fn[9]=find_callable("주소::함수틀");
    address_fn[10]=find_callable("주소::호출순서");
    for(int j=9;j<=10;j++) {
        Function *rule=functions+address_fn[j];
        int n=j==9?6:4;
        require_generator(rule->params==n && rule->result==expected &&
            rule->inputs[n-1]->declared==logic_pins);
        for(int k=0;k<n-1;k++) require_generator(rule->inputs[k]->declared==TY_INTEGER);
    }
    fold_require_pure(address_fn,11);"""
    updated=splice(updated,"    fold_require_pure(address_fn,9);",check)
    vm.write_bytes(updated.encode()+b"\n"+(INPUT/"frames_vm.inc").read_bytes())
    rv=dest/"rv64.inc"
    code=splice(rv.read_text("utf8"),"*constants; } RvLayout;","*constants; int entry[37]; } RvLayout;")
    code=splice(code,"static void rv_inst(",(INPUT/"frames.inc").read_text("utf8")+"\nstatic void rv_inst(")
    def section(start,end):
        i=code.index(start)
        return code[i:code.index(end,i)]
    code=splice(code,section("        case IR_CALL: {","        case IR_VARIANT:"),"""        case IR_CALL: rv_call_rule(e,i,h); break;
        case IR_RETURN:
            rv_abi_require(l->entry[4]==12*rv_checked(t));
            rv_get(e,l->entry[3],top);
            if(l->entry[4]) rv_ld(e,l->entry[4],flag+top);
            rv_epilogue(e); break;
""")
    code=splice(code,"e->operands=1+f->slots+f->iterators;","e->operands=l->entry[0];")
    code=splice(code,section("        for(int j=0;j<f->params;++j) {\n            rv_sd(e,A0",
                             "        for(int pc=0;pc<f->count;++pc) {"),"        rv_frame_inputs(e,f->params);\n")
    code=splice(code,section("        int cells=1+f->slots+f->iterators+f->stack_size;","        l->depth=om_alloc"),
                "        rv_frame_rule(f,l);\n")
    rv.write_bytes(code.encode())


def build(dest=DEST,source=SOURCE):
    stage(dest,source)
    def staged(d,s):
        assert d==dest and s==source and (d/"전체주소.omni").read_bytes()==combined(s)
    with patch.multiple(host,stage=staged,INPUT=dest):
        host.build(dest,source)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--stage" in sys.argv:
        stage()
    else:
        build()
