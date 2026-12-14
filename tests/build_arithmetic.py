"""Delegate RV64 integer arithmetic to the embedded Omnis compiler component."""
from unittest.mock import patch
import sys
import build_constants as previous
import build_relocation as host
from build_constants import ROOT, digest, splice, execute

BASE=ROOT/"output/arithmetic-0.23"
DEST=ROOT/"build/arithmetic"
BIN=DEST/"omnis.exe"
PARENT=previous.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/arithmetic"
SOURCE=INPUT/"정수연산.omni"
PROOF="e3515a004de7dfff94d93ed4d9d1136c47cd7e4e3ca9e663f529244967927a3d"


def combined(source=SOURCE):
    return previous.combined()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(previous.BASE/"verification.json")==PROOF
    assert digest(PARENT)==digest(previous.BIN)
    dest.mkdir(exist_ok=True,parents=True)
    addon=dest/"상수와연산.omni"
    addon.write_bytes(previous.SOURCE.read_bytes()+b"\n"+source.read_bytes())
    previous.stage(dest,addon)
    assert (dest/"전체주소.omni").read_bytes()==combined(source)
    vm=dest/"address_vm.c"
    updated=splice(vm.read_text("utf8"),"address_fn[6]={-1,-1,-1,-1,-1,-1}","address_fn[7]={-1,-1,-1,-1,-1,-1,-1}")
    check="""    address_fn[6]=find_callable("주소::정수연산");
    Function *op=functions+address_fn[6];
    require_generator(op->params==2 && op->result==expected &&
        op->inputs[0]->declared==TY_TEXT && op->inputs[1]->declared==TY_INTEGER);
    fold_require_pure(address_fn,7);"""
    updated=splice(updated,"    fold_require_pure(address_fn,6);",check)
    vm.write_bytes(updated.encode()+b"\n"+(INPUT/"arithmetic_vm.inc").read_bytes())
    signatures=INPUT/"arithmetic_signatures.inc"
    assert digest(signatures)=="11e0d828ab92a1744e5452bfea5e7fd1df2b3d6d9989161dc093c8bbd6b01074"
    (dest/signatures.name).write_bytes(signatures.read_bytes())
    rv=dest/"rv64.inc"
    code=rv.read_text("utf8")
    old=code[code.index("static void rv_binary("):code.index("static int rv_min_pair(")]
    assert old.count("static void")==1 and "rv_guard" in old
    rv.write_bytes(splice(code,old,(INPUT/"arithmetic.inc").read_text("utf8")).encode())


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
