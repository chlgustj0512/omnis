"""Next developer build. Preserve the identity and prior review of the linked editor."""
from test_project_items import ROOT,OUT as PRIOR,EXE as OLD,Path,sys,tempfile,digest,json,read,checked,shutil,patch,driver
from project_market import label,wire,key,pin,DEMO
from unseen_edit import files,inputs
OUT=ROOT/"output/item-actions-0.23"
EXE=ROOT/"build/item-actions/omnis.exe"
BEFORE=PRIOR/"omnis.exe"
def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))
def call(exe,cmd,*args):
    return json.loads(checked(exe,cmd,*map(str,args)).stdout)
def contexts(args):
    return call(EXE,"items",*args,"--context",1,128)
def copy():
    for p in (EXE,PRIOR/"Review-OmnisItems.ps1"):
        out=OUT/p.name
        if not out.exists():shutil.copyfile(p,out)
        assert digest(out)==digest(p)
    assert digest(OLD)==digest(BEFORE)==read(PRIOR/"verification.json")["binary"]
    assert {p.name:digest(p)for p in EXE.parent.glob("*.obc")}=={p.name:digest(p)for p in OLD.parent.glob("*.obc")}
