"""Development only, never a project from the scored cohort."""
from trial_contrast import *
import copy
def test(w):
    src=lookup_spans.BASE/"0";p=w/"dev";shutil.copytree(src,p)
    def invoke(*args):return decode(call(*map(str,args),exe=EXE))
    a=reader.project(p,invoke,"사용처",False)
    b=reader.project(p,invoke,"사용처",True)
    c=reader.project(p,invoke,"호출관계",True)
    assert a["roles"]==b["roles"]==c["roles"] and b["evidence"]==c["evidence"]
    assert a["evidence"] is None and a["session"]==b["session"]==c["session"]
    assert b["evidence"]["selected"]==[2,3]
    errors=[]
    def reject(change,code):
        def hook(*args):
            if args[0]!="contrast":return invoke(*args)
            x=copy.deepcopy(b["evidence"])
            change(x)
            return x
        try:reader.project(p,hook,"사용처",True)
        except ValueError as exc:
            assert str(exc)==code
            errors.append(code)
        else:raise AssertionError(code)
    reject(lambda x:x.update(imageSha256="0"*64),"E_COMPARISON")
    reject(lambda x:x["entries"].reverse(),"E_COMPARISON")
    reject(lambda x:x["rows"][0]["results"][2].update(value="2"),"E_RULES")
    reject(lambda x:x.update(selected=[2,2]),"E_SELECTION")
    def unresolved(*args):
        if args[0]!="contrast":return invoke(*args)
        return dict(b["evidence"],unresolved=[[1,2]])
    assert reader.project(p,unresolved,"사용처",True)["catalog"]==a["catalog"]
    reject(lambda x:(p/"goals.json").write_bytes((p/"goals.json").read_bytes()+b"\n"),"E_STALE")
    assert signature(src)==read(lookup_spans.PROJECTS)["projects"][0]["files"]
    return dict(binary=digest(EXE),errors=errors,fallback=True,source=signature(src))
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=test(Path(d))
    if "--record"in sys.argv:driver.sealed(OUT/"guards.json",r)
    assert read(OUT/"guards.json")==r
    print("PASS",r["errors"])
