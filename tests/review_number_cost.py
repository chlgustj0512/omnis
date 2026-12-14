"""Use the new Omnis reader on three separate experiments. Never run a stored command."""
from test_number_reader import (ROOT,OUT,TOOL,SEED,STRESS,MODULES,SOURCES,Path,tempfile,wire,run,save,
    get,pin,report,terms,table,digest,json,sys,Fraction,Counter,product)
import review_restore_columns as ai
from compare import wire as controls_wire
from test_restore_columns import raw_record,older,receive
from hashlib import sha256

UNITS=("o200k_base","cl100k_base","qwen")
CONTROL=ROOT/"output/ai-view-0.22/surfaces"
COURSE=SOURCES/"과제비용.omni"
CSV=OUT/"과제비용.csv"; BIN=OUT/"과제비용.obc"; ONS=OUT/"과제비용.ons"
CALLS=("비용시작","비용누적","비용완료")
HEAD=["시험","방식","문항","모델","시작값","결과","재시도",*UNITS]
TYPES={"hold":"보류정답","edited":"수정성공","wrong":"실패","missed":"실패","invalid":"실패"}

def control_cost(row,count):
    total=Counter()
    for a in row["attempts"]:
        data=dict(messages=a["messages"],format=a.get("format","json"),reply=a["reply"],receipt=a["receipt"])
        if "dispatch" in a:
            action=a["dispatch"]
            if isinstance(action,dict) and "diff" in action:
                action={"window":row["expected"]["window"],**action}
            data["dispatch"]=action
        total.update(count(controls_wire(data)))
    return total

def collect():
    count=ai.Counts();out=[]
    def add(suite,arm,index,model,seed,state,retries,cost):
        assert set(cost)==set(UNITS) and all(type(v) is int and v>=0 for v in cost.values())
        out.append([suite,arm,str(index),model,str(seed),TYPES[state],str(retries),*(str(cost[k])for k in UNITS)])
    controls=[json.loads(s) for s in (CONTROL/"model-trials.jsonl").read_bytes().splitlines()]
    for r in controls:
        add("값수정",r["arm"],r["case"],"기존대조",r["seed"],"edited" if r["success"] else "wrong",
             len(r["attempts"])-1,control_cost(r,count))
    assert len(out)==48
    scores=ai.get("scores")
    assert scores["modelCalls"]==96 and scores["retries"]==0
    for r in scores["trials"]:
        req=ai.request(r["index"],r["arm"],r["model"],r["seed"])
        record=ai.wire(dict(request=req,response=r["reply"]["answer"],approval=r["approval"],tools=r["commands"]))
        assert count(record)==r["tokens"]
        add("선택복구",r["arm"],r["index"]+1,r["model"],r["seed"],r["outcome"],0,r["tokens"])
    prev=older("scores")
    assert len(prev["trials"])==prev["modelCalls"]==144
    old=older("projection")["items"]
    for x,a,b in zip(prev["trials"],old,ai.get("projection")["cases"],strict=True):
        raw=raw_record(x);pin=sha256(raw.encode()).hexdigest()
        assert pin==b["pin"]==a["pin"] and b["key"]==a["key"] and b["outcome"]==x["outcome"]
        assert receive(a["transport"],pin)==receive(b["wire"],pin)==raw
        for label,key,body in [("원문","full",ai.wire(dict(sha256=pin,data=json.loads(raw)))),("이전전송","before",a["transport"]),("현재전송","after",b["wire"])]:
            assert count(body)==b[key]
            i,arm,model,seed=b["key"]
            add(label,arm,i+1,model,seed,b["outcome"],0,b[key])
    assert len(out)==576 and len(set(tuple(r[:5]) for r in out))==576
    return out

def build(w):
    paths=[]
    for j,file in enumerate([*MODULES,COURSE]):
        src=w/file.name
        src.write_bytes(pin(file.read_text(encoding="utf8"),"omnis-number-read-1",j,not j).encode())
        paths.append(src)
    package=w/ONS.name;out=w/BIN.name
    run(TOOL,"pack",package,*paths);run(TOOL,"build",package,out)
    second=w/"seed.ons";image=w/"seed.obc"
    run(SEED,"pack",second,*paths);run(SEED,"build",package,image)
    assert digest(package)==digest(second) and digest(image)==digest(out)
    prev=json.loads((OUT/"합산.ons").read_bytes());now=json.loads(package.read_bytes())
    assert prev["packageId"]==now["packageId"] and prev["revision"]!=now["revision"]
    nodes={n["id"]:n for n in now["nodes"]}
    assert all(n==nodes[n["id"]] for n in prev["nodes"])
    assert now["roots"]==sorted(set(now["roots"])) and len(now["roots"])==len(prev["roots"])+7
    assert [k for k in now["roots"] if k in prev["roots"]]==prev["roots"]
    return package,out,len(prev["nodes"])

def cost(data,unit):
    total=sum(int(r[HEAD.index(unit)])for r in data)
    edits=sum(r[5]=="수정성공" for r in data);holds=sum(r[5]=="보류정답" for r in data)
    def ratio(n):return str(Fraction(total,n)) if n else None
    return dict(과제수=len(data),성공수=edits,보류정답=holds,재시도=sum(int(r[6]) for r in data),
                총비용=total,정답당=ratio(edits+holds),수정당=ratio(edits))

