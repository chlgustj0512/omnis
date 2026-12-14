"""Cost of a fully specified referrer condition, including dispatch and verification."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unicodedata

from benchmark import Counts, measure
from compare import wire
from operator_review import ROOT, package_review
from referrer_fixture import TASKS, check_outcome, prepare, python_review


def replay(exe,work,package,py,lang,style,task):
    name=TASKS[task][3]
    caller="연료눈금" if task=="fuel" else "함께보기"
    dest=work/("수정.ons" if lang=="omnis" else "수정.py")
    s=package_review(exe,package,name,dest) if lang=="omnis" else python_review(py,name,dest)
    view=s.view(style=="eager")
    events=[{"task":{"operator":"wrap","inputs":["integer"],"result":"unsigned<4>","directReferrer":caller,
                     "rename":name},"view":view}]
    row,=(i for i,op,inputs,t,n in view["entries"] if (op,inputs,t)==("wrap",["integer"],"unsigned<4>"))
    def send(action):
        reply=s.act(s.window,action)
        events.append({"request":{"window":s.window,"action":action},"reply":reply})
        return reply
    if style=="via":
        last=send({"via":{"row":row,"referrer":caller}})
    else:
        details=view["details"] if style=="eager" else send({"open":row})["details"]
        choices=[address for address,owner,referrers in details[str(row)] if caller in referrers]
        last=send({"pick":choices[0]} if len(choices)==1 else {"stop":True})
    if style=="via" and task=="shared":
        assert last=={"status":"ambiguous","count":2,"referrers":1} and not dest.exists()
    else:
        assert check_outcome(exe,lang,package,py,dest,last,task)
    events.append({"verified":True,"candidate":dest.exists()})
    return events,sha256(dest.read_bytes()).hexdigest() if dest.exists() else None


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe",type=Path,default=ROOT/"build/standalone/omnis-build.exe")
    p.add_argument("--out",type=Path,default=ROOT/"output/operator-referrers-0.23")
    args=p.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    count=Counts();result={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        for size in (7,24,97):
            folder=root/str(size);folder.mkdir()
            pkg,py=prepare(folder,size)
            for lang in ("omnis","python"):
                for task in ("fuel","shared"):
                    hashes=set()
                    for style in ("eager","progressive","via"):
                        key=f"{size}-{lang}-{task}-{style}"
                        run_dir=folder/key;run_dir.mkdir()
                        (events,h),cost=measure(lambda:replay(args.exe,run_dir,pkg,py,lang,style,task))
                        result[key]={"wire":count(wire(events)),"change":count(wire(events[-2]["request"])),
                                     "events":events,"resource":cost,"candidateSha256":h,"modelCalls":0}
                        hashes.add(h)
                    assert len(hashes)==1
        dest=root/"refused.ons";s=package_review(args.exe,pkg,"연료변환",dest)
        row=next(i for i,op,_,t,_ in s.view()["entries"] if op=="wrap" and t=="unsigned<4>")
        assert s.act(s.window,{"via":{"row":row,"referrer":"주함수"}})=={"status":"missing","count":0,"referrers":0}
        assert not dest.exists()
        assert s.act(s.window,{"via":{"row":row,"referrer":unicodedata.normalize("NFD","연료눈금")}})["status"]=="renamed"
    (args.out/"direct.json").write_text(json.dumps({"toolSha256":sha256(args.exe.read_bytes()).hexdigest(),"cases":result},
                                                  ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(result),"verified reference conditions; unresolved and decomposed names checked")


if __name__=="__main__": main()
