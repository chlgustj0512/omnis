"""Stage the helper linker on top of the verified placement build."""
import json,re,sys
from pathlib import Path
from unittest.mock import patch
import build_relocation as parent
from build_relocation import ROOT, digest, splice, execute

DEST=ROOT/"build/blocks"
BASE=ROOT/"output/blocks-0.23"
BIN=DEST/"omnis.exe"
PARENT=parent.BASE/"omnis.exe"
INPUT=ROOT/"src/targets/blocks"
SOURCE=INPUT/"도달경로.omni"


def combined(source=SOURCE):
    return parent.ADDRESS.read_bytes()+b"\n"+source.read_bytes()


def stage(dest=DEST,source=SOURCE):
    assert digest(parent.BASE/"verification.json")=="4fde8291da6b0b696dbf441976b56cc37133b7f55147c0278e07a043f71beb19"
    assert digest(PARENT)==digest(parent.BIN)
    dest.mkdir(parents=True,exist_ok=True)
    src=dest/"전체주소.omni"
    src.write_bytes(combined(source))
    parent.stage(dest,src)
    def update(name,text):
        (dest/name).write_bytes(text.encode())
    def current(name):
        return (dest/name).read_text("utf8")
    vm=(parent.INPUT/"address_vm.c").read_text("utf8")
    vm=splice(vm,"address_fn[2]={-1,-1}","address_fn[3]={-1,-1,-1}")
    vm=splice(vm,"    fold_require_pure(address_fn,2);",'''    address_fn[2]=find_callable("주소::구간표");
    Function *blocks=functions+address_fn[2];
    Type graph=compound_type(F_LIST,logic_pins,0);
    require_generator(blocks->params==4 && blocks->result==expected &&
        blocks->inputs[0]->declared==TY_INTEGER && blocks->inputs[1]->declared==logic_pins &&
        blocks->inputs[2]->declared==logic_pins && blocks->inputs[3]->declared==graph);
    fold_require_pure(address_fn,3);''')
    update("address_vm.c",vm+'\n'+(INPUT/"graph_vm.inc").read_text("utf8"))
    update("rv64.inc",splice(current("rv64.inc"),"    struct RvFixups *fixups;",
                             "    struct RvFixups *fixups;\n    struct RvHelpers *helpers;"))
    fields=splice(current("fields.inc"),"static void rv_details(",
                  "static void rx_plan_details(const RvEmit *e);\nstatic void rv_details(")
    fields=splice(fields,r'''    printf("],\"addressRules\":\"%s\",\"map\":",RV_ADDRESS_ID);''',
                  r'''    printf("],\"addressRules\":\"%s\",",RV_ADDRESS_ID);
    rx_plan_details(e);
    fputs("\"map\":",stdout);''')
    update("fields.inc",fields)
    exact=current("rv_exact.inc")
    labels=exact.split("enum {\n    RX_copy,",1)[1].split("RX_LABELS\n};",1)[0]
    names=["copy",*re.findall(r"\bRX_(\w+)",labels)]
    assert len(set(names))==len(names) and set(names)==set(re.findall(r"QLABEL\((\w+)\);",exact))
    update("rx_names.h","static const char *const rx_label_name[RX_LABELS]={"+
           ",".join("[RX_"+x+"]="+json.dumps(x) for x in names)+"};\n")
    update("blocks.inc",(INPUT/"blocks.inc").read_text("utf8"))
    exact=splice(exact,"static void rx_bind(",'''static void rx_visit(RvEmit *e,int label);
static void rx_bind(''')
    exact=splice(exact,"        if(p->fall) rx_edge(p,label);",
                 "        rx_visit(e,label);\n        if(p->fall) rx_edge(p,label);")
    exact=splice(exact,"    if(e->code) core_require(e->rx[label]==e->pc);\n    e->rx[label]=e->pc;",
                 "    if(e->code) core_require(e->rx[label]==e->pc);")
    start=exact.index("static void rx_runtime(RvEmit *e) {")
    end=exact.index("static int rx_type(",start)
    assert exact[start:end].count("rx_blocks(")==2
    exact=splice(exact,exact[start:end],'''#include "blocks.inc"
static void rx_runtime(RvEmit *e) {
    if(!e->code) rx_plan(e);
    else rx_blocks(e);
    e->omit=0;
}
''')
    update("rv_exact.inc",exact)


def build(dest=DEST,source=SOURCE):
    stage(dest,source)
    def already_staged(d,s):
        assert d==dest and s==source and (dest/"전체주소.omni").read_bytes()==combined(source)
    with patch.multiple(parent,stage=already_staged,INPUT=dest):
        parent.build(dest,source)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--stage" in sys.argv:
        stage()
        print(digest(DEST/"relocation.obc"))
    else:
        build()
