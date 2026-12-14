"""Delegate RV64 constant materialization to the embedded Omnis compiler component."""
from unittest.mock import patch
import sys
import build_pcmap as previous
import build_relocation as host
from build_pcmap import ROOT, digest, splice, execute

BASE=ROOT/"output/constants-0.23"
DEST=ROOT/"build/constants"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/constants"
SOURCE=INPUT/"상수명령.omni"
PROOF="2b2e05b7416ef41d1a697d37f7c05f5ab7269c4844ae567f623c4de6842fbf45"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"원문과상수.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    vm=dest/"address_vm.c"
    updated=splice(vm.read_text("utf8"),"address_fn[5]={-1,-1,-1,-1,-1}","address_fn[6]={-1,-1,-1,-1,-1,-1}")
    updated=splice(updated,"    fold_require_pure(address_fn,5);",'''    address_fn[5]=find_callable("주소::상수명령");
    Function *constant=functions+address_fn[5];
    require_generator(constant->params==1 && constant->result==expected &&
        constant->inputs[0]->declared==TY_INTEGER);
    fold_require_pure(address_fn,6);''')
    vm.write_bytes(updated.encode()+b"\n"+(INPUT/"constant_vm.inc").read_bytes())
    rv=dest/"rv64.inc"
    code=rv.read_text("utf8")
    old=code[code.index("static void rv_li("):code.index("static void rv_r(")]
    assert "n>>11" in old
    rv.write_bytes(splice(code,old,(INPUT/"constants.inc").read_text("utf8")).encode())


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
