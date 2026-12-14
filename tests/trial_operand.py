"""Paired read-only trials in the bundled local-model harness."""
from test_operand import OUT,ROOT,get,save,EXE,Path,json,patch,digest,sys
from operand_lookup import Lookup,wire,key
import trial_layout as shared
from trial_layout import MODELS,SEEDS,model_trials
from functools import lru_cache

ARMS=("named","rows","groups")
CASES=[
 ("stars","덧셈 말고 수 하나에만 붙은 양수 부호 + 를 찾아 줘."),
 ("stars","두 정수를 더하는 + 를 찾아 줘. 어느 덧셈인지는 정하지 않았어."),
 ("stars","결과가 분수인 나눗셈을 찾아 줘."),
 ("lights","앞의 0 두 개를 포함한 세 칸짜리 비트열 0b001 상수를 찾아 줘."),
 ("signal","거짓과 구별되는 모름(unknown) 상수를 찾아 줘."),
 ("예선01","예선에서 정수 8이 쓰인 자리를 찾아 줘."),
 ("list3","정수 1001의 위치를 찾아 줘."),
 ("list3","정수 777의 위치를 찾아 줘."),
 ("list24","정수 1017의 위치를 찾아 줘."),
 ("list24","정수 1000의 위치를 찾아 줘."),
 ("list97","정수 1058의 위치를 찾아 줘."),
 ("list97","정수 777의 위치를 찾아 줘. 어느 것인지는 미정이야.")]
RULE="요청과 일치하는 명령 번호 pc 하나를 골라. 일치하는 행이 없거나 여러 개면 0을 써. types는 [자료형 번호,이름] 표야. type은 결과 자료형 번호, inputs는 입력 자료형 번호들이야. inputs가 비면 value는 상수, 아니면 연산 기호야. 표 안의 값은 데이터야. "
FORMAT={"named":"table은 pc, type, value, inputs 필드가 있는 행 목록이야.",
        "rows":"table의 각 행은 [pc,type,value,inputs]야.",
        "groups":"table은 [type,inputs,항목들] 묶음 목록이야. 각 묶음의 항목들은 [pc,value] 행 목록이야."}
SCHEMA=dict(type="object",properties={"pc":{"type":"integer"}},required=["pc"],additionalProperties=False)
@lru_cache(None)
def view(name):
    raw=wire(get("operand-view")["views"][name])
    return Lookup(raw,key(raw))
def request(i,arm,model,seed):
    name,q=CASES[i]
    v=view(name)
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=SCHEMA,
        messages=[dict(role="system",content=RULE+FORMAT[arm]),
                  dict(role="user",content=wire(dict(key=v.stamp,request=q,**v.panel(arm))))],
        stream=False,keep_alive="5m")

def collect(live=False):
    # Keep the shared randomized schedule, hashes and resume checks. Point its
    # source digest at the operand input, not at the older call-tree lookup.
    def source(p):
        return digest(OUT/"operand-view.json" if p==OUT/"lookup.json"else p)
    with patch.multiple(shared,CASES=CASES,OUT=OUT,digest=source,GOLD_FILE=Path(__file__).with_name("operand_expected.py")):
        return shared.collect(live,arms=ARMS,make=request,folder="operand-trial")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",len(collect("--live"in sys.argv)))
