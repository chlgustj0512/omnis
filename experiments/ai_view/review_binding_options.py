"""Preview a conditional integer-array edit with one or two Boolean entry inputs."""
import argparse
from itertools import product
import json
from pathlib import Path
import subprocess
import tempfile
import unicodedata

from omnis_view import EXE
from review_member_edit import review, run, seal


def effect_view(table, label="score", language="en"):
    """Describe observations only when the description reconstructs all candidate values."""
    names, rows, original=table["inputOrder"],table["inputs"],table["original"]
    if (list(map(tuple,rows))!=list(product((False,True),repeat=len(names)))
            or len(original)!=len(rows)):
        raise ValueError("모든 독립 입력 조합의 원래 결과가 필요합니다.")
    effects={}
    for option,results in table["options"].items():
        changes=set()
        flags=[]
        for before,after in zip(original,results,strict=True):
            diffs=[(i,old,new) for i,(old,new) in enumerate(zip(before,after,strict=True)) if old!=new]
            flags.append(bool(diffs))
            changes.update(diffs)
        matches=[name for j,name in enumerate(names) if flags==[row[j] for row in rows]]
        if len(matches)!=1 or len(changes)!=1:
            raise ValueError("실행표를 입력 하나의 참 조건과 한 칸의 변경으로 표현할 수 없습니다.")
        member,old,new=changes.pop()
        condition=matches[0]
        rebuilt=[values.copy() for values in original]
        for args,values in zip(rows,rebuilt,strict=True):
            if args[names.index(condition)]:
                if values[member]!=old:
                    raise ValueError("실행표의 옛값이 다릅니다.")
                values[member]=new
        if rebuilt!=results:
            raise ValueError("설명으로 실행표를 복원할 수 없습니다.")
        effects[option]=(f"When {condition} is true, change {label}[{member}] from {old} to {new}. Otherwise preserve it."
                         if language=="en" else f"{condition} 값이 참이면 {label}[{member}]의 {old}가 {new}로 바뀝니다. 거짓이면 보존됩니다.")
    return {k:v for k,v in table.items() if k!="options"} | {
        "verifiedOptions":effects,"otherScores":"Preserved for every listed input." if language=="en" else "열거한 모든 입력에서 나머지 칸이 보존됩니다."}


def inspect_bindings(work,package,entry,member,new,adapter,parameter,*,exe=EXE):
    if member<0:
        raise ValueError("배열 위치는 0 이상이어야 합니다.")
    # Every subprocess reads this exact snapshot even if an editor saves the original again.
    pkg=work/"input.ons"
    pkg.write_bytes(package.read_bytes())
    document=json.loads(pkg.read_bytes())
    nodes={n["id"]:n for n in document["nodes"]}
    entry=unicodedata.normalize("NFC",entry) if entry is not None else None
    def is_entry(n):
        if n["kind"]!="function":
            return False
        attrs=n["attributes"]
        name=attrs["name"]
        if entry is None:
            return not attrs.get("module") and name in ("main","주함수")
        return entry==((attrs["module"]+"::") if attrs.get("module") else "")+name
    entries=[n for n in nodes.values() if is_entry(n)]
    if len(entries)!=1:
        raise ValueError("시작 함수를 한 개 지정하세요.")
    children=[nodes[c["id"]] for c in entries[0]["children"]]
    params=[n for n in children if n["kind"]=="input"]
    if len(params) not in (1,2) or any(p["attributes"]["type"]!="boolean" for p in params):
        raise ValueError("이 보기는 시작 함수의 입력이 판정 한 개 또는 두 개인 정수 배열을 다룹니다.")
    sources={p["attributes"]["name"]:p["id"] for p in params}
    names=list(sources)
    rows=[list(pair) for pair in product((False,True),repeat=len(names))]
    start=[entry] if entry is not None else []
    def args(values):
        return [v for b in values for v in ("--arg",str(b).lower())]
    cap=work/"capture.jsonl"
    cap.write_bytes(run(exe,"trace-operands",pkg,"--members","--call-sites",*start,*args(rows[-1])))
    def inspect(binding,**kw):
        return review(cap,pkg,[str(member)],new,exe=exe,entry=entry,arguments=[("value","true")]*len(names),
                      call_adapter=adapter,call_args=[(parameter,sources[binding])],**kw)
    def scores(path):
        values=[]
        for bits in rows:
            root=json.loads(run(exe,"result-tree",path,*start,*args(bits)))["root"]
            if "array" not in root or not root["type"].startswith("array<integer,") or any(
                    item["type"]!="integer" for item in root["array"]):
                raise ValueError("이 보기는 정수 고정 배열을 반환하는 시작 함수를 다룹니다.")
            values.append([int(item["value"]) for item in root["array"]])
        return values
    original=scores(pkg)
    reports,outputs={},{}
    for i,source in enumerate(names):
        report=inspect(source)
        candidate=report["choices"]["single"]
        if not candidate["available"]:
            raise ValueError(f"{source} 연결은 모든 입력이 참인 기준 실행에서 선택한 칸을 고치지 못했습니다. "+candidate["reason"])
        path=work/f"binding-{i}.ons"
        inspect(source,publish="single",ticket=report["review"],out=path)
        reports[source]=report
        outputs[source]=scores(path)
    table={"review":seal([r["review"] for r in reports.values()]),"inputOrder":names,"inputs":rows,
           "original":original,"options":outputs}
    return table,reports,inspect,scores


def display(table,reports,form,language):
    if form=="details":
        return {**table,"details":reports}
    if form=="effects":
        try:
            return effect_view(table,"결과" if language=="ko" else "result",language)
        except ValueError as error:
            return {**table,"tableReason":str(error)}
    return table


if __name__=="__main__":
    p=argparse.ArgumentParser(description="조건에 연결할 입력마다 결과표를 만들고, 검증된 변경 내용을 보여줍니다.")
    p.add_argument("package",type=Path)
    p.add_argument("--entry")
    p.add_argument("--member",type=int,required=True)
    p.add_argument("--new",type=int,required=True)
    p.add_argument("--adapter",required=True)
    p.add_argument("--parameter",required=True)
    p.add_argument("--form",choices=("table","effects","details"),default="effects")
    p.add_argument("--lang",choices=("ko","en"),default="ko")
    options=p.parse_args()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            table,reports,_,_=inspect_bindings(Path(tmp),options.package,options.entry,options.member,options.new,
                                               options.adapter,options.parameter)
            print(json.dumps(display(table,reports,options.form,options.lang),ensure_ascii=False,separators=(",",":")))
    except (KeyError,ValueError,OSError,subprocess.TimeoutExpired) as error:
        p.exit(1,str(error)+"\n")
