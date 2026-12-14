"""Cross-check immutable bytecode and ordered results using the unmodified compiler."""
from phrases_lab import *
from regress_batch import EXE as BATCH,OUT as DEST
import statistics
DEMO=TOOLS/"묶음검산.omni"
def invoke(*args,exe=BATCH,fail=None):
    return call(*map(str,args),exe=exe,fail=fail)
def switches(name,values):
    return [name,*[item for v in values for item in ("--arg",v)]]
def command(rows):
    return [item for name,values in rows for item in ("--case",*switches(name,values))]
def many(image,rows,exe=BATCH):
    doc=json.loads(invoke("run-many",image,"--expect",digest(image),*command(rows),exe=exe))
    assert doc["format"]=="omnis-batch/1" and doc["imageSha256"]==digest(image)
    assert [(d["entry"],d["args"]) for d in doc["results"]]==[(n,list(map(str,v)))for n,v in rows]
    assert all(len(d["state"])==64 for d in doc["results"])
    return doc["results"]
def singles(image,rows,exe):
    return [invoke("run",image,*switches(name,args),exe=exe) for name,args in rows]
def checks(w):
    img=w/"test.obc"
    invoke("build",DEMO,img,exe=EXE)
    new=w/"new.obc"
    invoke("build",DEMO,new)
    assert digest(img)==digest(new)
    rows=[("검산::판독",[b,n])for b,n in (("참",0),("거짓",0),("논리.모름",0),("참",-1))]
    rows+=[("검산::삼등분",["2/7"]),("검산::복사",[wire("두 단어")]),
           ("검산::누적",["[4,8,9]"]),("검산::누적",["[]"]),("검산::삼등분",[str(10**127+3)])]
    rows+=rows[:2]
    control=singles(img,rows,EXE)
    control[5]=wire(control[5])
    got=many(img,rows)
    assert control==[r["value"]for r in got] and control[4]=="2/21" and control[6:8]==["21","0"]
    assert got[:2]==got[-2:] and len({r["state"]for r in got[:4]})==4
    assert many(img,rows[::-1])==got[::-1]
    assert many(img,[rows[0]]*128)==[got[0]]*128
    rejected=[]
    def reject(code,*args):
        invoke("run-many",*args,fail=code);rejected.append(code)
    base=[img,*command(rows[:1])]
    reject("E_COUNT",img,*command([rows[0]]*129))
    reject("E_ARGUMENT",img)
    reject("E_ARGUMENT",*base,"--case")
    reject("E_ARGUMENT",*base,"--keep")
    reject("E_ARGUMENT",*base,"--read-file","probe")
    reject("E_EXPECT",img,"--expect","0"*64,*command(rows[:1]))
    reject("E_ENTRY",*base,"--case","검산::판독","--arg","참")
    reject("E_ENTRY_DATA",*base,"--case","검산::삼등분","--arg","2+2")
    reject("E_TYPE",*base,"--case","검산::삼등분","--arg","참")
    reject("E_NAME",*base,"--case","검산::없다")
    task=w/"task.obc"
    invoke("build",ROOT/"examples/tasks/한칸전달.omni",task,exe=EXE)
    reject("E_BATCH_EFFECT",task,"--case","두값보내기")
    corrupted=w/"bad.obc";corrupted.write_bytes(img.read_bytes()[:-7])
    r=subprocess.run([BATCH,"run-many",corrupted,*map(str,command(rows[:1]))],capture_output=True)
    assert r.returncode==2 and not r.stdout and r.stderr
    return dict(binary=digest(BATCH),demo=digest(img),results=got,rejected=rejected,
                damagedRefused=True,upperLimit=128)
def workload(w,measure=False):
    p=BASE/"0";a=api.core.flags(p)
    c=read(PROJECTS)["projects"][0]
    image=w/"linked.obc"
    invoke("build",a[0],image,*a[1:],exe=EXE)
    rows=[(role,[str(x),str(y)])for role in lab.book(c)["roles"] for x,y in INPUTS]
    control=singles(image,rows,EXE)
    assert [int(n) for n in control]==[prev.expected(c,j,x,y)for j in range(2)for x,y in INPUTS]
    result=many(image,rows)
    assert [r["value"]for r in result]==control
    report=dict(hash=digest(image),outputs=control,individual=14,batched=1)
    if not measure:return report
    # Timed pairs use exactly the same new executable and file. Alternate order.
    times={"individual":[],"batched":[]}
    for i in range(6):
        for which in list(times)[::1-2*(i%2)]:
            start=perf_counter()
            observed=(singles(image,rows,BATCH) if which=="individual" else [r["value"]for r in many(image,rows)])
            assert observed==control
            times[which].append(round((perf_counter()-start)*1000,3))
    return dict(report,ms=times,medianMs={k:round(statistics.median(v),3) for k,v in times.items()})
if __name__=="__main__":
    assert __debug__
    DEST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=checks(Path(d))
        if "--record" in sys.argv:driver.sealed(DEST/"checks.json",result)
        if "--time" in sys.argv:
            stat=workload(Path(d),True);driver.sealed(DEST/"timing.json",stat)
            print(stat["medianMs"])
        print("PASS",result["rejected"])
