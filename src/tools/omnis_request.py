"""Opt-in, read-only request preview. Does not call a model or save a project."""
import argparse
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
import sys

if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_behavior",Path(__file__).with_name("omnis_behavior.py"))
app=module_from_spec(spec)
spec.loader.exec_module(app)

def preview(source,lock,libraries,request):
    actor=app.Review(source,lock,libraries)
    try:
        rows=actor.catalog()
        if not isinstance(rows,list):return dict(status="unsupported",reason=rows["error"])
        role,kind,band,old,new,_=app.evidence(request,actor.forms)
        choice=role+" | "+kind
        result=actor.propose(request,choice)
        if actor.hashes()!=actor.initial:return dict(status="stale")
        if result.get("status")!="review":return dict(status="unsupported",reason=result.get("error","E_PLAN"))
        return dict(result,interpretation=dict(use=role,field=kind,band=band,old=old,new=new))
    except app.Unsupported as error:
        return dict(status="unsupported",reason=str(error))
    finally:
        actor.closed=True
        actor.refs={};actor.choices={};actor.forms={};actor.session=None

def main():
    parser=argparse.ArgumentParser(description="한국어 요청에서 두 구간 계산의 변경을 읽고 실행 결과를 검토합니다. 파일을 변경하지 않습니다.")
    parser.add_argument("--source",required=True)
    parser.add_argument("--lock",required=True)
    parser.add_argument("--library",action="append",required=True)
    parser.add_argument("--request",required=True)
    options=parser.parse_args()
    result=preview(options.source,options.lock,options.library,options.request)
    print(app.wire(dict(result,saved=False)))
if __name__=="__main__":
    try:main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,app.base.subprocess.SubprocessError)as error:
        why=str(error)if app.re.fullmatch("E_[A-Z_]+",str(error))else "E_REVIEW"
        print(app.wire(dict(status="error",saved=False,reason=why)))
        raise SystemExit(2)
