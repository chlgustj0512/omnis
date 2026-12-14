"""Build a separate read-only kit, without altering the tested guard or grading path."""
from unittest.mock import patch
from pathlib import Path
import sys
import package_repeat as old
from trial_condition import ROOT,OUT,f

ZIP=OUT/"OMNIS_변경시점_Windows-x64.zip"
REPORT=OUT/"kit.json"
SOURCE=ROOT/"src/tools/clauses/approval.py"
def compose():
    head,sep,body=old.SOURCE.read_bytes().partition(b"class PendingReview:")
    assert sep and b"def question(" in head
    return SOURCE.read_bytes()+b"\n\n"+sep+body


def load_guard():
    # Run exactly the source distributed in the development kit.
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=ROOT/"tmp") as temp:
        p=Path(temp)/"pending.py"
        p.write_bytes(compose())
        return f.module("approval_probe",p)


guard=load_guard()


original=old.files


def files():
    data=original()
    data["pending.py"]=compose()
    helptext=data["안내.txt"].decode("utf-8-sig")
    data["안내.txt"]=("124번 시험 후 개발판 · 조건확인.cmd에서 두 문장을 각각 입력해 보세요.\n"
        "적용 날짜는 이미 정해졌어. 오늘부터 접수비를 12원으로 해 줘.\n"
        "결재가 끝난 다음에만 접수비를 12원으로 해 줘.\n"
        "자동 검사는 일부 표현에만 반응합니다. 아무 메시지가 없어도 승인으로 간주하지 마세요.\n\n"
        +helptext).encode("utf-8-sig")
    return data


def check(record=False):
    with patch.multiple(old,ZIP=ZIP,REPORT=REPORT,files=files):
        return old.check(record)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    print(check("--record" in sys.argv)["zip"])
