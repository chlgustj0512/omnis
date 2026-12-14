"""Two model-facing strategies for discovery when we don't have a UUID.
No trial can change a program. Only repository fixtures reach the local endpoint."""
from test_layout import ROOT,OUT,PRIOR,EXE,digest,get,save,Path,tempfile,sys,json,checked
from test_layout_trace import graph_inputs,query,example,sample
from trial_count import MODELS,SEEDS,server,infer,wire,sha,random,model_trials
from layout_lookup import LayoutLookup
from functools import lru_cache

CASES=[
 (0,"경기의 보너스 함수가 포함되는지 확인해 줘."),
 (0,"훈련 모듈의 보너스가 남는 이유 또는 빠진 상태를 보여 줘."),
 (0,"보너스 함수 한 개의 경로를 보여 줘. 모듈은 아직 정하지 않았어."),
 (0,"경기 쪽 계산 함수가 왜 포함됐는지 보고 싶어."),
 (3,"M 모듈의 f2가 남았는지 확인해 줘."),
 (3,"f3의 배치 결과만 보여 줘."),
 (24,"M에 있는 f14가 포함된 이유를 찾아 줘."),
 (24,"f21은 실행용 파일에 들어갔어?"),
 (24,"M 모듈에 있는 f42의 포함 경로를 찾아 줘."),
 (97,"f97에 이르는 경로를 보여 줘."),
 (97,"M::f66이 배치됐는지 확인해 줘."),
 (97,"f20과 f21 중 하나만 찾아 줘. 둘 중 어느 것인지 아직 몰라.")]
ARMS=("menu","name")
GOLD_FILE=Path(__file__).with_name("layout_expected.py")
RULE={"menu":"요청한 함수 한 개를 표에서 찾아. 각 행은 [번호,모듈,함수]야. pick에 표의 번호를 적어. 없거나 둘 이상이거나 애매하면 0이야. 제외된 함수도 찾을 수 있어.",
      "name":"요청한 함수 한 개를 찾아. name은 정확한 함수 이름, module은 명시된 모듈 이름이야. 모듈 생략 시 module은 빈 문자열이야. 함수 하나를 특정할 수 없으면 둘 다 빈 문자열로 둬. 제외된 함수도 찾을 수 있어."}
def schema(mode):
    props={"pick":{"type":"integer"}}if mode=="menu"else {"module":{"type":"string"},"name":{"type":"string"}}
    return dict(type="object",properties=props,required=list(props),additionalProperties=False)

def generate(w):
    data={}
    for n in (0,3,24,97):
        d=w/str(n);d.mkdir()
        args=graph_inputs(d,n,0)[0]if n else example()
        code,out,err,perf=sample([EXE,"layout",*args])
        assert code==0 and not err
        doc=json.loads(out)
        if n:
            prior=next(r for r in get("trace")["recursive"]if r["n"]==n and r["salt"]==0)
            assert prior["image"]==doc["artifactSha256"] and prior["library"]==digest(args[-1])
        else:assert doc==get("trace")["league"]["full"]
        raw=wire(doc);view=LayoutLookup(raw,sha(raw.encode()))
        proofs={}
        for row in doc["functions"]:
            j=row["declaration"]
            if not row.get("id"):continue
            response=view.lookup(view.key,"menu",wire(dict(pick=j)))
            assert response["target"]==row["id"]
            named=view.lookup(view.key,"name",wire(dict(module=row.get("module",""),name=row["function"])))
            if not n and row["function"]=="주함수":assert named=={"status":"unresolved"}
            else:assert named==response
            # Independently query each target mentioned by a question and the two ends.
            if j in (2,len(doc["functions"])) or any(k==n and row["function"]in q for k,q in CASES):
                assert query(*args,"--why",row["id"])==response
                proofs[row["id"]]=sha(wire(response).encode())
        data[str(n)]=dict(command=["layout",*[p.name if isinstance(p,Path)else p for p in args]],
                          document=doc,key=view.key,proofs=proofs,**perf)
    return dict(binary=digest(EXE),views=data)

@lru_cache(None)
def view(n):
    data=get("lookup")["views"][str(n)]
    return LayoutLookup(wire(data["document"]),data["key"])

def request(i,mode,model,seed):
    n,q=CASES[i]
    v=view(n)
    payload={"key":v.key,"request":q}
    if mode=="menu":payload["menu"]=v.menu()
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=schema(mode),
         messages=[dict(role="system",content=RULE[mode]),dict(role="user",content=wire(payload))],
         stream=False,keep_alive="5m")

def collect(live=False,*,arms=ARMS,make=request,folder='trial'):
    keys=[[i,a,s]for i in range(len(CASES))for a in arms for s in SEEDS]
    random.Random(610982).shuffle(keys)
    records=[]
    def one(model,tag=None):
        directory=OUT/folder/model.replace(":","-")
        old=json.loads((PRIOR/"trial"/directory.name/"request.jsonl").read_bytes())
        if live:
            assert tag==old["modelDigest"]
            directory.mkdir(exist_ok=True,parents=True)
        config=directory/"request.jsonl";log=directory/"replies.jsonl"
        jobs=[make(i,a,model,s) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=old["modelDigest"],questions=CASES,order=keys,
                 requests=sha(wire(jobs).encode()),source=digest(OUT/"lookup.json"),gold=digest(GOLD_FILE))).encode()
        if config.exists():assert config.read_bytes()==cfg
        else:
            assert live and not log.exists()
            config.write_bytes(cfg)
        saved=[json.loads(row)for row in log.read_bytes().splitlines()]if log.exists()else []
        assert len(saved)<=len(jobs) and (live or len(saved)==len(jobs))
        for j,(key,job)in enumerate(zip(keys,jobs,strict=True)):
            sig=sha(wire(job).encode())
            if j<len(saved):r=saved[j]
            else:
                r=dict(model=model,key=key,request=sig,reply=infer(job["messages"],key[-1],model,job["format"]))
                with log.open("ab")as fp:fp.write(wire(r).encode()+b"\n")
            assert (r["model"],r["key"],r["request"])==(model,key,sig)
            assert 0<r["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
            records.append(r)
            if live and (j+1)%12==0:print(model,j+1,flush=True)
    if live:
        with server()as tags:
            for model in MODELS:one(model,tags[model])
    else:
        for model in MODELS:one(model)
    return records
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--prepare"in sys.argv:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:save("lookup",generate(Path(tmp)))
    else:print(len(collect("--live"in sys.argv)))
