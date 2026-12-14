"""Post-trial read-only negative checks. A qualifier never grants approval."""
import sys
if __name__=="__main__":sys.dont_write_bytecode=True
import re
import argparse
from pathlib import Path
import json
import subprocess
import omnis_alternatives as engine

HERE=Path(__file__).resolve().parent
# Separate pieces of quantity evidence even when they share one final
# predicate. A word such as "주차수" need not occur in the request.
COUNT=re.compile(r"(?<!\w)(?:하루|하나(?:를|가|에|씩|당)?|한\s*(?:개|명|장|대|권|상자|그루|분|시간|주일|주|달|개월|해|년|회|건|번|마리|곳|세트|단위)(?:씩|당|을|를|이|가|에)?|(?:한|두|세|네)(?=\s)|(?:매|각)\s*(?:일|월|년|시간|주|회|개|명|건|장))(?=[^\w]|$)|\b(?:each|every|per|one)\b",re.I)
UNIT=re.compile(r"(?:^|\s)[가-힣a-zA-Z]+(?:당|마다)(?=\s|[,.;!?]|$)")
def conflict(q,roles=()):
    markers=[m.span()for m in COUNT.finditer(q)]
    for m in UNIT.finditer(q):
        word=m[0].strip()
        if word in ("때마다","경우마다"):continue
        # Do not treat the final syllable of a service name as a counter.
        if any(role.split("::")[-1].startswith(word)for role in roles):continue
        if not any(a<m.end()and b>m.start()for a,b in markers):
            markers.append(m.span())
    return len(markers)>1

def inspect(folder,q,image,invoke,actions,mode="proof",model=None):
    if mode not in ("proof","clauses"):raise ValueError("Only reviewed, non-model routes are exposed.")
    if conflict(q,engine.core.read(folder/"goals.json")["roles"]):return engine.core.hold("multiple-quantities")
    return engine.inspect(folder,q,image,invoke,actions,mode,model)

def main():
    p=argparse.ArgumentParser(description="읽기 전용 검토 도구")
    p.add_argument("folder",type=Path)
    p.add_argument("request")
    p.add_argument("--expand",action="store_true",help="적용 조건을 못 찾으면 문장을 구절로 나눠 검토")
    args=p.parse_args()
    def invoke(*parts):
        r=subprocess.run([HERE/"omnis.exe",*map(str,parts)],capture_output=True,timeout=30)
        if r.returncode:raise ValueError(r.stderr.decode())
        return json.loads(r.stdout)
    try:
        r=inspect(args.folder,args.request,HERE/"근거확장.obc",invoke,[],"clauses"if args.expand else "proof")
        print("읽기 전용 · 저장하지 않았습니다.")
        if r["status"]!="review":
            if r.get("reason")=="multiple-quantities":print("수량 표현이 둘 이상입니다. 한쪽에만 적용하는지 두 수량의 곱인지 확인하세요.")
            else:print(r.get("question","판단 보류"),r.get("reason"))
            return 0
        change,=r["plan"]["plan"]["changes"]
        print("사용처",r["intent"]["role"],"·",change["alias"]+"::"+change["function"])
        print("수정 후보",change["old"],"→",change["new"],change["literalPath"])
        if r["proof"]:
            print("공통 계산의 기존 값",r["proof"]["before"])
            for item in r["proof"]["alternatives"]:print(item["path"],"→",item["after"])
        for c,o in zip(r["plan"]["contract"]["cases"],r["plan"]["results"],strict=True):
            print(c["entry"]," ".join(c["args"]),c["before"],"→",o["actual"])
        print("표시된 입력의 목표와 보호 조건만 검증했습니다.")
    except (ValueError,IndexError,TypeError,KeyError,AttributeError,OSError,subprocess.SubprocessError)as e:
        print("확인할 수 없어 중단했습니다.",e,file=sys.stderr)
        return 2
    return 0
if __name__=="__main__":sys.exit(main())
