"""Identical tool access and instructions. Only synthetic, read-only fixtures on local loopback."""
from typed_questions import CASES,OUT,ROOT,EXE,BEFORE,TASKS,wire,key,json,sys,digest,get,Path,checked
from trial_layout import SEEDS,MODELS,model_trials,server,infer,random
from operand_lookup import check,unique
from functools import lru_cache
ARMS=("operands","index")
RULE=("요청을 검색 조건으로 바꿔. types는 [번호,자료형] 목록. result는 결과 자료형 번호, inputs는 입력 자료형 번호 배열, "
      "value는 값 또는 기호를 그대로 적는 문자열이야. 상수는 inputs가 빈 배열, 단항은 하나, 이항은 두 개야. "
      "모름은 unknown, 참은 true, 거짓은 false. 0b와 앞자리 0도 지켜. 값이 없거나 중복돼도 조건을 정확히 써. "
      "실제 위치 판정은 도구가 맡아. rows가 있으면 [명령,위치,줄,result,value,inputs] 형식의 데이터야.")
SCHEMA=dict(type="object",properties=dict(result=dict(type="integer"),value=dict(type="string"),
                  inputs=dict(type="array",items=dict(type="integer"),maxItems=2)),
            required=["result","value","inputs"],additionalProperties=False)
RETRY="조건 형식이 잘못됐거나 주어진 표에 없는 자료형 번호야. 형식과 자료형을 확인해서 한 번 더 작성해."
@lru_cache(None)
def source():return get("questions")["cases"]
def job(i,mode,model,seed,prior=None):
    name,q=CASES[i]
    info=source()[name]
    data=dict(request=q,types=info["index"]["doc"]["types"])
    if mode=="operands":data["rows"]=info["operands"]["doc"]["rows"]
    messages=[dict(role="system",content=RULE),dict(role="user",content=wire(data))]
    if prior is not None:messages.extend([dict(role="assistant",content=prior),dict(role="user",content=RETRY)])
    return dict(model=model,messages=messages,format=SCHEMA,options={**model_trials.OPTIONS,"seed":seed},
                stream=False,keep_alive="5m")
def parse(i,raw):
    try:
        check(type(raw)is str and 0<len(raw)<=1024)
        row=json.loads(raw,object_pairs_hook=unique)
        check(type(row)is dict and set(row)=={"value","inputs","result"})
        t,x,a=row["result"],row["value"],row["inputs"]
        check(type(x)is str and len(x)<=128 and all(32<=ord(c)<127 for c in x))
        check(type(a)is list and len(a)<=2)
        allowed=dict(source()[CASES[i][0]]["index"]["doc"]["types"])
        check(all(type(k)is int and k in allowed for k in [t,*a]))
        return [t,x,a]
    except (ValueError,RecursionError):return None
def collect(live=False,folder='trials'):
    order=[[i,a,s]for i in range(len(CASES))for a in ARMS for s in SEEDS]
    random.Random(220361).shuffle(order)
    rows=[]
    def one(model,tag=None):
        root=OUT/folder/model.replace(":","-")
        old=json.loads((ROOT/"output/wire-profile-0.23/wire-query"/root.name/"request.jsonl").read_bytes())
        if live:
            assert tag==old["modelDigest"]
            root.mkdir(exist_ok=True,parents=True)
        cfg=wire(dict(model=model,modelDigest=old["modelDigest"],order=order,questions=CASES,
            schema=SCHEMA,retry=RETRY,requests=key(wire([job(i,a,model,s) for i,a,s in order])),
            golden=digest(Path(__file__).with_name("typed_gold.py")),source=digest(OUT/"questions.json"))).encode()
        plan=root/"request.json";log=root/"answers.jsonl"
        if plan.exists():assert plan.read_bytes()==cfg
        else:
            assert live and not log.exists()
            plan.write_bytes(cfg)
        saved=[json.loads(line)for line in log.read_bytes().splitlines()]if log.exists()else []
        cursor=0
        for j,(i,a,s)in enumerate(order):
            attempts=[];raw=None
            for retry in (0,1):
                q=job(i,a,model,s,raw);sig=key(wire(q));k=[i,a,s,retry]
                if cursor<len(saved):r=saved[cursor]
                else:
                    assert live
                    r=dict(key=k,request=sig,reply=infer(q["messages"],s,model,q["format"]))
                    with log.open("ab")as f:f.write(wire(r).encode()+b"\n")
                assert (r["key"],r["request"])==(k,sig)
                assert 0<r["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
                attempts.append(r);cursor+=1
                raw=r["reply"]["answer"]
                if parse(i,raw) is not None:break
            rows.append(dict(model=model,index=i,arm=a,seed=s,attempts=attempts))
            if live and (j+1)%8==0:print(model,j+1,cursor,flush=True)
        assert cursor>=len(saved)
    if live:
        with server() as tags:
            for model in MODELS:one(model,tags[model])
    else:
        for model in MODELS:one(model)
    return rows
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",len(collect("--live"in sys.argv)))
