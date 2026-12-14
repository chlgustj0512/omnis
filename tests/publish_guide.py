"""Exercise publication with one-use approval in a private extracted example only."""
from pathlib import Path
import json, subprocess, sys, shutil

def main(path,dest):
    assert dest.parent==path.parent and not dest.exists()
    sys.path.insert(0,str(path))
    import review as q
    source=path/"예제"
    def run(p):
        app=q.Full(p/"program.omni",p/"omnis.lock",[p/"unit1.ons",p/"unit2.ons"])
        trace=app.run(q.EXAMPLE,q.example,q.RULE)
        assert trace["status"]=="review"
        return app,trace["turns"][-1]["result"]["ticket"]
    def reject(app,token,err,d):
        try:
            app.publish(d,token)
        except ValueError as e:
            assert str(e)==err,e
        else:
            raise AssertionError("unauthorized copy")
    app,token=run(source)
    reject(app,"a"+token,"E_SNAPSHOT",dest)
    reject(app,token,"E_NO_REVIEW",dest)
    app,token=run(source)
    reject(app,token,"E_DESTINATION",source)
    damaged=path.parent/"stale"
    shutil.copytree(source,damaged)
    app,token=run(damaged)
    with (damaged/"program.omni").open("ab") as file:
        file.write(b"\n")
    reject(app,token,"E_SNAPSHOT",dest)
    assert not dest.exists()
    app,token=run(source)
    app.publish(dest,token)
    reject(app,token,"E_NO_REVIEW",dest)
    def exe(*args):
        return subprocess.check_output([path/"omnis.exe",*args],encoding="utf8",timeout=30).strip()
    base=path.parent/"old.obc"
    exe("build",source/"program.omni",base,"--lock",source/"omnis.lock","--library",source/"unit1.ons",
        "--library",source/"unit2.ons")
    observations=[]
    for img,amount in [(base,27),(dest/"program.obc",30)]:
        vals=[]
        for n in (-3,0,1,4,10**20):
            found=json.loads(exe("run",img,"앱::비교","--arg",str(n)))
            assert found==[amount*n,27*n],found
            vals.append(found)
        failure=exe("run",img,"앱::완료","--arg","-1")
        assert "음수 요청" in failure
        observations.append(vals[2])
    print(json.dumps({"oneItem":observations,"staleRejected":True,"wrongTicketRejected":True,
                      "oneUse":True,"failurePreserved":True,"existingRejected":True}))


if __name__=="__main__":
    main(*map(Path,sys.argv[1:]))
