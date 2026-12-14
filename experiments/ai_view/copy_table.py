"""Reversible, read-only ID projection for a single uses-of --copies reply."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from uuid import UUID

FIELDS=("statement","binding","destination")
SCHEMA={"format":"copy-uses-1","zeroBasedIdsIn":list(FIELDS)}

def transform(report,convert):
    def visit(obj):
        if isinstance(obj,list): return [visit(v) for v in obj]
        if isinstance(obj,dict):
            return {k:convert(v) if k in FIELDS else visit(v) for k,v in obj.items()}
        return obj
    return visit(report)

def validate(report,revision):
    if (not isinstance(report,dict) or set(report)!={"revision","analysis","writes","copies"}
        or not isinstance(revision,str) or not re.fullmatch("[0-9a-f]{64}",revision)
        or report["revision"]!=revision or report["analysis"]!="possible"
        or not isinstance(report["writes"],list) or not report["writes"]
        or not isinstance(report["copies"],list)):
        raise ValueError("판본 또는 조회 형식이 올바르지 않습니다.")

def table(report,revision):
    validate(report,revision)
    ids={}
    def intern(value):
        if type(value) is not str or str(UUID(value))!=value:
            raise ValueError("고정 식별자가 올바르지 않습니다.")
        return ids.setdefault(value,len(ids))
    converted=transform(report,intern)
    return {**SCHEMA,"ids":list(ids),**converted}

def expand(view,revision):
    if not isinstance(view,dict) or any(view.get(k)!=v for k,v in SCHEMA.items()):
        raise ValueError("조회 번호의 적용 범위가 없습니다.")
    ids=view.get("ids")
    if type(ids) is not list: raise ValueError("식별자 목록이 없습니다.")
    def resolve(i):
        if type(i) is not int or not 0<=i<len(ids):
            raise ValueError("조회 범위를 벗어난 번호입니다.")
        return ids[i]
    report=transform({k:v for k,v in view.items() if k not in (*SCHEMA,"ids")},resolve)
    if table(report,revision)!=view: raise ValueError("이 응답과 일치하는 식별자 목록이 아닙니다.")
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package",type=Path)
    parser.add_argument("revision")
    parser.add_argument("statements",nargs="+")
    args=parser.parse_args()
    exe=Path(__file__).resolve().parents[2]/"build/standalone/omnis-build.exe"
    reply=subprocess.check_output([exe,"uses-of",args.package,args.revision,"--copies",*args.statements])
    report=json.loads(reply)
    view=table(report,args.revision)
    if expand(view,args.revision)!=report: raise ValueError("원본을 복원할 수 없습니다.")
    print(json.dumps(view,ensure_ascii=False,separators=(",",":")))

if __name__=="__main__":main()