def query(tool,img,f,unit,conditions,error=None):
    r=report(tool,img,CALLS,f,"--arg",wire(unit),"--arg",terms(conditions),"--require-ok",code=int(bool(error)))
    assert r["root"]["type"]=="result<과제통계,표문제>"
    fields=r["root"]["payload"]["fields"]
    if error:
        assert r["root"]["tag"]=="err" and set(fields)=={"코드","행번호","열이름"}
        assert [fields[k]["value"]for k in ("코드","행번호","열이름")]==error
        return error
    assert r["root"]["tag"]=="ok"
    result={}
    for k,v in fields.items():
        if k in ("정답당","수정당"):
            assert v["type"]=="option<rational>" and v["tag"] in ("some","none")
            result[k]=v["payload"]["value"] if v["tag"]=="some" else None
        else:
            assert v["type"]=="integer"
            result[k]=int(v["value"])
    return result

def verify(w,record=False):
    pkg,img,stable=build(w)
    data=collect()
    f=w/CSV.name;f.write_bytes(table([HEAD,*data]))
    for before,after in [(pkg,ONS),(img,BIN),(f,CSV)]:
        if record and not after.exists():after.write_bytes(before.read_bytes())
        assert digest(before)==digest(after)
    control=json.loads((CONTROL/"model-summary.json").read_bytes())
    scores=ai.get("scores")["summary"];prev=ai.get("projection")
    def measure(path,rows,unit,where,exe=TOOL):
        match=[r for r in rows if all(r[HEAD.index(k)]==v for k,v in where)]
        a=query(exe,img,path,unit,where)
        assert a==cost(match,unit),(a,where,unit)
        return a
    full={}
    for suite,arm in sorted({tuple(r[:2])for r in data}):
        where=[("시험",suite),("방식",arm)]
        per=full.setdefault(suite,{})[arm]={}
        for unit in UNITS:
            a=per[unit]=measure(f,data,unit,where)
            if suite=="값수정":
                old=control[arm]
                assert (a["과제수"],a["재시도"],a["성공수"],a["총비용"])==(
                    old["trials"],old["retry_count"],old["verified"],old["serialized_total_tokens"][unit])
            elif suite=="선택복구":
                old=scores[arm]["both"]
                assert [a["성공수"],a["보류정답"],a["총비용"]]==[old["edited"],old["hold"],old["audit"][unit]]
            else:
                old=prev["byArm"][arm]
                assert a["보류정답"]+a["성공수"]==old["correct"] and a["성공수"]==old["edited"]
                if suite!="원문":assert a["총비용"]==old["totals"][unit][int(suite=="현재전송")]
    for unit in UNITS:
        assert [sum(v[unit]["총비용"] for v in full[label].values())for label in ("원문","이전전송","현재전송")]==prev["totals"][unit]
    byModel={m:{arm:{k:measure(f,data,k,[("시험","선택복구"),("방식",arm),("모델",m)],SEED)
                     for k in UNITS} for arm in ai.ARMS}for m in ai.MODELS}
    subset=w/"subset.csv"
    left=[]
    for i in range(1,13):
        rows=[r for r in data if r[0]=="선택복구" and r[2]!=str(i)]
        assert len(rows)==88
        subset.write_bytes(table([HEAD,*rows]))
        arms={arm:{k:measure(subset,rows,k,[("방식",arm)]) for k in UNITS} for arm in ai.ARMS}
        left.append(dict(excluded=i,cost=arms))
    wins={k:{metric:sum(Fraction(r["cost"]["shared"][k][metric])<Fraction(r["cost"]["named"][k][metric])
          for r in left)for metric in ["정답당","수정당"]}for k in UNITS}
    sample=["테스트","test","1","mock","0","실패","1","10","10","10"]
    checks=[]
    for state,amount,retry,unit,err in [
       ("모름","1","1",UNITS[0],["E_COST_STATUS","2","결과"]),
       ("수정성공","-1","0",UNITS[0],["E_COST_NEGATIVE","2",UNITS[0]]),
       ("보류정답","","2",UNITS[0],["E_NUM_EMPTY","2",UNITS[0]]),
       ("실패","1/3","2",UNITS[0],["E_NUM_SYNTAX","2",UNITS[0]]),
       ("실패","3","-1",UNITS[0],["E_COST_NEGATIVE","2","재시도"]),
       ("실패","3","1","시작값",["E_COST_UNIT","0","시작값"])]:
        row=sample.copy();row[5:8]=[state,retry,amount]
        subset.write_bytes(table([HEAD,sample,row]))
        checks.append(query(TOOL,img,subset,unit,[],err))
    for states in [[],["실패"],["보류정답"],["실패","수정성공","보류정답"]]:
        rows=[[*sample[:5],s,*sample[6:]] for s in states]
        subset.write_bytes(table([HEAD,*rows]))
        checks.append(measure(subset,rows,UNITS[0],[],STRESS))
    return dict(priorNodes=stable,files={x.name:digest(x) for x in (ONS,BIN,CSV,COURSE,CONTROL/"model-summary.json",
        CONTROL/"model-trials.jsonl",ai.OUT/"scores.json",ai.OUT/"projection.json")},scores=full,
        byModel=byModel,leaveOneQuestionOut=left,sharedLowerCost=wins,edges=checks)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=verify(Path(d),"--record" in sys.argv)
    if "--record" in sys.argv:save("cost",result)
    assert result==get("cost")
    print("PASS",result["priorNodes"],result["sharedLowerCost"])
