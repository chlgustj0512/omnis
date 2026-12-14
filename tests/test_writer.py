"""Check that the new writer, two assembly passes and the old independent writer agree."""
from test_portable import (ROOT,SOURCE,OUT as PRIOR,PRIOR as ASSEMBLY,Path,checked,read,sys,json,
                           digest,shutil,tempfile,SUITES,OUTPUTS,copy_exe,sha256)
from unittest.mock import patch
import test_portable as base
import test_portable_values as values
import test_portable_entries as entries
import test_portable_history as history
import test_renew as renew
import package_portable as package

OUT=ROOT/"output/writer-0.23"
EXE=ROOT/"build/writer/omnis.exe"
BEFORE=PRIOR/"omnis.exe"
def get(name):return read(OUT/(name+".json"))
def save(name,data):
    p=OUT/(name+".json")
    if p.exists():assert get(name)==data,name
    else:p.write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())

def assembly(w):
    exe=copy_exe(w)
    old=read(ASSEMBLY/"assembly.json")["stage"]["source"]
    keys=set(old)|{"lower/실행기록.omni"}
    src={k:digest(SOURCE/k) for k in sorted(keys)}
    assert len(src)==47 and [k for k in old if old[k]!=src[k]]==["lower/원문조립.omni"]
    root=w/"한글 & 조립"
    for k in src:
        (root/k).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SOURCE/k,root/k)
    folder=w/"첫 결과"
    first=json.loads(checked(exe,"rebuild",root,folder).stdout)
    files={f:digest(folder/f)for f in OUTPUTS}
    assert first==dict(format="omnis-rebuild/1",passes=2,sources=47,plans=[3,16,29],files=files)
    assert all(digest(EXE.parent/f)==files[f]for f in OUTPUTS[3:])
    assert json.loads(checked(exe,"builtins").stdout)==dict(format="omnis-portable/1",
        **{f:files[f]for f in ("generator.obc","contracts.obc")})
    stats={}
    for n,key in enumerate(("첫조립","조립","generator","contracts")):
        source=root/"lower/첫조립.omni" if n==0 else folder/(key+".omni")
        ref=w/f"old-{n}.obc"
        checked(BEFORE,"build",source,ref)
        new=w/f"new-{n}.obc"
        info=compile_stats(exe,source,new,"--using",folder)
        assert digest(ref)==files[key+".obc"]==digest(new)
        stats[key]=info
    other=w/"둘째 결과"
    second=json.loads(checked(exe,"rebuild",root,other,"--using",folder).stdout)
    assert second==first and {p.name:digest(p) for p in other.iterdir()}==files
    assert all(digest(root/k)==src[k] for k in src)
    return dict(binary=digest(exe),initial=first,second=second,source=src,stats=stats)

def compile_stats(exe,src,dest,*args):
    info=json.loads(checked(exe,"build",src,dest,"--stats",*args).stdout)
    assert info["writer"]=="omnis" and info["writerBatches"]==(info["writerCells"]+255)//256>0
    assert info["bytes"]==dest.stat().st_size==info["writerBytes"]+info["literalBytes"]+64
    data=dest.read_bytes()
    assert sha256(data[:-64]).hexdigest().encode()==data[-64:]
    return {k:v for k,v in info.items()if k.startswith("writer") or k in ("literalBytes","bytes")}

def newstage():
    a=get("renew-positive")
    return dict(files=a["initial"]["files"],source=a["source"])

def install(path):
    stage=newstage()
    for k,h in stage["source"].items():
        assert digest(SOURCE/k)==h
        (path/k).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SOURCE/k,path/k)
    return stage

def archive(w):
    from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
    package.EXE=EXE
    package.COPY=OUT/"omnis.exe"
    package.ARCHIVE=OUT/"OMNIS_실행기록_Windows-x64.zip"
    package.get=get
    if not package.COPY.exists():shutil.copyfile(EXE,package.COPY)
    guide=OUT/"먼저읽기.txt"
    text=package.READ.read_text("utf8").replace("원본 46개","원본 47개")
    if not guide.exists():guide.write_bytes(text.encode())
    assert guide.read_bytes()==text.encode()
    package.READ=guide
    with patch.object(package,"read",return_value=dict(stage=newstage())):
        if not package.ARCHIVE.exists():
            with ZipFile(package.ARCHIVE,"x") as z:
                for name,path in sorted(package.files().items()):
                    z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),path.read_bytes(),compress_type=ZIP_DEFLATED)
        return package.inspect(w)

def run(w,key):
    with patch.object(base,"EXE",EXE):
        if key in SUITES:return base.regress(w,key)
        if key=="renew-positive":return assembly(w)
        if key=="ordinary":
            with patch.object(base,"read",return_value=dict(stage=newstage())):return base.ordinary(w)
        if key.startswith("renew-"):
            with patch.object(renew,"install",install):
                return {"renew-errors":renew.errors,"renew-contention":renew.contention}[key](w)
        if key=="package":return archive(w)
        return {"history":history.replay,"values":values.compare,"entries":entries.compare}[key](w)

ALL=(*SUITES,"values","entries","history","renew-positive","ordinary","renew-errors","renew-contention","package")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for key in sys.argv[1:] or ALL:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:r=run(Path(d),key)
        assert r["binary"]==digest(EXE)
        if key not in ("renew-positive","ordinary","package"):
            assert r==dict(base.get(key),binary=digest(EXE)),key
        save(key,r)
        print("PASS",key,flush=True)
