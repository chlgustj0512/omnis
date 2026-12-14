"""Add public example coverage to a checked listing. The caller cannot submit a trace."""
from collections import defaultdict
from tempfile import TemporaryDirectory
import json
from diagnostic_review import DiagnosticReview
from omnis_values import Reject

def require(ok):
    if not ok:
        raise Reject("E_VISITS")

def link_visits(document, sites, report, baseline):
    """Attach observation numbers to statements. Never infer which literal supplies a value."""
    try:
        require(report.keys()==baseline.keys()|{"trace"} and all(report[k]==v for k,v in baseline.items()))
        require(report["action"]=="run" and report["packageId"]==document["packageId"]
                and report["revision"]==document["revision"] and report["format"]=="omnis-example-results/1")
        index={node["id"]:node for node in document["nodes"]}
        require(len(index)==len(document["nodes"]))
        locations={}
        def walk(key,owner,path):
            require(key not in locations)
            locations[key]=(owner,path)
            for i,child in enumerate(index[key]["children"],1):
                walk(child["id"],owner,f"{path}-{i}")
        for i,root in enumerate(document["roots"],1):
            walk(root,root,str(i))
        require(len(index)==len(locations))
        trace=report["trace"]
        require(trace["format"]=="omnis-visited-statements/1" and
                trace["columns"]==["case","instructions","literalLoads"])
        observed={};count=0;covered=set()
        num=len(baseline["results"])
        require(1<=num<=128)
        for item in trace["statements"]:
            key=item["id"]
            owner,path=locations[key]
            fn=index[owner]
            require(key not in observed and item["visits"] and path==item["path"] and owner==item["functionId"])
            require(fn["kind"]=="function" and fn["attributes"]["name"]==item["function"]
                    and fn["attributes"].get("module")==item.get("module"))
            reached=[];loads=[]
            for j,steps,literal in item["visits"]:
                require(type(j)==type(steps)==type(literal)==int)
                require(1<=j<=num and (not reached or reached[-1]<j) and 0<steps<=16000000 and 0<=literal<=steps)
                reached.append(j)
                covered.add(j)
                if literal:loads.append(j)
                count+=1
            observed[key]=(reached,loads)
        require(type(trace["pairs"])==int and count==trace["pairs"]<=65536 and len(covered)==num)
        rows=defaultdict(list)
        for i,site in enumerate(sites,1):
            key=site["statement"]["id"]
            require(locations[key]==(site["owner"]["id"],site["statement"]["path"]))
            rows[key].append(i)
        return [[nums,*observed.get(key,([],[]))] for key,nums in rows.items()]
    except (AttributeError,ValueError,KeyError,TypeError,IndexError,RecursionError) as exc:
        raise Reject("E_VISITS") from exc

class VisitReview(DiagnosticReview):
    """Optional evidence for the original, never used for grading or automatic permission."""
    def __init__(self,*args,visits=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.visits=visits
        self._coverage=None

    def act(self,action):
        view=super().act(action)
        if self.visits and action["tool"]=="list":
            s=self.engine
            try:
                if self._coverage is None:
                    s.current()
                    raw=s.run("trace-examples",s.path,s.revision,s.examples,s.sha)
                    doc=json.loads(s.path.read_bytes())
                    s.current()
                    coverage=link_visits(doc,s.known,json.loads(raw),s.first)
                    # Isolate mutable tool results from future list calls.
                    self._coverage=json.dumps(coverage,separators=(",",":"))
                s.current()
                view["문장별예시"]={"열":["같은 문장의 site","실행한 예시","고정값을 읽은 예시"],
                   "행":json.loads(self._coverage),"기준":"원본 입력예시 순서, 1부터. 문장 단위이며 개별 값의 영향은 미확인."}
            except (OSError,RuntimeError,ValueError,Reject) as exc:
                self.closed=True
                self.pending=None
                raise Reject("E_VISITS") from exc
        return view

if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description="원본 입력 예시에서 문장별 실행 여부를 조회합니다.")
    parser.add_argument("exe",type=Path)
    parser.add_argument("package",type=Path)
    parser.add_argument("revision")
    parser.add_argument("examples",type=Path)
    parser.add_argument("hash")
    args=parser.parse_args()
    with TemporaryDirectory() as temp:
        handle=VisitReview(args.exe.resolve(strict=True),args.package,args.revision,args.examples,args.hash,
                           temp,roles=True,visits=True)
        print(json.dumps(handle.act({"tool":"list"}),ensure_ascii=False,separators=(",",":")))
