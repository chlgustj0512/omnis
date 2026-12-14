"""Read-only opt-in project vocabulary and dimension checks for interval previews.
A term describes a business role, never an address. No model, save or fallback.
"""
import argparse
from dataclasses import replace
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
import json
from pathlib import Path
import re,subprocess,sys
from unicodedata import normalize

if __name__=="__main__":sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
spec=spec_from_file_location("_measured_intervals",HERE/"omnis_intervals.py")
intervals=module_from_spec(spec)
spec.loader.exec_module(intervals)
editor=intervals.editor
base=editor.base
require=editor.require

def exact(obj,keys):
    require(type(obj)is dict and set(obj)==set(keys.split()),"E_CONTRACT")
def snapshot(files):
    return [sha256(f.read_bytes()).hexdigest()for f in files]

class Review(intervals.Review):
    def __init__(self,source,lock,libraries,policy):
        super().__init__(source,lock,libraries)
        self.extra=[Path(policy),*(p.with_suffix(".units")for p in self.inputs[2:])]
        require(all(p.is_file()and p.stat().st_size<=1048576 for p in self.extra),"E_UNIT_MISSING")
        self.seal=snapshot(self.extra)
        self.policy=editor.beh.ui.load(self.extra[0],self.seal[0])

    def process(self,request,respond,rule):
        require(self.hashes()==self.initial and self.seal==snapshot(self.extra),"E_SNAPSHOT")
        data=self.policy
        exact(data,"format program lock packages terms")
        require(data["format"]=="omnis-terms/1"and [data["program"],data["lock"]]==self.initial[:2],"E_SNAPSHOT")
        packs=data["packages"]
        require(type(packs)is dict and len(packs)==len(self.extra)-1,"E_CONTRACT")
        self.verified={}
        for lib,f,h in zip(self.inputs[2:],self.extra[1:],self.seal[1:],strict=True):
            report=self.native("units",lib,"--check",f)
            pid=report["package"]
            require(report["format"]=="omnis-units/1"and pid in packs and pid not in self.verified,"E_CONTRACT")
            info=packs[pid]
            exact(info,"revision table protected")
            require(type(info["protected"])is bool,"E_CONTRACT")
            require(info["revision"]==report["revision"]and info["table"]==h,"E_SNAPSHOT")
            require(report["contract"]==sha256(f.read_bytes().removeprefix(b"\xef\xbb\xbf")).hexdigest(),"E_SNAPSHOT")
            self.verified[pid]=(lib,f,h)
        require(self.seal==snapshot(self.extra),"E_SNAPSHOT")
        self.actions.append("list")
        rows=self.list_rows()
        if isinstance(rows,dict):raise editor.Unsupported(rows["error"])
        self.forms=editor.beh.inventory(self)
        self.text=normalize("NFC",request)
        require(not re.search(r"그대로|유지|대신|제외|빼고|건드리",self.text),"E_INTENT")
        self.hints=intervals.cues(request)
        intent=editor.read_request(request,self.forms)
        words=data["terms"]
        require(type(words)is dict and 1<=len(words)<=128,"E_CONTRACT")
        found=[]
        for word,term in words.items():
            exact(term,"kind unit")
            require(re.fullmatch(r"[가-힣]{2,24}",word)and term["kind"]in editor.beh.KINDS and
                    type(term["unit"])is str and 1<=len(term["unit"])<=96 and "\0"not in term["unit"],"E_CONTRACT")
            # Require a complete word. A substring of a different fee is not a rule.
            if re.search(r"(?<!\w)"+word+r"(?:을|를|이|가|은|는|만|도|의)?(?!\w)",normalize("NFC",request)):
                found.append(word)
        require(len(found)==1,"E_KIND")
        self.word=found[0]
        self.term=words[self.word]
        require(not intent.kind or intent.kind==self.term["kind"],"E_KIND")
        self.actions.append("edit")
        return self.resolve(replace(intent,kind=self.term["kind"]))

    def review(self,a):
        row=self.refs[a["target"]]
        link,=[r for r in editor.beh.ui.load(self.inputs[1],self.initial[1])["imports"]if r["alias"]==row["alias"]]
        pid=link["packageId"]
        binding=self.policy["packages"][pid]
        require(not binding["protected"],"E_PROTECTED")
        require(link["revision"]==binding["revision"],"E_SNAPSHOT")
        lib,f,h=self.verified[pid]
        node=row["statement"]["id"]
        path=row["paths"][a["at"]-1]
        require(self.seal==snapshot(self.extra)and self.hashes()==self.initial,"E_SNAPSHOT")
        try:
            report=self.native("units",lib,"--check",f,"--expect-unit",node,path,self.term["unit"])
        except ValueError as error:
            raise editor.Unsupported("E_UNIT_CHECK")from error
        require(report["package"]==pid and report["revision"]==link["revision"]and
                report["contract"]==sha256(f.read_bytes().removeprefix(b"\xef\xbb\xbf")).hexdigest(),"E_SNAPSHOT")
        site,=[x for x in report["sites"]if (x["node"],x["path"])==(node,path)]
        require(site["value"]==str(a["old"]),"E_SNAPSHOT")
        # Check the units explicitly written in the request, independently of
        # the vocabulary entry. The restricted adapter requires simple units
        # and a counter after each amount. The native compiler is more general.
        package=editor.beh.ui.load(lib,self.initial[self.inputs.index(lib)])
        fn,=[n for n in package["nodes"]if n["id"]==row["functionId"]]
        declarations={x["node"]:x["powers"]for x in report["sites"]if x["path"]=="-"}
        def single(child):
            powers=declarations[child["id"]]
            require(len(powers)==1 and next(iter(powers.values()))==1,"E_UNIT_LABEL")
            return next(iter(powers))
        quantity,amount=map(single,fn["children"][:2])
        require(quantity!=amount,"E_UNIT_LABEL")
        suffixes=re.findall(r"[0-9]+\s*([가-힣A-Za-z_]*)",self.text)
        for j,suffix in enumerate(suffixes):
            label=quantity if j<len(suffixes)-2 or self.term["kind"]=="기준"else amount
            require(suffix.startswith(label)and re.fullmatch(
                r"(?:에서|부터|까지|이상|이하|초과|미만|보다|으로|로|을|를|씩|만큼|만|더|이야|입니다|인데|짜리|에|이|가|은|는|이전|미만이면|이상이면|이하일|미만일)?",
                suffix[len(label):]),"E_UNIT_LABEL")
        self.witness=dict(term=self.word,**self.term,package=pid,revision=link["revision"],
                          policy=self.seal[0],table=h,site=site)
        return super().review(a)

    def accept_plan(self,plan,tail):
        result=super().accept_plan(plan,tail)
        require(self.seal==snapshot(self.extra),"E_SNAPSHOT")
        result["units"]=self.witness
        result["reviewHash"]=base.key(base.wire([self.seal[0],result["ticket"],self.witness]))
        return result

def inspect(source,lock,libraries,policy,request):
    try:
        actor=Review(source,lock,libraries,policy)
        result=actor.run(request)["result"]
        if actor.seal!=snapshot(actor.extra):result=dict(status="stale")
        return dict(result,saved=False)
    except (ValueError,KeyError,IndexError,TypeError,OSError,subprocess.SubprocessError,RecursionError)as e:
        return dict(status="unsupported",saved=False,
                    reason=str(e)if re.fullmatch("E_[A-Z_]+",str(e))else "E_CONTRACT")
if __name__=="__main__":
    parser=argparse.ArgumentParser(description="프로젝트 용어와 단위를 확인하고 저장 없이 검토합니다.")
    for n in ("source","lock","policy","request"):parser.add_argument("--"+n,required=True)
    parser.add_argument("--library",action="append",dest="libraries",required=True)
    print(base.wire(inspect(**vars(parser.parse_args()))))
