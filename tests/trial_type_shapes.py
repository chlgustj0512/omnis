"""Follow-up on the same questions. Local shape menu bound to an exact --operands snapshot.
The model sees allowed signatures, not values, counts, IDs or the scoring key.
"""
from unittest.mock import patch
import trial_type_table as base
import review_type_table as review
from trial_type_table import (CASES,MODELS,SEEDS,source,check,unique,wire,key,sys,model_trials,
                              get,Path,digest,json,EXE,OUT)
from test_type_table import save
from functools import lru_cache
from verify_layout import stable

ARMS=("shapes",)
RULE=("검색할 자료형과 값 또는 기호를 골라. shape는 허용된 항목 중 하나, value는 실제 숫자나 기호를 문자열로 써. "
      "상수는 입력이 없어. 논리의 모름은 unknown, 참은 true, 거짓은 false야. 비트열은 0b와 모든 자릿수를 그대로 써. "
      "찾을 조건이 명확하면 존재 여부나 중복은 도구가 판정해. 조건을 정할 수 없다면 보류와 빈 문자열을 써.")
RETRY="제공된 항목 중 하나와 값 한 개를 선택해. 값은 숫자 또는 기호여도 문자열이야."
@lru_cache(None)
def shapes(i):
    doc=source()[CASES[i][0]]["operands"]["doc"]
    types=dict(doc["types"]);mapping={}
    for pc,site,line,t,_,a in doc["rows"]:
        label=("상수 "+types[t] if not a else ("단항 "if len(a)==1 else"이항 ")+
               ",".join(types[n]for n in a)+" → "+types[t])
        if label in mapping and mapping[label]!=(t,a):mapping[label]=None
        else:mapping[label]=(t,a)
    return {k:v for k,v in mapping.items()if v is not None}
def job(i,mode,model,seed,prior=None):
    assert mode=="shapes"
    menu=[*shapes(i),"보류"]
    schema=dict(type="object",properties=dict(shape=dict(type="string",enum=menu),value=dict(type="string")),
                required=["shape","value"],additionalProperties=False)
    payload=dict(request=CASES[i][1],choices=menu)
    messages=[dict(role="system",content=RULE),dict(role="user",content=wire(payload))]
    if prior is not None:messages.extend([dict(role="assistant",content=prior),dict(role="user",content=RETRY)])
    return dict(model=model,messages=messages,format=schema,options={**model_trials.OPTIONS,"seed":seed},
                stream=False,keep_alive="5m")
def parse(i,raw):
    try:
        check(type(raw)is str and len(raw)<=1024)
        obj=json.loads(raw,object_pairs_hook=unique)
        check(type(obj)is dict and set(obj)=={"shape","value"})
        label,x=obj["shape"],obj["value"]
        check(type(label)is str and label in shapes(i))
        check(type(x)is str and len(x)<=128 and all(32<=ord(c)<127 for c in x))
        t,a=shapes(i)[label]
        return [t,x,a]
    except (ValueError,RecursionError):return None
def collect(live=False):
    with patch.multiple(base,ARMS=ARMS,job=job,parse=parse,RETRY=RETRY,SCHEMA="per request"):
        return base.collect(live,"shape-trials")
def evaluate():
    with patch.multiple(review,ARMS=ARMS,job=job,parse=parse,collect=collect):
        return review.trial()
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--live"in sys.argv:print("PASS",len(collect(True)))
    else:
        r=evaluate()
        if "--record"in sys.argv:save("shapes",r)
        else:assert stable(r)==stable(get("shapes"))
        group=r["summary"]["shapes"]["both"]
        print({k:group[k]for k in ("correct","found","hold","wrong","wrongQuery","retries","invalid","modelTokens")},group["transport"]["o200k_base"])
