"""Delegate RV64 integer widths to the embedded Omnis compiler component."""
from unittest.mock import patch
import sys
import build_arithmetic as previous
import build_relocation as host
from build_constants import ROOT, digest, splice, execute

BASE=ROOT/"output/widths-0.23"
DEST=ROOT/"build/widths"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/widths"
SOURCE=INPUT/"고정폭.omni"
PROOF="9f4c5bcd6df325e62f2d69cf689bbebe7c79d749720e9727c6afcf7b849f9d4e"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"연산과고정폭.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    vm=dest/"address_vm.c"
    updated=splice(vm.read_text("utf8"),"address_fn[7]={-1,-1,-1,-1,-1,-1,-1}",
                   "address_fn[9]={-1,-1,-1,-1,-1,-1,-1,-1,-1}")
    check="""    address_fn[7]=find_callable("주소::두칸산술");
    address_fn[8]=find_callable("주소::폭맞춤");
    for(int i=7;i<=8;i++) {
        Function *rule=functions+address_fn[i];
        require_generator(rule->params==3 && rule->result==expected &&
            rule->inputs[0]->declared==(i==7?TY_TEXT:TY_INTEGER) &&
            rule->inputs[1]->declared==TY_INTEGER && rule->inputs[2]->declared==TY_INTEGER);
    }
    fold_require_pure(address_fn,9);"""
    updated=splice(updated,"    fold_require_pure(address_fn,7);",check)
    vm.write_bytes(updated.encode()+b"\n"+(INPUT/"width_vm.inc").read_bytes())
    signatures=INPUT/"width_signatures.inc"
    assert digest(signatures)=="e948921774c3805009fc71f7fa86bd0c7f3410f3865bf11d2bf8e0ede483d625"
    (dest/signatures.name).write_bytes(signatures.read_bytes())
    rv=dest/"rv_fixed.inc"
    code=rv.read_text("utf8")
    pair=code[code.index("static void rv_pair("):code.index("static void rv_narrow(")]
    finish=code[code.index("    if(width<64)"):code.index("    rv_set(e,k,T0);")]
    assert "mulhu" in pair and "rv_sd(e,12" in finish and "RV_OVER" in finish
    code=splice(code,pair,(INPUT/"widths.inc").read_text("utf8"))
    code=splice(code,finish,"    rv_width_emit(e,k,NULL,width,uns,low_only?0:checked?1:unsigned_product?3:2);\n")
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
