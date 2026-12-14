"""Matched read-only trials on fixed compiler replies, with 12 additional questions."""
from test_wire_profile import OUT,ROOT,get,patch,Path,sys,digest,json
from trial_operand import CASES as BEFORE,shared,model_trials
from operand_lookup import Lookup,wire,key,unique,check
import trial_operand_filter as prior
from functools import lru_cache
ARMS=("filter","tag")
CASES=BEFORE+[
 ("stars","수 하나에 붙여서 음수로 만드는 - 기호를 찾아 줘."),
 ("lights","0b01이라고 적혀 있는 비트열을 찾아 줘. 맨 앞의 0도 포함이야."),
 ("signal","거짓(false)이라는 상수가 어디에 있는지 표시해 줘."),
 ("결승02","결승에서 정수 15를 쓰는 곳을 보여 줘."),
 ("예선01","두 값을 더하는 연산자 +의 위치를 알려 줘."),
 ("보너스17","보너스 함수에 들어 있는 정수 2를 찾아 줘."),
 ("list24","정수 1004가 어느 위치에 있지?"),
 ("list97","정수 1086이 어디 쓰였지?"),
 ("signal","참(true) 상수의 위치를 알려 줘."),
 ("stars","두 값에 적용하는 뺄셈 기호 -를 찾고 있어."),
 ("list24","숫자 777이 있는 곳을 찾아 줘. 반복되면 선택하지 마."),
 ("main","정수 2의 위치를 확인해 줘.")]
RULE=("검색 조건 한 개를 query에 적어. 상수는 '상수 값', 한 수에 붙은 기호는 '단항 기호', "
      "두 값 사이의 연산은 '이항 기호'로 써. 따옴표 없이 종류 뒤에 공백 한 칸과 실제 값이나 기호를 넣어. "
      "비트열의 0b와 모든 자릿수를 유지해. 모름은 unknown, 참은 true, 거짓은 false야. "
      "조건을 정할 수 없으면 '보류' 한 단어만 써. 결과가 여러 개이거나 없으면 도구가 알아서 보류해.")
SCHEMA=dict(type="object",properties=dict(query=dict(type="string")),required=["query"],additionalProperties=False)
@lru_cache(None)
def view(name):
    raw=wire(get("operand-view")["views"][name])
    return Lookup(raw,key(raw))
def request(i,arm,model,seed):
    if arm=="filter":
        with patch.multiple(prior,CASES=CASES,view=view):return prior.request(i,arm,model,seed)
    assert arm=="tag"
    name,q=CASES[i]
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=SCHEMA,
        messages=[dict(role="system",content=RULE),
                  dict(role="user",content=wire(dict(key=view(name).stamp,request=q)))],
        stream=False,keep_alive="5m")
def resolve(v,stamp,raw):
    check(stamp==v.stamp==key(v.raw) and type(raw)is str and len(raw)<=2048)
    obj=json.loads(raw,object_pairs_hook=unique)
    check(type(obj)is dict and set(obj)=={"query"} and type(obj["query"])is str)
    q=obj["query"]
    if q=="보류":return {"status":"unresolved"}
    prefix,space,value=q.partition(" ")
    check(space and prefix in ("상수","단항","이항") and not any(0xd800<=ord(c)<=0xdfff for c in value))
    return prior.resolve(v,stamp,wire(dict(value=value,arity=("상수","단항","이항").index(prefix))))
def collect(live=False):
    def source(p):
        return digest(OUT/"operand-view.json" if p==OUT/"lookup.json"else p)
    with patch.multiple(shared,CASES=CASES,OUT=OUT,digest=source,GOLD_FILE=Path(__file__).with_name("wire_expected.py")):
        return shared.collect(live,arms=ARMS,make=request,folder="wire-query")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",len(collect("--live"in sys.argv)))
