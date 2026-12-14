"""Read-only demo. Never calls a model or edits a project."""
import json
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import pending,sites

NOW="지금 고객이 동의하면 붙는 동부 접수 비용 하나를 9원에서 12원으로 올려 줘."
LATER="고객이 동의하면 그때 동부 접수 비용 하나를 9원에서 12원으로 올려 줘."

def demo():
    folder=HERE/"예제"
    answers=[]
    for text in (NOW,LATER):
        policy=pending.reader.inspect(text)
        if policy["code"]==4: raise ValueError("E_POLICY")
        result=sites.query(folder/"program.omni",folder/"omnis.lock",
                          [folder/"unit1.ons",folder/"unit2.ons"],text)
        if result["saved"]: raise ValueError("E_READ_ONLY")
        answers.append(dict(request=text,policy=policy,view=result))
    paths={}
    for flag in ("false","true"):
        r=subprocess.run([HERE/"omnis.exe","run",folder/"program.obc","앱::조건별",
                          "--arg",flag,"--arg","1"],check=True,capture_output=True,timeout=15)
        paths[flag]=json.loads(r.stdout)
    return dict(requests=answers,original=paths)

if __name__=="__main__":
    report=demo()
    if sys.argv[1:]==["--json"]:
        print(json.dumps(report,ensure_ascii=False))
    else:
        print("옴니스　｜　프로그램의 실행 조건과 코드의 변경 조건")
        print("예제의 현재 금액입니다. 왼쪽이 동부, 오른쪽이 서부입니다.")
        print("동의 전",report["original"]["false"],"　동의 후",report["original"]["true"])
        for item in report["requests"]:
            print()
            print(item["request"])
            print(item["policy"]["reason"])
            if item["view"]["status"]=="found":
                print("변경 후보",item["view"]["change"]," 보호 대상",item["view"]["keep"])
                for pair in item["view"]["candidates"]:
                    print("  ",pair["function"],"현재 값",pair["values"])
            else:
                print(item["view"]["reason"])
        print()
        print("조건에 따른 현재 값과 편집 후보를 확인했습니다. 어떤 파일도 수정하지 않았습니다.")
