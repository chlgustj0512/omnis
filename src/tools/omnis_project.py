"""Public project command. Let checked labels participate in Korean amount parsing.
Load a private instance so the sealed experiment and other clients are unchanged.
"""
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
from unicodedata import normalize
import argparse,re,sys
if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_project_rebind",Path(__file__).with_name("omnis_rebind.py"))
copy=module_from_spec(spec)
spec.loader.exec_module(copy)
original=copy.editor.read_request

def parse(text,forms):
    try:return original(text,forms)
    except copy.editor.Unsupported as error:
        if str(error)!="E_VALUE":raise
    # The original reader knows a fixed set of counters. Separate the unit
    # from the Korean directional particle for the final number only. The
    # unmodified text is still required by Project.review for every label.
    text=normalize("NFC",text)
    numbers=list(re.finditer("[0-9]+",text))
    copy.require(2<=len(numbers)<=4,"E_VALUE")
    end=numbers[-1].end()
    match=re.match(r"\s*([가-힣A-Za-z_]{1,32}?)\s*(으로|로|만큼)(?=$|[\s.,!?])",text[end:])
    copy.require(match,"E_VALUE")
    return original(text[:end]+match[2]+text[end+match.end():],forms)

# Only the policy-requiring Project path is exposed. It independently checks
# the original labels against the exact declaration and statement before save.
copy.editor.read_request=parse
run=copy.run

def main():
    parser=argparse.ArgumentParser(description="원본을 유지한 채 검토한 변경을 새 옴니스 프로젝트로 저장합니다.")
    parser.add_argument("--project",required=True)
    parser.add_argument("--request",required=True)
    parser.add_argument("--expect")
    parser.add_argument("--out")
    opt=parser.parse_args()
    result=run(opt.project,opt.request,opt.expect,opt.out)
    print(copy.wire(result))
    return 0 if result["status"]in ("review","saved")else 2
if __name__=="__main__":sys.exit(main())
