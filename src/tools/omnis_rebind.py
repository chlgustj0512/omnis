"""Checked copies for unit-annotated ONS projects. The original is read-only."""
import argparse
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
import json,os,re,subprocess,sys,tempfile
from pathlib import Path
from time import perf_counter
from unicodedata import normalize

HERE=Path(__file__).resolve().parent
if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_copy_units",HERE/"omnis_measured.py")
units=module_from_spec(spec)
spec.loader.exec_module(units)
editor=units.editor
base=units.base
require=editor.require
wire=base.wire
PREVIOUS=units.intervals.Review
load=editor.beh.ui.load

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def read(path):
    return load(path,digest(path))

class Straight:
    """Track local scalar assignments in source order. Only affine results.
    Substitute a reduced pair at reads, not a growing copy of the previous tree.
    Preserve each literal's address in the *original* statement."""
    def __init__(self,nodes,records):
        row=records[0][1]
        self.alias=row["alias"]+"::"+row["function"]
        fn=nodes[row["functionId"]]
        require(fn["kind"]=="function"and fn["attributes"]["visibility"]=="public")
        parts=[nodes[e["id"]]for e in fn["children"]]
        require(3<=len(parts)<=66 and [e["kind"]for e in parts[:2]]==["input","output"])
        require(all(e["attributes"]["type"]=="integer"for e in parts[:2]))
        self.arg=parts[0]["id"]
        self.body=parts[2:]
        require(self.body[-1]["kind"]=="return"and all(e["kind"]in ("var","const","set")for e in self.body[:-1]))
        self.claims={r["statement"]["id"]:(k,r)for k,r in records}
        require(len(records)==len(self.claims))
        self.sites=[]
        self.before=self.evaluate()
        require(0<len(self.sites)<=64 and not self.claims)
    def evaluate(self,edit=None):
        env={self.arg:(1,0)}
        for index,n in enumerate(self.body):
            attr=n["attributes"]
            sites={}
            def expand(expr,path="$",depth=0):
                require(depth<=60)
                if expr[0]=="ref":
                    m,b=env[expr[1]]
                    return ["binary","+",["binary","*",["integer",str(m)],["ref",self.arg]],["integer",str(b)]]
                if expr[0]=="integer":
                    sites[path]=int(expr[1])
                    if edit and (index,path)==(edit[0].index,edit[0].path):
                        return ["integer",str(edit[1])]
                    return expr
                require(expr[0]in ("unary","binary"))
                args=[expand(expr[2],path+".L",depth+1)]
                if expr[0]=="binary":args.append(expand(expr[3],path+".R",depth+1))
                return [expr[0],expr[1],*args]
            line=editor.beh.affine(expand(attr["value"]),self.arg,{})
            require(all(v.bit_length()<=4096 for v in line),"E_SIZE")
            if sites and not edit:
                key,r=self.claims.pop(n["id"])
                require(list(sites)==r["paths"] and list(map(str,sites.values()))==r["values"])
                require(n["kind"]==r["statement"]["kind"])
                self.sites.extend(editor.Site(key,j,p,v,index,None)for j,(p,v)in enumerate(sites.items(),1))
            if n["kind"]=="return":return editor.Table((),(line,))
            env[attr["target"]if n["kind"]=="set"else n["id"]]=line
    def change(self,site,new):
        return self.evaluate((site,new))

def formula(nodes,records):
    root=nodes[records[0][1]["functionId"]]
    return (editor.Tree if len(root["children"])==3 else Straight)(nodes,records)
# Only the private editor loaded above uses this extension.
editor.beh.Formula=formula

class Capture:
    """Keep the exact native proof behind the preview, never trust a client plan."""
    def accept_plan(self,plan,tail):
        result=super().accept_plan(plan,tail)
        self.plan=deepcopy(plan)
        self.tail=tuple(tail)
        return result

class Plain(Capture,PREVIOUS):
    """Explicit no-metadata case used in paired tests only."""
    pass

