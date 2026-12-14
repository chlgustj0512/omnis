"""Read-only entry point. Stop on a question even when it carries other fields."""
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
import sys
if __name__=="__main__":sys.dont_write_bytecode=True

def load(name):
    spec=spec_from_file_location("_"+name,Path(__file__).with_name(name+".py"))
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

candidate=load("omnis_behavior")
guard=load("omnis_checked")
base=candidate.base

class Review(candidate.Review):
    def run(self,request,respond,rule=candidate.RULE):
        def protected(messages,schema,i):
            reply=respond(messages,schema,i)
            answer=guard.decide(reply["answer"])
            if not candidate.parse(answer,schema["properties"]["tool"]["enum"]):
                raise ValueError("E_INPUT")
            return dict(reply,answer=answer)
        try:
            return super().run(request,protected,rule)
        finally:
            self.closed=True
            self.refs={};self.choices={};self.forms={};self.session=None

if __name__=="__main__":
    candidate.Review=Review
    try:candidate.main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,base.subprocess.SubprocessError,base.http.client.HTTPException)as exc:
        why=str(exc)if base.re.fullmatch("E_[A-Z_]+",str(exc))else "E_REVIEW"
        print(base.wire(dict(status="error",saved=False,reason=why)))
        raise SystemExit(2)
