"""Exercise a clean Windows checkout without model calls or private trial data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import subprocess
import sys

import check_first_run
import check_bound
import check_explicit
import check_retry_costs
import check_guard_demo
import check_relations
import check_aggregate
import check_pagination
import check_rows
import check_transactions
import check_guard_public
import check_guards_native
import smoke_where
import smoke_guard
import verify_shared

ROOT=Path(__file__).resolve().parents[1]
PROGRAMS=[
    ("01-혼용-더하기","5",()),
    ("02-정확한-계산","참",()),
    ("03-함수와-분기","10",()),
    ("04-큰-정수",str(2**100),()),
    ("values/연락처","등록된 연락처 없음",()),
    ("collections/점수판","60",()),
    ("records/선수","[30, 35]",("득점전후",)),
    ("tasks/저녁준비","성공(성공(13))",()),
    ("tasks/한칸전달","성공(7)",()),
    ("tasks/게임입력전달","성공(입력표본(위치: 좌표(가로: -12, 세로: 34), 누름: 모름, 압력: 없음))",()),
    ("circuits/한자리덧셈","0b10",()),
    ("rv64/연속득점","140",()),
]

def examples(exe):
    def run(*args):
        res=subprocess.run([exe,*args],capture_output=True,timeout=60)
        if res.returncode or res.stderr:raise RuntimeError((args,res.returncode,res.stderr.decode("utf8")))
        return res.stdout.decode("utf8").replace("\r\n","\n").removesuffix("\n")
    with TemporaryDirectory(prefix="옴니스 예제 ") as tmp:
        for name,expected,entry in PROGRAMS:
            source=ROOT/"examples"/(name+".omni")
            image=Path(tmp)/(source.stem+".obc")
            actual=run("run",source,*entry)
            run("build",source,image)
            compiled=run("run",image,*entry)
            assert actual==compiled==expected,(name,expected,actual,compiled)
    return len(PROGRAMS)

def test(exe):
    if not __debug__:raise ValueError("Assertions required")
    count=examples(exe)
    print(f"직접 실행과 빌드 후 실행 일치 · {count}개 예제")
    legacy=check_first_run.check(exe)
    print(f"첫걸음 · 실행기 위치 {legacy['locations']}곳과 누락 안내")
    relations=check_relations.check(exe)
    print(f"표 결합 · SQL과 {relations['batch']['sqlComparisons']}건 대조, 주문 없음과 0원 구분 확인")
    aggregate=check_aggregate.check(exe)
    print(f"주문표 · {aggregate['orders']:,}행 저장과 재대조, 마지막 행 오류 시 원본 보존")
    report=aggregate["groupedReport"]
    print(f"고객표 · 주문 {report['orders']:,}건을 {report['customers']:,}명으로 집계, 마지막 고객과 역순 거절 확인")
    print(f"미정렬 고객표 · 1MiB로 주문 {report['mixedOrders']:,}건, 고객 {report['mixedCustomers']:,}명 저장 및 재대조")
    print(f"색인 고객표 · 역순 {report['indexedCustomers']:,}명을 8MiB로 저장하고 고객순 결과와 대조")
    print(f"결제표 · 정수 표기와 복원 {aggregate['integerRoundTrips']}건, 금액 없음과 0원·환불·결제 모름 구분")
    print(f"결제 집계 · SQL로 그룹 {aggregate['batch']['sqlGroups']}개 대조, 두 모듈 연결 {aggregate['linkedCases']}건 확인")
    paged=check_pagination.check(exe)
    print(f"쪽 조회 · 정렬 결과 {paged['batch']['sqlTables']}개 표 대조, 기존 구조 {paged['links']['stableNodes']}개 보존")
    rows=check_rows.check(exe)
    stats=rows["batch"]
    print(f"행 관리 · {stats['scenarios']}가지, 삭제 정책 SQL 대조 {stats['sqlAllowed']+stats['sqlBlocked']}건, 필드 이름 변경 후 ID {rows['links']['stableNodes']}개 보존")
    tx=check_transactions.check(exe)
    print(f"거래 처리 · {tx['batch']['scenarios']}가지, 이체 SQL 대조 {tx['app']['sqlPairs']}쌍, 연결 제어 {tx['app']['channelCases']}건")
    edit=smoke_where.check(exe)
    print(f"조건으로 찾기 · 사본 {edit['copies']}개 일치, 관찰값 {edit['observations']}개 확인")
    guarded=smoke_guard.check(exe)
    print(f"유지 조건 · 함수 검사 {guarded['probes']}건, 거절 확인 {len(guarded['blocked'])}건, 원본·사본 관찰 {guarded['observations']}건")
    native=check_guards_native.check(exe)
    print(f"한영 대조 · 유지 조건 {native['cases']}개, 함수 실행 {native['runs']}회")
    bound=check_bound.check(exe)
    print(f"직접 수정 대조 · 거절 {bound['rejected']}건, 허용 {bound['accepted']}건")
    explicit=check_explicit.check(exe)
    print(f"명시적 변경과 유지 · 동작 대조 {explicit['behaviorChecks']}건, 거절 확인 {len(explicit['refused'])}건")
    demo=check_guard_demo.check(exe)
    print(f"요금 실습 · 대화 {demo['demoSessions']}건, 사본과 빌드의 실행값 {demo['observations']}건")
    for folder in ("aim-0.23","where-0.23","guard-0.23"):
        info=check_guard_public.check() if folder=="guard-0.23" else verify_shared.audit(ROOT/"output"/folder)
        print(f"{folder} · 대화 {info['sessions']}건과 모델 호출 {info['modelCalls']}건 집계 일치")
    retry=check_retry_costs.audit()
    print(f"150차 기록 검산 · {retry['sessions']}개 대화의 모델 호출 {retry['modelCalls']}건, 새 호출 없음")
    print("저장소 검사 통과")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="새 옴니스 작업 폴더의 실행기와 결과 집계 확인")
    parser.add_argument("exe",type=Path,nargs="?",default=ROOT/"build/first/omnis.exe")
    test(parser.parse_args().exe.resolve(strict=True))
