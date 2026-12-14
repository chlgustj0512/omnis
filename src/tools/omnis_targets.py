"""Optional source of target names for structured replies. Never applies a change."""
import importlib.util
import hashlib
import json
from pathlib import Path
import sys

def load_adapter():
    # Keep -I compatible. Resolve only the sibling shipped with this tool.
    path=Path(__file__).resolve().with_name("omnis_review.py")
    spec=importlib.util.spec_from_file_location("_omnis_local_review",path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def target_schema(schema,session,refs):
    """Called on a fresh per-turn schema, after the ordinary completeness checks."""
    if not session or not refs or "edit"not in schema["properties"]["tool"]["enum"]:
        return
    for label,row in refs.items():
        if label!=row["alias"]+"::"+row["function"]:
            raise ValueError("E_ADDRESS")
    schema["properties"]["target"]["enum"]=list(refs)

class TargetChoice:
    """Mixin for the read-only review session and for its isolated test double."""
    restrict_names=True

    def tools(self):
        if self.closed:return []
        return ["list","source","edit","ask"]

    def run(self,request,respond,rule=None):
        sent=[]
        def offer(messages,schema,i):
            if self.restrict_names:
                target_schema(schema,self.session,self.refs)
            encoded=json.dumps(schema,ensure_ascii=False,separators=(",",":")).encode("utf8")
            sent.append((tuple(schema["properties"]["target"].get("enum",())),hashlib.sha256(encoded).hexdigest()))
            return respond(messages,schema,i)
        params=[]if rule is None else [rule]
        result=super().run(request,offer,*params)
        for t,(names,actual)in zip(result["turns"],sent,strict=True):
            t["targets"]=list(names)
            t["baseSchema"]=t["schema"]
            t["schema"]=actual
        return result

if __name__=="__main__":
    sys.dont_write_bytecode=True
    review=load_adapter()
    class Preview(TargetChoice,review.Review):
        pass
    review.Review=Preview
    try:review.main()
    except (KeyError,TypeError,ValueError,OSError,review.subprocess.SubprocessError,review.http.client.HTTPException)as error:
        print(review.wire(dict(status="error",saved=False,reason=str(error)if review.re.fullmatch("E_[A-Z_]+",str(error))else "E_REVIEW")))
        raise SystemExit(2)
