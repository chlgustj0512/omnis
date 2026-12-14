"""Preview one record declaration via an input path. Keep direct-only controls for replay."""
from dataclasses import dataclass
from hashlib import sha256
import json
import unicodedata

from omnis_view import parse_reply


@dataclass(frozen=True, order=True)
class Input:
    module: str
    function: str
    parameter: str
    record_module: str
    record: str
    declaration: str
    source: str

    def visible(self):
        return [self.module,self.function,self.parameter,self.record_module,self.record]


def candidates(package, function=None):
    """Read the existing typed references. Never infer identity from like spellings."""
    nodes={n["id"]:n for n in package["nodes"]}
    if len(nodes)!=len(package["nodes"]):
        raise ValueError("E_DUPLICATE")
    for f in nodes.values():
        if f["kind"]!="function":
            continue
        a=f["attributes"]
        if function is not None and a["name"]!=function:
            continue
        for ref in f["children"]:
            p=nodes[ref["id"]]
            if p["kind"]!="input":
                continue
            b=p["attributes"]
            t=b["type"]
            if type(t) is list and len(t)==2 and t[0]=="record":
                r=nodes[t[1]]
                if r["kind"]!="record":
                    raise ValueError("E_TYPE")
                c=r["attributes"]
                yield Input(a.get("module",""),a["name"],b["name"],c.get("module",""),c["name"],r["id"],p["id"])


def package_inputs(path,invoke,function=None):
    """Native validation is required even for a negative result."""
    if function is not None:
        function=unicodedata.normalize("NFC",function)
    raw=path.read_bytes()
    stamp=sha256(raw).hexdigest()
    document=json.loads(raw)
    rows=sorted(candidates(document,function))
    ids=[r.source for r in rows]
    detail=json.loads(invoke("locate",path,"--type",*ids,"--expect-sha256",stamp))
    if detail["revision"]!=document["revision"] or detail["fileSha256"]!=stamp:
        raise ValueError("E_REVISION")
    if not ids:
        return rows,stamp,document["revision"]
    for r,s in zip(rows,detail["statements"],strict=True):
        t=s["type"]
        if s["id"]!=r.source or s["kind"]!="input" or t["state"]!="declared" or len(t["parts"])!=1:
            raise ValueError("E_INPUT")
        d=t["parts"][0]["declaration"]
        if (d["id"],d.get("module",""),d["name"])!=(r.declaration,r.record_module,r.record):
            raise ValueError("E_TARGET")
    return rows,stamp,document["revision"]


class InputWindow:
    """Use one immutable snapshot per request. No persistent shorthand or implicit owner selection."""
    def __init__(self,rows,stamp,revision,function,new_name,scope):
        self.rows=tuple(sorted(rows))
        self.function=unicodedata.normalize("NFC",function)
        self.stamp=stamp
        self.revision=revision
        self.new_name=unicodedata.normalize("NFC",new_name)
        data=["input-types/1",scope,stamp,revision,self.function,self.new_name,[vars(r) for r in self.rows]]
        self.window=sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

    def view(self):
        return [[i,*r.visible()] for i,r in enumerate(self.rows,1)]

    def resolve(self,window,stamp,response):
        if window!=self.window or stamp!=self.stamp:
            raise ValueError("E_STALE")
        obj=parse_reply(response)
        if type(obj)!=dict or set(obj)!={"move"} or type(obj["move"])!=str:
            raise ValueError("E_ACTION")
        token=obj["move"]
        if token=="stop":
            return None
        if not (token.isascii() and token.isdecimal() and len(token)<=8 and token[0]!="0"
                and 1<=int(token)<=len(self.rows)):
            raise ValueError("E_ROW")
        row=self.rows[int(token)-1]
        if row.function!=self.function:
            raise ValueError("E_SCOPE")
        return row

    def exact(self,module=None):
        """Unique declaration, not necessarily a single use. Do not pick a first match."""
        if module is not None:
            module=unicodedata.normalize("NFC",module)
        matches={r.declaration:r for r in self.rows
                 if r.function==self.function and (module is None or module==r.module)}
        return next(iter(matches.values())) if len(matches)==1 else None

    def by_module(self,window,stamp,response):
        """An empty module means no qualifier, never a fallback to a first row."""
        if window!=self.window or stamp!=self.stamp:
            raise ValueError("E_STALE")
        obj=parse_reply(response)
        if type(obj)!=dict or set(obj)!={"module"} or type(obj["module"])!=str:
            raise ValueError("E_ACTION")
        module=unicodedata.normalize("NFC",obj["module"]) or None
        if module is not None and not any(r.module==module and r.function==self.function for r in self.rows):
            raise ValueError("E_MODULE")
        return self.exact(module)


def main():
    import argparse
    from pathlib import Path
    import subprocess
    from omnis_view import ROOT
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("package",type=Path)
    cli.add_argument("function")
    cli.add_argument("--module")
    cli.add_argument("--input")
    cli.add_argument("--via")
    cli.add_argument("--paths",action="store_true")
    cli.add_argument("--rename")
    cli.add_argument("--out",type=Path)
    cli.add_argument("--expect-window")
    cli.add_argument("--exe",type=Path,default=ROOT/"build/standalone/omnis-build.exe")
    args=cli.parse_args()
    if (args.out is None)!=(args.expect_window is None) or (args.out and not args.rename):
        cli.error("후보를 만들 때는 --rename, --expect-window, --out을 함께 사용하세요.")
    def invoke(*cmd):
        result=subprocess.run([args.exe,*cmd],capture_output=True,timeout=120)
        if result.returncode:
            raise ValueError(result.stderr.decode("utf8").strip())
        return result.stdout.decode("utf8").strip()
    try:
        path=args.package.resolve()
        stamp=sha256(path.read_bytes()).hexdigest()
        query=[unicodedata.normalize("NFC",args.function)]
        for k in ("module","input","via"):
            value=getattr(args,k)
            if value is not None:
                query.extend(["--"+k,unicodedata.normalize("NFC",value)])
        result=json.loads(invoke("inputs",path,*query,*(["--paths"] if args.paths else [])))
        new_name=unicodedata.normalize("NFC",args.rename or "")
        snapshot=["input-types/2",str(path),stamp,result["revision"],query,new_name,result.get("target")]
        result["window"]=sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        if sha256(path.read_bytes()).hexdigest()!=stamp:
            raise ValueError("E_STALE")
        if args.out:
            if result["window"]!=args.expect_window:
                raise ValueError("E_STALE")
            if result["status"]!="unique":
                raise ValueError("E_AMBIGUOUS" if result["candidates"] else "E_MISSING")
            if args.out.resolve()==path or args.out.exists():
                raise ValueError("E_EXISTS")
            result["candidateRevision"]=invoke("patch",path,result["revision"],args.out,result["target"]["id"],"name",new_name)
        print(json.dumps(result,ensure_ascii=False,separators=(",",":")))
    except (OSError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired) as err:
        cli.exit(1,str(err)+"\n")


if __name__=="__main__":
    main()