class Project(Capture,units.Review):
    """Both policies use the same contract and permissions. In late mode,
    choose independently, then check the choice against the local glossary."""
    late=False
    def process(self,request,respond,rule):
        self.first=(request,respond,rule)if self.late else None
        return super().process(request,respond,rule)
    def resolve(self,r):
        if self.first:
            args=self.first
            self.first=None
            self.actions.pop() # no attempt yet, only the shared preflight
            self.actions.pop() # use the already paid-for listing once
            return PREVIOUS.process(self,*args)
        require(self.term["kind"]==r.kind,"E_KIND")
        return super().resolve(r)
    def list_rows(self):
        if not hasattr(self,"listing"):self.listing=super().list_rows()
        return self.listing
    def expressions(self):
        return dict(formulas=super().expressions(),terms=self.policy["terms"])

def unchanged(actor):
    require(actor.initial==actor.hashes(),"E_SNAPSHOT")
    if isinstance(actor,Project):
        require(units.snapshot(actor.extra)==actor.seal,"E_SNAPSHOT")

def review(actor,request,respond=None):
    outcome=actor.run(request,respond)
    if outcome["status"]=="review":
        unchanged(actor)
        # Include the request as received. A different request must be previewed
        # afresh, even if it could produce the same underlying integer edit.
        result=outcome["result"]
        result["copyKey"]=base.key(wire(["omnis-copy/1",request,actor.initial,
                                         getattr(actor,"seal",[]),result["ticket"],result.get("reviewHash")]))
        actor.preview=deepcopy(result)
    return outcome

def only_change(before,after,change):
    """Compare every node, reference, child position and extension exactly."""
    expected=deepcopy(before)
    require(before["packageId"]==after["packageId"]==change["packageId"],"E_PACKAGE")
    require(before["revision"]!=after["revision"],"E_PRIOR")
    node,=[x for x in expected["nodes"]if x["id"]==change["statement"]["id"]]
    expr=node["attributes"]["value"]
    parts=change["literalPath"].split(".")
    require(parts[0]=="$","E_PATH")
    for edge in parts[1:]:
        require(expr[0]=="binary"and edge in ("L","R") or expr[0]=="unary"and edge=="L","E_PATH")
        expr=expr[2 if edge=="L"else 3]
    require(expr==["integer",change["old"]]and change["new"]!=change["old"],"E_PRIOR")
    expr[1]=change["new"]
    expected["revision"]=after["revision"]
    require(wire(expected)==wire(after),"E_SCOPE")

def native_text(actor,*args):
    started=perf_counter()
    p=subprocess.run([HERE/"omnis.exe",*map(str,args)],capture_output=True,timeout=30)
    actor.log.append(dict(command=args[0],rc=p.returncode,ms=round((perf_counter()-started)*1000,3)))
    require(not p.returncode and not p.stderr,"E_REBUILD")
    return p.stdout.decode().strip()

def table_lines(path):
    return path.read_bytes().decode("utf-8-sig").split("\n")

