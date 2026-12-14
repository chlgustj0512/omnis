"""Post-trial only. Use the previous compiler to regenerate each saved image and a new VM to replay it."""
from trial_phrases import *
from projects_phrases import lib
from check_batch import many,BATCH,DEST,invoke
def rebuild(c,r,w):
    # Rebuild directly from the choices observed, including earlier revisions.
    vectors=[prev.prev.values(c)for j in range(2)]
    for j,pos,new in r["diffs"]:vectors[j][pos]=new
    links=[];libs=[]
    for j,alias in enumerate(c["names"]):
        src=w/f"u{j}.omni";pkg=w/f"u{j}.ons"
        src.write_bytes(lib(c,j,vectors[j]))
        invoke("pack",pkg,src,exe=prev.EXE)
        links.extend([pkg,"규정",alias]);libs.extend(["--library",pkg])
    lock=w/"omnis.lock"
    invoke("lock",lock,*links,exe=prev.EXE)
    assert digest(lock)==r["files"]["omnis.lock"]
    image=w/"program.obc"
    invoke("build",BASE/str(r["project"])/"program.omni",image,"--lock",lock,*libs,exe=prev.EXE)
    assert digest(image)==r["review"]["plan"]["imageSha256"]
    return image
def run():
    checks=[]
    cached={}
    ps=read(PROJECTS)["projects"]
    for r in lines(LOG):
        if not r["saved"]:continue
        c=ps[r["project"]];key=r["files"]["program.obc"]
        if key not in cached:
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                w=Path(d)
                image=rebuild(c,r,w)
                assert digest(image)==key
                rows=[(role,list(map(str,pt)))for role in lab.book(c)["roles"]for pt in INPUTS]
                for case in r["review"]["contract"]["cases"]:
                    sample=(case["entry"],case["args"])
                    if sample not in rows:rows.append(sample)
                cached[key]=many(image,rows)
        result=cached[key]
        assert [int(t["value"])for t in result[:14]]==r["observed"]==r["target"]
        states={(t["entry"],tuple(t["args"])):t["state"]for t in result}
        count=0
        for case in r["review"]["contract"]["cases"]:
            cell=case["entry"],tuple(case["args"])
            if cell in states:
                assert states[cell]==case["goalState"]
                count+=1
        assert count==len(r["review"]["contract"]["cases"])==7
        checks.append(dict(id=r["identity"],image=key,count=len(result),matchedStates=count))
    return dict(binary=digest(BATCH),trial=digest(LOG),images=len(cached),records=checks)
if __name__=="__main__":
    assert __debug__
    results=run()
    driver.sealed(DEST/"recheck.json",results)
    print("PASS",results["images"],len(results["records"]))
