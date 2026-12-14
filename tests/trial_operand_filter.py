"""Follow-up, after the three menu treatments. The host alone knows candidates."""
from trial_operand import (CASES,MODELS,SEEDS,model_trials,view,shared,OUT,patch,Path,digest,wire,sys)
from operand_lookup import unique,check,key
import json
RULE=("위치 하나를 찾기 위한 검색 조건만 작성해. value는 정확한 연산 기호나 상수 표기를 문자열로 적어. "
      "상수는 arity=0, 숫자 한 개에 붙은 부호는 1, 두 값 사이의 연산은 2야. "
      "비트열은 앞의 0b와 모든 자릿수를 유지해. 모름은 unknown, 참은 true, 거짓은 false야. "
      "요청에 검색할 값이 명시되지 않았거나 조건을 확정할 수 없으면 arity=-1, value는 빈 문자열이야. "
      "찾은 곳이 여럿이거나 없으면 도구가 직접 보류해.")
SCHEMA=dict(type="object",properties=dict(value=dict(type="string"),
            arity=dict(type="integer",enum=[-1,0,1,2])),required=["value","arity"],additionalProperties=False)
def request(i,arm,model,seed):
    assert arm=="filter"
    name,q=CASES[i];v=view(name)
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=SCHEMA,
        messages=[dict(role="system",content=RULE),
                  dict(role="user",content=wire(dict(key=v.stamp,request=q)))],
        stream=False,keep_alive="5m")
def resolve(v,stamp,reply):
    check(stamp==v.stamp==key(v.raw) and type(reply)is str and len(reply)<=2048)
    query=json.loads(reply,object_pairs_hook=unique)
    check(type(query)is dict and set(query)=={"value","arity"})
    value=query["value"];arity=query["arity"]
    check(type(value)is str and type(arity)is int and -1<=arity<=2)
    check(not any(0xd800<=ord(c)<=0xdfff for c in value))
    if arity==-1:
        check(value=="")
        return {"status":"unresolved"}
    matches=[pc for pc,site,line,t,literal,args in json.loads(v.raw)["rows"]
             if literal==value and len(args)==arity]
    if len(matches)!=1:return {"status":"unresolved"}
    return v.resolve(stamp,wire(dict(pc=matches[0])))
def collect(live=False):
    def source(p):return digest(OUT/"operand-view.json" if p==OUT/"lookup.json"else p)
    with patch.multiple(shared,CASES=CASES,OUT=OUT,digest=source,GOLD_FILE=Path(__file__).with_name("operand_expected.py")):
        return shared.collect(live,arms=("filter",),make=request,folder="operand-filter")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",len(collect("--live"in sys.argv)))