def contract(actor,source,target,old_table,new_table,change,work):
    old=actor.native("units",source,"--check",old_table)
    new=read(target)
    require(old["package"]==new["packageId"]and old["revision"]==read(source)["revision"],"E_UNIT_STALE")
    # Regenerate the complete set of sites. Carry only the trusted annotations
    # by (statement id, expression path), never by line number or display name.
    def split(line):
        fields=line.split("#",1)[0].split()
        if not fields:return None
        require(len(fields)==3,"E_TABLE")
        return tuple(fields[:2]),fields[2]
    old_rows=[s for line in table_lines(old_table)if(s:=split(line))]
    require(old_rows[0]==(("omnis-units/1",old["package"]),old["revision"]),"E_TABLE")
    labels=dict(old_rows[1:])
    require(len(labels)==len(old_rows)-1==len(old["sites"]),"E_TABLE")
    blank=work/"generated.units"
    native_text(actor,"units",target,"--template",blank)
    native_text(actor,"units",source,"--template",work/"previous.units")
    def comments(file):
        return {pair[0]:line.partition("#")[2]for line in table_lines(file)
                if (pair:=split(line))and pair[0][0]!="omnis-units/1"}
    prior=comments(work/"previous.units")
    fresh=comments(blank)
    require(prior.keys()==labels.keys()==fresh.keys(),"E_TABLE")
    result=[]
    for line in table_lines(old_table):
        item=split(line)
        if item:
            key,marker=item
            if key[0]=="omnis-units/1":line=line.replace(marker,new["revision"],1)
            else:
                require(labels.pop(key)==marker,"E_TABLE")
                head,sep,note=line.partition("#")
                if sep and note.removesuffix("\r")==prior[key]:
                    line=head+sep+fresh[key]+("\r"if note.endswith("\r")else "")
        result.append(line)
    require(not labels,"E_TABLE")
    encoding="utf-8-sig"if old_table.read_bytes().startswith(b"\xef\xbb\xbf")else "utf8"
    new_table.write_bytes("\n".join(result).encode(encoding))
    # Recheck every declared AND inferred dimension, not just the edited site.
    post=actor.native("units",target,"--check",new_table,"--expect-unit",change["statement"]["id"],
                      change["literalPath"],actor.witness["unit"],"--out",work/"unit.obc")
    require(post["revision"]==new["revision"]and post["package"]==old["package"],"E_UNIT_STALE")
    expected=deepcopy(old["sites"])
    site,=[s for s in expected if (s["node"],s["path"])==(change["statement"]["id"],change["literalPath"])]
    require(site==actor.witness["site"] and site["value"]==change["old"],"E_UNIT_SITE")
    site["value"]=change["new"]
    require(expected==post["sites"]and post["inferred"]==old["inferred"]and post["contract"]==sha256(new_table.read_bytes().removeprefix(b"\xef\xbb\xbf")).hexdigest(),"E_DIMENSION")
    return len(expected)

def validate_copy(actor,folder,work):
    plan=actor.plan
    change,=plan["changes"]
    pid=change["packageId"]
    require(plan["checksPassed"]and plan["format"]=="omnis-literal-plan/2"and
            plan["sourceSha256"]==actor.initial[0]and plan["lockSha256"]==actor.initial[1],"E_PLAN")
    source=folder/"program.omni"
    lock=folder/"omnis.lock"
    image=folder/"program.obc"
    require(digest(source)==actor.initial[0] and digest(lock)==plan["nextLockSha256"]and
            digest(image)==plan["imageSha256"],"E_SNAPSHOT")
    before_lock=load(actor.inputs[1],actor.initial[1])
    source_libs={read(p)["packageId"]:p for p in actor.inputs[2:]}
    packages={p["packageId"]:p for p in plan["packages"]}
    require(len(source_libs)==len(actor.inputs)-2==len(packages)==len(plan["packages"])and
            set(packages)==set(source_libs)and pid in packages,"E_PACKAGE")
    require({p.name for p in folder.iterdir()}=={"program.omni","program.obc","omnis.lock",*(k+".ons"for k in packages)},"E_SCOPE")
    for link in before_lock["imports"]:
        key=link["packageId"]
        require(link["revision"]==packages[key]["before"],"E_PRIOR")
        if key==pid:link["revision"]=packages[key]["after"]
    require(wire(read(lock))==wire(before_lock),"E_LOCK")
    flags=["--lock",lock]
    policy=deepcopy(actor.policy)if isinstance(actor,Project)else None
    checked=0
    for key,p in source_libs.items():
        target=folder/(key+".ons")
        flags.extend(["--library",target])
        old=load(p,actor.initial[actor.inputs.index(p)])
        new=read(target)
        require(packages[key]["before"]==old["revision"] and packages[key]["after"]==new["revision"],"E_PRIOR")
        if key==pid:only_change(old,new,change)
        else:require(p.read_bytes()==target.read_bytes(),"E_SCOPE")
        if policy is None:continue
        binding=policy["packages"][key]
        table=p.with_suffix(".units")
        dest=target.with_suffix(".units")
        require(binding["table"]==digest(table)and binding["revision"]==old["revision"],"E_UNIT_STALE")
        if key==pid:
            require(not binding["protected"]and actor.witness["package"]==key,"E_PROTECTED")
            checked=contract(actor,p,target,table,dest,change,work)
            binding.update(table=digest(dest),revision=new["revision"])
        else:
            dest.write_bytes(table.read_bytes())
            require(digest(dest)==binding["table"],"E_SNAPSHOT")
            actor.native("units",target,"--check",dest)
    if policy is not None:
        policy["lock"]=digest(lock)
        terms=folder/"terms.json"
        terms.write_bytes((json.dumps(policy,ensure_ascii=False,indent=2)+"\n").encode())
        require(read(terms)==policy,"E_CONTRACT")
    new_image=work/"rebuilt.obc"
    native_text(actor,"build",source,new_image,*flags)
    require(digest(new_image)==plan["imageSha256"],"E_REBUILD")
    for probe in plan["probes"]:
        args=[v for a in probe["args"]for v in ("--arg",a)]
        value=native_text(actor,"run",new_image,probe["entry"],*args)
        require(probe["pass"]and value==probe["after"],"E_PROBE")
    return dict(checkedUnits=checked,checkedProbes=len(plan["probes"]),package=pid,
                before=packages[pid]["before"],after=packages[pid]["after"],
                files={p.name:digest(p)for p in sorted(folder.iterdir())})

