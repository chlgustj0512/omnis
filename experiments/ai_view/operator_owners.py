"""Find functions by the exact checked operator signature and optionally rename a unique owner."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/bootstrap/lower"))
from build_expr import EXE, checked_locals, run


def type_key(info):
    return info.get("canonicalType",info["type"])


def find_owners(rows, inputs, result, module=None):
    matches={}
    for row in rows:
        fn=row["function"]
        if module is not None and fn.get("module","")!=module:
            continue
        if [type_key(v) for v in row["operands"]]!=inputs or type_key(row)!=result:
            continue
        key=fn["unit"],fn["id"]
        if key not in matches:
            matches[key]={"function":fn,"occurrences":0}
        matches[key]["occurrences"]+=1
    return list(matches.values())


def validate_destination(package,rename,destination):
    if (rename is None)!=(destination is None):
        raise ValueError("새 이름과 후보 파일을 함께 지정하세요.")
    if destination is not None and package.resolve()==destination.resolve():
        raise ValueError("후보 파일은 원본과 다른 경로여야 합니다.")


def package_base(report):
    base=report["revision"]
    if base is None:
        raise ValueError("함수 고정 주소로 찾으려면 정규 패키지(.ons)를 지정하세요.")
    return {"revision":base,"sourceSha256":report["sourceSha256"]}


def finish(package,answer,matches,rename,destination,*,reviewed):
    answer={**answer,"matches":matches,"status":"unique" if len(matches)==1 else "ambiguous" if matches else "missing"}
    if len(matches)==1 and destination is not None:
        if not reviewed:
            return {**answer,"status":"revision-required"}
        uid=matches[0]["function"]["id"]
        new=run([EXE,"patch",package,answer["revision"],destination,uid,"name",rename]).decode().strip()
        answer.update(status="renamed",candidateRevision=new)
    return answer


def query(package,op,inputs,result,*,module=None,revision=None,rename=None,destination=None,compiler=None,widths=False):
    validate_destination(package,rename,destination)
    report=checked_locals(package,compiler,operators=True,widths=widths,op=op)
    answer=package_base(report)
    base=answer["revision"]
    if revision is not None and revision!=base:
        return {**answer,"status":"stale"}
    scope=unicodedata.normalize("NFC",module) if module is not None else None
    matches=find_owners(report["operators"],inputs,result,scope)
    return finish(package,answer,matches,rename,destination,reviewed=revision is not None)


def signature_menu(entries,revision,module=None,*,widths=False,owner_names=None):
    owners={}
    for owner,op,inputs,result in entries:
        key=json.dumps([op,inputs,result],ensure_ascii=False,separators=(",",":"),sort_keys=True)
        owners.setdefault(key,set()).add(owner)
    keys=sorted(owners)
    menu=[[*json.loads(key),len(owners[key])] for key in keys]
    version="width-operator-menu-v1" if widths else "operator-menu-v1"
    stamp=json.dumps([version,revision,module,menu],ensure_ascii=False,separators=(",",":"))
    view={"window":sha256(stamp.encode()).hexdigest(),"menu":menu}
    if owner_names is not None:
        view["names"]=[sorted(owner_names[owner] for owner in owners[key]) for key in keys]
    return view


def numbered_menu(view):
    body={k:v for k,v in view.items() if k!="menu"}
    return {**body,"entries":[[index,*row] for index,row in enumerate(view["menu"])]}


def catalog(package,*,module=None,entry=None,window=None,rename=None,destination=None,compiler=None,widths=False,numbered=False,owners=False):
    validate_destination(package,rename,destination)
    if (entry is None)!=(window is None) or (destination is not None and entry is None):
        raise ValueError("항목을 고를 때는 목록의 window와 0부터 센 항목 번호를 함께 지정하세요.")
    report=checked_locals(package,compiler,operators=True,widths=widths)
    base=package_base(report)
    scope=unicodedata.normalize("NFC",module) if module is not None else None
    rows=[r for r in report["operators"] if scope is None or r["function"].get("module","")==scope]
    labels=None
    if owners and entry is None:
        labels={f["id"]:"::".join(filter(None,(f.get("module"),f["name"]))) for f in (r["function"] for r in rows)}
    signatures=signature_menu(((r["function"]["id"],r["op"],[type_key(v) for v in r["operands"]],type_key(r))
                               for r in rows),base["revision"],scope,widths=widths,owner_names=labels)
    if entry is None:
        result={**base,**signatures,"status":"catalog"}
        return numbered_menu(result) if numbered else result
    if window!=signatures["window"]:
        return {**base,"status":"stale"}
    if type(entry) is not int or not 0<=entry<len(signatures["menu"]):
        raise ValueError("이 목록에 있는 항목 번호를 지정하세요.")
    op,inputs,result,_=signatures["menu"][entry]
    matches=find_owners((r for r in rows if r["op"]==op),inputs,result,scope)
    return finish(package,base,matches,rename,destination,reviewed=True)


def selector(text):
    # Named records in a package have a canonical structural key containing
    # their stable declaration id. A spelling alone cannot select such a type.
    return json.loads(text) if text.startswith("[") else text


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("package",type=Path)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--op")
    mode.add_argument("--catalog",action="store_true",help="서로 다른 연산·입력·결과 조합과 함수 수 조회")
    p.add_argument("--input",type=selector,action="append")
    p.add_argument("--result",type=selector)
    p.add_argument("--entry",type=int)
    p.add_argument("--window")
    p.add_argument("--module")
    p.add_argument("--widths",action="store_true",help="비트열과 고정 폭 정수 연산을 선택 범위에 포함")
    p.add_argument("--numbered",action="store_true",help="목록의 각 행 첫 칸에 실제 선택 번호 표시")
    p.add_argument("--owners",action="store_true",help="목록 각 행에 해당하는 함수 이름을 모듈과 함께 표시")
    p.add_argument("--revision",help="직접 조회한 연산의 이름을 바꿀 때 필요한 원본 판본")
    p.add_argument("--rename")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    try:
        if args.catalog:
            if args.input or args.result or args.revision: p.error("목록의 기준은 --window로 지정하세요.")
            if (args.numbered or args.owners) and args.entry is not None: p.error("표시 옵션은 목록을 열 때 지정하세요.")
            answer=catalog(args.package,module=args.module,entry=args.entry,window=args.window,
                           rename=args.rename,destination=args.out,widths=args.widths,numbered=args.numbered,owners=args.owners)
        else:
            if not args.input or not args.result or args.entry is not None or args.window or args.numbered or args.owners:
                p.error("연산 조회에 --input과 --result를 지정하세요.")
            answer=query(args.package,args.op,args.input,args.result,module=args.module,revision=args.revision,
                         rename=args.rename,destination=args.out,widths=args.widths)
    except (OSError,ValueError) as exc:
        p.exit(2,str(exc)+"\n")
    print(json.dumps(answer,ensure_ascii=False))
    sys.exit(0 if answer["status"] in ("catalog","renamed","unique") else 1)