def publish(actor,expected,destination):
    require(os.name=="nt","E_PLATFORM")
    dest=Path(destination).absolute()
    require(not os.path.lexists(dest)and dest.parent.is_dir(),"E_DESTINATION")
    require(bool(expected)and expected==actor.preview["copyKey"]and actor.plan["ticket"]==actor.preview["ticket"],"E_PRIOR")
    unchanged(actor)
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".omnis-",ignore_cleanup_errors=True)as d:
        work=Path(d)
        folder=work/"copy"
        receipt=actor.native("save-literals",*actor.tail,"--expect",actor.plan["ticket"],"--out",folder)
        require(receipt==actor.plan,"E_PLAN")
        proof=validate_copy(actor,folder,work)
        unchanged(actor)
        # Windows rename on the same volume refuses an existing destination.
        # No further fallible validation after the single publication point.
        os.rename(folder,dest)
    return dict(status="saved",saved=True,copyKey=expected,change=actor.preview["change"],**proof)

def project(directory):
    root=Path(directory)
    return root/"program.omni",root/"omnis.lock",sorted(root.glob("*.ons")),root/"terms.json"

def run(folder,request,expected=None,out=None):
    try:
        require((expected is None)==(out is None),"E_ARGUMENT")
        actor=Project(*project(folder))
        result=review(actor,request)["result"]
        if result["status"]=="review"and expected is not None:
            return publish(actor,expected,out)
        return dict(result,saved=False)
    except (ValueError,KeyError,IndexError,TypeError,OSError,subprocess.SubprocessError,RecursionError)as exc:
        return dict(status="rejected",saved=False,reason=str(exc)if re.fullmatch("E_[A-Z_]+",str(exc))else "E_COPY")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="단위와 용어를 확인한 뒤 별도의 새 사본을 만듭니다.")
    parser.add_argument("--project",required=True)
    parser.add_argument("--request",required=True)
    parser.add_argument("--expect")
    parser.add_argument("--out")
    options=parser.parse_args()
    response=run(options.project,options.request,options.expect,options.out)
    print(wire(response))
    if response["status"]not in ("review","saved"):raise SystemExit(2)
