"""One checked refactoring, one new directory. No writes to the project."""
import argparse
from contextlib import ExitStack, redirect_stdout
from copy import copy
from hashlib import file_digest, sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unicodedata import normalize

from refactor_ops import (Edit, Refusal, descend, encode, function, has_effect_primitive,
                          index, invariant, move_module, require, serialize)
from refactor_block import Block, NUMBER
from refactor_explore import explore, function_root
from refactor_inline import Inline, resolve_caller
import refactor_fold
import refactor_app
import refactor_anchor
import refactor_tasks
from refactor_inputs import InputChange, TaskChecks, entry_policy
import refactor_trace
import refactor_task_files
import refactor_value
from refactor_share import Share
from refactor_scope import (Workspace, absolute, affected, app_bindings, bind_cases, identity,
                            kept_apps, kept_locks, manifest, parse_links, preserve_versions, verify_kept)

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return sha256(data).hexdigest()


def is_input_list(path):
    return path.suffix.lower() == ".omapp"


def cli():
    p = argparse.ArgumentParser(description="원본과 사본을 함께 실행하고 구조 변경을 검토합니다.",
                                allow_abbrev=False)
    p.add_argument("source", type=Path, help="단독 원문·패키지, 연결 앱 또는 .omapp 입력 목록")
    p.add_argument("action", choices=["guide", "assist", "explore", "anchor", "extract", "block", "bundle", "signature", "reorder", "inline", "value", "move", "share"])
    p.add_argument("target", nargs="?", default="", help="anchor의 기준 패키지(.ons), 함수·묶음 이름, 소속::이름 또는 옮길 모듈의 별명")
    p.add_argument("item", nargs="?", default="", help="값 이름 또는 반환, 문장 범위(시작..끝, @direct:값, @chain:값), 새 묶음 이름, signature의 새 내부 함수, inline의 호출 함수 또는 @all, value의 칸=자료형 또는 입력=자료형, 이동 목적지 별명")
    p.add_argument("name", nargs="?", help="분리할 새 함수 이름, 묶음 입력을 받을 내부 함수 이름 또는 inline의 선택 문장, value의 다음 항목=자료형")
    p.add_argument("more", nargs="*", default=[], metavar="항목=자료형", help="value에서 함께 지정할 항목들. 기존 묶음은 항목=@이름")
    p.add_argument("--also", action="append", nargs=3, default=[], metavar=("앱", "함수", "값"),
                   help="share에서 같은 계산을 공용 함수로 바꿀 곳. 기준 앱은 @main, 다른 앱은 원문 상대 경로")
    p.add_argument("--lock", type=Path, help="앱의 잠금 파일")
    p.add_argument("--source", dest="extra_sources", type=Path, action="append", default=[],
                   help="앱 함수 조회·분리와 입력 변경 시 제작 순서대로 추가 원문을 지정합니다.")
    p.add_argument("--app-file", help="한 원문만 조회·수정합니다. 단독 .omni도 앱 원문으로 편집해 기존 표기를 보존합니다.")
    p.add_argument("--edit-library", action="append", default=[], metavar="별명",
                   help=".omapp 사본에서 식을 분리할 패키지의 별명. 패키지별로 지정하면 잠금도 함께 갱신합니다.")
    scope = p.add_mutually_exclusive_group()
    scope.add_argument("--siblings", action="store_true", help="잠금 폴더에서 같은 판본을 쓰는 다른 앱까지 함께 검증")
    scope.add_argument("--workspace", type=Path, help="하위 폴더까지 바뀔 패키지와 직접 연결된 앱을 검사. 추가 앱 예시에 변경 대상 .ons를 지정하면 그 패키지도 단독 실행")
    p.add_argument("--pair", action="append", nargs=2, default=[], metavar=("잠금", "앱"),
                   help="이름이 다른 추가 앱과 잠금의 짝. 작업 폴더 기준 상대 경로")
    p.add_argument("--app-sources", action="append", nargs="+", default=[], metavar="잠금과원문",
                   help="추가 앱의 잠금과 원문을 제작 순서대로 지정. --workspace 기준 상대 경로. 앱 예시와 --keep-app에는 잠금 경로 사용")
    p.add_argument("--list-apps", action="store_true", help="실행 전에 작업 폴더에서 조사한 앱과 잠금만 표시")
    p.add_argument("--keep-app", action="append", default=[], metavar="앱",
                   help="원래 판본으로 함께 검사할 추가 앱의 작업 폴더 기준 상대 경로. 앱마다 반복")
    p.add_argument("--app-case", action="append", nargs="+", default=[], metavar="앱과실행예시",
                   help="추가 앱의 상대 경로, 함수 이름과 인자. 앱마다 반복")
    p.add_argument("--fields", nargs="+", metavar="입력", help="bundle에서 함께 묶을 입력 이름 두 개 이상")
    p.add_argument("--order", action="extend", nargs="+", metavar="입력", help="signature에서 남길 입력 또는 reorder로 직접 재배치할 내부 입력 전체")
    p.add_argument("--drop", action="extend", nargs="+", metavar="입력", help="signature에서 쓰지 않는 입력을 지정해 제외")
    p.add_argument("--remove-helper", action="store_true", help="inline 후 패키지 안에 호출이 남지 않은 보조 함수 제거. 단독 실행 입구가 사라질 수 있음")
    p.add_argument("--library", type=Path, action="append", default=[], help="연결 패키지마다 반복")
    p.add_argument("--case", dest="cases", action="append", nargs="+", metavar="함수와인자",
                   help="유지할 실행 예시마다 반복. 기본은 주함수")
    fold = ("시작", "누적", "완료", "입력파일")
    p.add_argument("--fold-case", action="append", nargs=4, default=[], metavar=fold,
                   help="읽기 전용 파일로 누적 실행을 비교합니다. 파일마다 반복")
    p.add_argument("--app-fold-case", action="append", nargs=5, default=[], metavar=("앱", *fold),
                   help="추가 앱의 상대 경로와 누적 실행 예시. 입력 파일은 명령 실행 폴더 기준")
    p.add_argument("--rows-case", action="append", nargs="+", default=[], metavar="표예시",
                   help="시작 누적 완료 csv|tsv 입력파일 [시작인자 ...]. 표마다 반복")
    p.add_argument("--app-rows-case", action="append", nargs="+", default=[], metavar="앱과표예시",
                   help="추가 앱의 상대 경로와 표 예시. 파일은 명령 실행 폴더 기준")
    p.add_argument("--row-bytes", type=int, help="--rows-case와 --app-rows-case에 적용할 한 행의 바이트 한도 (1~1048576)")
    p.add_argument("--stream-case", action="append", nargs="+", default=[], metavar="변환예시",
                   help="시작 변환 완료 입력파일 [시작인자 ...]. 사본 없이 출력과 실패를 비교합니다.")
    p.add_argument("--app-stream-case", action="append", nargs="+", default=[], metavar="앱과변환예시",
                   help="추가 앱의 상대 경로와 변환 예시. 파일은 명령 실행 폴더 기준")
    p.add_argument("--table-stream-case", action="append", nargs="+", default=[], metavar="표변환예시",
                   help="시작 변환 완료 csv|tsv 입력파일 [시작인자 ...]. 결과 파일을 쓰지 않고 출력과 실패 위치를 비교합니다.")
    p.add_argument("--app-table-stream-case", action="append", nargs="+", default=[], metavar="앱과표변환예시",
                   help="추가 앱의 상대 경로와 표 변환 예시. 입력 파일은 명령 실행 폴더 기준")
    p.add_argument("--multi-stream-case", action="append", nargs="+", default=[], metavar="다중변환예시",
                   help="시작 변환 완료 원본수 파일1 파일2 ... [시작인자 ...]. 원본 길이는 같아야 합니다.")
    p.add_argument("--app-multi-stream-case", action="append", nargs="+", default=[], metavar="앱과다중변환예시",
                   help="추가 앱의 상대 경로와 다중 변환 예시")
    p.add_argument("--task-case", action="append", nargs="+", default=[], metavar="함수와인자",
                   help="개별 호출의 결과와 작업 이력을 대조할 함수와 인자. 파일 예시와 함께 지정할 수 있습니다.")
    p.add_argument("--app-task-case", action="append", nargs="+", default=[], metavar="앱과작업예시",
                   help="연결 앱 경로, 작업을 실행할 함수 이름과 인자")
    p.add_argument("--task-file", action="append", nargs=2, default=[], metavar=("이름", "파일"),
                   help="작업 예시의 file:이름 인자에 읽기 전용 파일을 연결합니다. 이름별로 반복")
    p.add_argument("--require-virt", action="store_true",
                   help="작업 예시와 입력 변경 대상의 직렬 채널·파일 입구를 편집 전후 가상 기기용으로 빌드합니다. 기기 실행은 별도입니다.")
    p.add_argument("--task-quantum", type=int, action="append", help="기본 32 외에 비교할 차례당 명령 수. 생략 시 1도 검사")
    p.add_argument("--channel-bytes", type=int, help="작업 예시에서 연결의 보관 공간에 쓸 바이트 한도")
    p.add_argument("--chunk-bytes", type=int, action="append",
                   help="파일 작업 예시에서 조각을 보관할 바이트 한도 (0~134217728). 예산마다 반복")
    p.add_argument("--usage", action="store_true", help="예시별 실행 명령 수, 관리 메모리, 회수 횟수와 실행 시간 비교")
    p.add_argument("--run-memory", action="append", metavar="크기",
                   help="일반·파일 누적·표·변환·작업 예시를 모든 단계에서 같은 실행 한도로 검사. 표·변환·작업은 기본 조건도 대조 (예: 16KiB)")
    p.add_argument("--unbox-inputs", action="store_true", help="정수·판정·논리 입력 묶음의 별도 할당을 생략하는 실험을 기본 실행과 대조")
    p.add_argument("--no-growth", action="store_true", help="최종본에서 명령 수, 관리 메모리·조각 보관 최고치 또는 회수 횟수가 늘어난 예시가 있으면 저장 중단")
    p.add_argument("--then", action="append", nargs="+", default=[], metavar="추가변경",
                   help="같은 검사를 거쳐 다음 변경까지 한 사본으로 묶습니다.")
    p.add_argument("--seen", help="explore로 살펴본 원문과 직접 연결 패키지의 조회 지문")
    p.add_argument("--member", help="explore에서 칸 또는 입력 이름으로 자료형 변경 범위 확인")
    p.add_argument("--callers", action="store_true", help="explore 함수에서 이 함수를 부르는 같은 패키지의 문장 찾기")
    p.add_argument("--choices", action="store_true", help="explore 함수에서 입출력과 문장 분리 후보도 보기")
    p.add_argument("--expect", help="앞서 확인한 원본·요청 지문")
    p.add_argument("--out", type=Path, help="검사 후 만들 새 폴더. 생략하면 미리보기")
    p.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    p.add_argument("--show", action="store_true", help="바뀐 선언을 한글 간결형으로 보기")
    p.add_argument("--json", action="store_true")
    access = p.add_mutually_exclusive_group()
    access.add_argument("--local-model", choices=["qwen2.5-coder:7b", "llama3.1:8b"],
                        help="assist에서 요청과 조회 결과를 로컬 모델에 전달")
    access.add_argument("--stdio", action="store_true", help="assist에서 표준 입출력으로 명령을 한 줄씩 연결")
    access.add_argument("--direct", action="store_true", help="assist에서 모델 없이 요청과 일치하는 구간 검사")
    p.add_argument("--new-name", help="assist 또는 guide에서 분리할 새 함수 이름을 직접 지정")
    p.add_argument("--guard", action="store_true", help="assist에서 옮길 계산과 남길 계산을 대조")
    p.add_argument("--request", help="explore와 block에서 대조할 함수 분리 요청")
    p.add_argument("--pick", help="guide --json이 돌려준 선택 지문")
    p.add_argument("--page", type=int, help="guide 또는 앱 원문의 explore 목록 쪽 번호. 1부터 시작합니다.")
    p.add_argument("--bundle-as", help="guide에서 선택한 원래 함수의 입력을 묶을 새 이름")
    p.add_argument("--move-to", help="guide에서 선택한 함수가 속한 모듈의 이동 목적지 별명")
    a = p.parse_args()
    if a.action == "anchor":
        refactor_anchor.options(p, a)
    if a.app_sources and not a.workspace:
        p.error("--app-sources에는 --workspace가 필요합니다.")
    if a.app_sources or (a.workspace and a.extra_sources and a.action != "explore"):
        if (a.action != "extract" or any(step[0] != "extract" for step in a.then)
                or a.app_file or a.require_virt):
            p.error("E_SCOPE 여러 원문의 --workspace 편집은 패키지의 extract 별명::함수와 Windows 예시에 사용합니다.")
    listed = is_input_list(a.source)
    if a.edit_library:
        if not listed or a.app_file is not None or a.action == "explore":
            p.error("E_SCOPE --edit-library는 .omapp의 패키지 분리에만 사용합니다. --app-file과 함께 쓸 수 없습니다.")
        a.edit_library = sorted({normalize("NFC", alias) for alias in a.edit_library})
    if listed:
        if a.extra_sources or a.lock or a.library or a.workspace:
            p.error("E_SCOPE 입력 목록에 --source, --lock, --library, --workspace를 함께 쓸 수 없습니다.")
    if a.app_file is not None and not listed:
        if not a.extra_sources and a.workspace:
            p.error("E_SCOPE 단일 원문의 --app-file은 작업 폴더 전체와 함께 사용할 수 없습니다.")
        if a.app_file not in [f.name for f in [a.source, *a.extra_sources]]:
            p.error("E_SCOPE --app-file은 지정한 원문 중 한 파일 이름이어야 합니다.")
    if listed or a.extra_sources or a.app_file:
        if not listed and any(f.suffix != ".omni" for f in [a.source, *a.extra_sources]):
            p.error("--source와 --app-file은 앱 원문(.omni)에 사용합니다.")
        problem = None if a.action == "anchor" else refactor_app.view_option_error(a)
        if problem:
            p.error(f"E_SCOPE {problem}")
    if a.run_memory is not None:
        if len(a.run_memory) != 1 or not a.run_memory[0]:
            p.error("E_CASE --run-memory는 한 번만 지정하세요.")
        if a.action in ("explore", "assist") or a.list_apps:
            p.error("E_CASE --run-memory는 일반·파일 누적·표·변환·작업 예시의 구조 변경 검사에서만 지원합니다.")
        a.run_memory = a.run_memory[0]
    a.usage = a.usage or a.no_growth or a.unbox_inputs
    if a.usage and a.action in ("explore", "assist"):
        p.error("--usage, --unbox-inputs와 --no-growth는 변경 전후에 실행 예시를 검사할 때만 사용합니다.")
    if a.more and a.action != "value":
        p.error("이 작업에는 추가 항목을 지정할 수 없습니다.")
    a.more = [normalize("NFC", item) for item in a.more]
    if a.bundle_as is not None or a.move_to is not None:
        if a.action != "guide" or any(v is not None and not v.strip() for v in (a.bundle_as, a.move_to)):
            p.error("--bundle-as와 --move-to는 guide 전용이며 이름을 지정해야 합니다.")
        if a.bundle_as:
            a.bundle_as = normalize("NFC", a.bundle_as)
        if a.move_to:
            a.move_to = normalize("NFC", a.move_to)
    listing = (listed or a.extra_sources or a.app_file) and a.action == "explore" and not a.target
    if a.page is not None and (not (a.action == "guide" or listing) or a.page < 1):
        p.error("--page는 guide 또는 앱 원문의 explore 목록에서 1 이상의 정수로 지정하세요.")
    if a.pick is not None and a.action != "guide":
        p.error("--pick은 guide 전용입니다.")
    if a.member is not None:
        if a.action != "explore" or not a.target or not a.member.strip() or a.callers or a.choices:
            p.error("explore 함수또는묶음 --member 입력또는칸 형식으로 지정하세요.")
        a.member = normalize("NFC", a.member)
    if a.callers and (a.action != "explore" or not a.target):
        p.error("--callers는 explore 다음에 함수 이름을 지정하세요.")
    if a.guard and a.action != "assist":
        p.error("--guard는 assist 전용입니다.")
    if a.request is not None:
        if (not a.request.strip() or a.action not in ("explore", "block") or
                (a.action == "explore" and a.target) or a.then):
            p.error("--request는 함수 목록 조회 또는 단독 block에 분리 요청을 지정합니다.")
        a.request = normalize("NFC", a.request)
    if a.action == "guide":
        if (not a.target.strip() or a.item or a.name or a.then or a.seen or a.choices or
                a.local_model or a.stdio or a.direct or a.guard or a.show):
            p.error("guide '함수 분리 요청' [--new-name 이름] [--out 새폴더] 형식입니다.")
        if not a.json and (a.pick is not None or a.expect is not None):
            p.error("번호를 직접 고르거나 --json으로 선택 지문을 사용하세요.")
        if a.json and ((a.out and not (a.pick and a.expect)) or (a.expect is not None and not a.pick)):
            p.error("guide --json 저장에는 --pick과 미리보기의 --expect가 필요합니다.")
    elif a.action == "assist":
        if (not a.target or a.item or a.name or a.out or a.then or a.fields or a.expect or a.choices or a.seen
                or not (a.local_model or a.stdio or a.direct)):
            p.error("assist '요청' (--direct 또는 --local-model 모델 또는 --stdio) [--new-name 이름]은 미리보기 전용입니다.")
        a.guard = a.guard or a.direct
    elif a.local_model or a.stdio or a.direct or (a.new_name is not None and not (a.action == "explore" and a.request)):
        p.error("--local-model, --stdio, --direct는 assist 전용이고 --new-name은 assist 또는 explore --request에 사용합니다.")
    elif a.action == "explore":
        if a.item or a.name or a.out or a.then or a.app_case or a.pair or a.cases or a.fields or a.expect or a.show:
            p.error("explore [함수] [--choices]는 저장하거나 실행 예시를 평가하지 않는 조회 명령입니다.")
        if a.choices and not a.target:
            p.error("--choices 앞에 살펴볼 함수 이름을 지정하세요.")
    elif a.choices or not a.target or (not a.item and a.action not in ("reorder", "anchor")):
        p.error("편집 대상과 항목이 필요합니다. --choices는 explore에서만 사용합니다.")
    if a.pair and not a.workspace:
        p.error("--pair에는 --workspace가 필요합니다.")
    if (a.keep_app or a.list_apps) and (not a.workspace or a.action in ("guide", "assist", "explore")):
        p.error("E_KEEP --keep-app과 --list-apps는 --workspace로 구조 변경을 지정할 때 사용합니다.")
    streams = a.stream_case or a.multi_stream_case or a.table_stream_case
    app_streams = a.app_stream_case or a.app_multi_stream_case or a.app_table_stream_case
    files = a.fold_case or a.rows_case or streams
    app_files = a.app_fold_case or a.app_rows_case or app_streams
    if a.list_apps and (a.out or a.expect or a.show or a.usage or a.cases or a.app_case or files or app_files
                        or a.task_case or a.app_task_case or a.require_virt):
        p.error("E_SCOPE --list-apps는 연결 조회 전용입니다. 실행 예시나 저장 옵션은 빼세요.")
    if a.chunk_bytes:
        if not a.task_file or not all(0 <= n <= 134217728 for n in a.chunk_bytes):
            p.error("E_CASE --chunk-bytes는 --task-file과 함께 0~134217728바이트로 지정하세요.")
        a.chunk_bytes = list(dict.fromkeys(a.chunk_bytes))
    if a.task_case or a.app_task_case:
        if a.action in ("explore", "assist") or a.unbox_inputs:
            p.error("E_CASE 작업 예시는 구조 편집과 guide에서 사용하며 --unbox-inputs를 받지 않습니다.")
        if a.task_case and a.cases:
            p.error("E_CASE 같은 앱의 개별 실행에는 --case 대신 --task-case로 예시를 지정하세요.")
        if a.app_task_case and not (a.workspace or a.siblings):
            p.error("--app-task-case에는 --workspace 또는 --siblings가 필요합니다.")
        a.task_quantum = list(dict.fromkeys([32, *(a.task_quantum or [1])]))
        if a.channel_bytes is None:
            a.channel_bytes = 134217728
        if not all(1 <= n <= 16000000 for n in a.task_quantum) or not 0 <= a.channel_bytes <= 134217728:
            p.error("E_CASE 한 차례의 명령 수는 1~16000000, 연결 예산은 0~134217728바이트입니다.")
    elif a.task_file:
        p.error("E_CASE --task-file에는 --task-case 또는 --app-task-case가 필요합니다.")
    elif a.task_quantum or a.channel_bytes is not None:
        p.error("E_CASE 차례 간격과 연결 예산에는 작업 예시가 필요합니다.")
    if a.require_virt and not a.task_case:
        p.error("E_CASE --require-virt에는 --task-case로 시작 함수를 지정하세요.")
    a.task_key = refactor_tasks.key(a)
    if a.row_bytes is not None and (not (a.rows_case or a.app_rows_case) or not 1 <= a.row_bytes <= 1048576):
        p.error("E_CASE --row-bytes는 표 예시와 함께 1~1048576바이트로 지정하세요.")
    if files or app_files:
        if a.action in ("explore", "assist"):
            p.error("파일 예시는 구조 편집과 guide에서 사용합니다.")
        if a.unbox_inputs and (a.rows_case or a.app_rows_case or streams or app_streams):
            p.error("E_CASE 표·변환 예시에는 --unbox-inputs를 사용할 수 없습니다.")
        if files and a.cases:
            p.error("E_CASE 같은 앱에는 --case와 파일 예시를 함께 지정할 수 없습니다.")
        if app_files and not (a.workspace or a.siblings):
            p.error("--app-fold-case, --app-rows-case, --app-stream-case, --app-multi-stream-case, --app-table-stream-case에는 --workspace 또는 --siblings가 필요합니다.")
    if a.app_case and not (a.workspace or a.siblings):
        p.error("--app-case에는 --workspace 또는 --siblings가 필요합니다.")
    if (a.siblings or a.workspace) and not a.lock:
        a.lock = a.source.with_suffix(".lock")
        if not a.lock.is_file() or a.lock.is_symlink():
            p.error("같은 이름의 잠금 파일이 없습니다. --lock으로 지정하세요.")
    if a.action == "share":
        if not a.lock or not a.name or not a.name.strip() or "::" not in a.target:
            p.error("share 별명::새함수 앱함수 값이름 또는 반환.칸 --lock 잠금 형식입니다.")
        a.also = [[path, normalize("NFC", owner), normalize("NFC", selector)]
                  for path, owner, selector in a.also]
    elif a.also:
        p.error("--also는 share 전용입니다.")
    if a.move_to and not a.lock:
        p.error("--move-to는 연결된 앱에서만 사용할 수 있습니다.")
    steps = [] if a.action in ("assist", "guide") else [[a.action, a.target, a.item] + ([a.name] if a.name else []), *a.then]
    if a.action == "anchor":
        steps = a.then
    if a.action == "reorder":
        if a.item or a.name:
            p.error("reorder 함수 --order 입력 ... 형식입니다. 새 함수는 만들지 않습니다.")
        steps[0] = ["reorder", a.target]
    sizes = {"reorder": (2,), "explore": (3,) if a.action == "explore" else (), "extract": (4,), "block": (4,),
             "bundle": (3, 4), "signature": (3,), "inline": (3, 4), "move": (3,) if a.lock else ()}
    for step in steps:
        if step[0] == "share" and step is steps[0]:
            continue
        if step[0] == "value" and len(step) >= 3:
            continue
        if len(step) not in sizes.get(step[0], ()):
            p.error("extract 함수 값 새함수 | block 함수 시작..끝 새함수 | bundle 함수 묶음 [내부함수] | "
                    "reorder 함수 --order 입력 ... | signature 함수 새내부함수 [--order 입력 ...] [--drop 입력 ...] | "
                    "inline 합칠함수 호출함수 [문장] | value 함수또는묶음 항목=자료형 ... | "
                    "move 출발별명 도착별명 --lock 잠금")
    if a.remove_helper and sum(step[0] == "inline" for step in steps) != 1:
        p.error("--remove-helper에는 inline 단계 하나가 필요합니다.")
    signatures = sum(step[0] == "signature" for step in steps)
    orders = sum(step[0] == "reorder" for step in steps)
    if orders:
        if orders != 1 or signatures or not a.order or a.drop:
            p.error("reorder 한 단계에만 --order로 기존 입력 전체를 지정하세요. --drop은 signature에서 사용하세요.")
        a.order = [normalize("NFC", arg) for arg in a.order]
    elif signatures or a.order or a.drop:
        if signatures != 1 or not (a.order or a.drop):
            p.error("signature 단계 하나에 --order 또는 --drop을 지정하세요.")
        if a.order:
            a.order = [normalize("NFC", arg) for arg in a.order]
        if a.drop:
            a.drop = [normalize("NFC", arg) for arg in a.drop]
    if a.fields:
        if not a.bundle_as and [a.action, *(step[0] for step in a.then)].count("bundle") != 1:
            p.error("--fields에는 bundle 단계가 정확히 하나 필요합니다.")
        a.fields = [normalize("NFC", arg) for arg in a.fields]
    if a.library and not a.lock:
        p.error("--library에는 --lock이 필요합니다.")
    a.cases = [] if files or a.task_case or (a.action == "anchor" and not a.then) else a.cases or [["주함수"]]
    a.target, a.item = normalize("NFC", a.target), normalize("NFC", a.item)
    if a.name:
        a.name = normalize("NFC", a.name)
    a.then = [[normalize("NFC", arg) for arg in step] for step in a.then]
    return a


class Project:
    def __init__(self, a, work, prior=None, *, handles=None):
        self.a = a
        self.initial_step = prior is None
        self.exe = a.exe.absolute()
        self.work = work
        self.base = work/"before"
        self.after = work/"candidate"
        self.base.mkdir()
        self.after.mkdir()
        self.scope = Workspace(a.workspace, work) if getattr(a, "workspace", None) else None
        self.snapshots = {}
        self.keys = {}
        self.libs = {}
        self.copies = {}
        self.locks = {}
        self.imports = {}
        self.lock = None
        self.consumers = {}
        self.inventory_bytes = None
        self.skipped = {}
        self.pinned = {}
        self.kept = kept_apps(a, self.scope)
        self.kept_locks = set()
        self.kept_images = {self.base: prior.kept_images[prior.after] if prior else {}, self.after: {}}
        self.saved = set()
        self.generated = {}
        self.verified_app_edits = {}
        self.views = {}
        self.usage = {self.base: {}, self.after: {}}
        self.reader_reports = prior.reader_reports.copy() if prior else {}
        # Later steps use the preceding candidate's checked diagnostics and
        # image locations. Only a failed comparison needs trace replay.
        self.task_images = {self.base: prior.task_images[prior.after] if prior else {}, self.after: {}}
        self.adapted = set(prior.adapted) if prior else set()
        self.commands = 0
        self.input_list = self.input_root = None
        self.input_handles = handles
        self.members = None
        self.input_identities = set()
        if is_input_list(a.source):
            self.a = a = self.listed_inputs(a, handles)
        self.declarations = {}  # original source rows, scoped to this immutable input snapshot
        suffix = a.source.suffix.lower() if self.input_list else a.source.suffix
        require(suffix in (".omni", ".ons"), "E_INPUT 원문 또는 패키지를 지정하세요.")
        self.app = self.snapshot(a.source)
        if a.action == "anchor":
            self.anchor = self.snapshot(a.anchor)
        self.sources = [self.app]
        for i, path in enumerate(getattr(a, "extra_sources", []), 1):
            # The compiler assigns a document number per occurrence. Only
            # exact repetitions of one instance source share a locked copy.
            if self.members and absolute(path) in self.keys:
                key = self.input_root.key(path)
                require(self.keys[absolute(path)] == key and key in self.sources and
                        self.members[self.sources.index(key)][2] and self.members[i][2],
                        f"E_PATH 구체화할 원문 경로가 중복되거나 표기가 다릅니다. {key}")
            else:
                key = self.snapshot(path)
            self.sources.append(key)
        self.groups = self.scope.source_groups(getattr(a, "app_sources", [])) if self.scope else {}
        self.linked_apps = {}
        targets = ()
        if a.lock:
            require(suffix == ".omni", "E_APP 연결 앱은 원문이어야 합니다.")
            self.lock = self.snapshot(a.lock)
            self.imports = self.locks[self.lock] = parse_links(self.lock, (self.base/self.lock).read_bytes())
        if self.input_list and self.initial_step and a.action != "explore":
            # Resolve the whole request before running any example. An app
            # module with a qualified name is not a package permission.
            steps = [(a.action, a.target), *(step[:2] for step in a.then)]
            edits = {target.rpartition("::")[0] for op, target in steps if op == "extract"} & self.imports.keys()
            requested = set(a.edit_library)
            require(not requested - edits, "E_SCOPE 분리할 연결 패키지의 별명만 --edit-library에 지정하세요.")
            require(not edits - requested, "E_SCOPE 패키지 사본을 바꾸려면 다음 옵션을 지정하세요. " +
                    " ".join("--edit-library " + alias for alias in sorted(edits - requested)))
        # Every step must use the same checked view, even if a package
        # extraction comes before the first change in the application.
        use_view = bool(self.input_list) or len(self.sources) > 1 or a.action == "anchor"
        if prior:
            use_view = prior.linked_app is not None
        elif not use_view and suffix == ".omni":
            use_view = refactor_app.single_app_view(a, self.imports)
        if use_view:
            self.linked_apps[self.app] = refactor_app.Application(self.app, self.sources, prior, self.members)
        self.linked_app = self.linked_apps.get(self.app)
        if a.lock:
            if prior:
                for app, (name, _) in prior.consumers.items():
                    if name not in self.locks:
                        self.snapshot(prior.after/name)
                        self.locks[name] = parse_links(name, (self.base/name).read_bytes())
                    self.add_consumer(app, name, prior.after)
            elif a.action == "explore":
                if self.scope:
                    self.inventory_bytes = self.inventory()
            elif self.scope or getattr(a, "siblings", False):
                targets = self.find_consumers()
            self.kept_locks = kept_locks(self.kept, self.consumers, self.lock)
            if self.kept:
                for path, _, _ in getattr(a, "also", []):
                    if path != "@main":
                        require(self.scope.option(path, ".omni") not in self.kept,
                                f"E_KEEP 원문을 바꿀 앱을 유지할 수 없습니다. {path}")
            self.load_libraries(prior)
        for name, files in self.groups.items():
            invariant(name in self.consumers)
            self.linked_apps[name] = refactor_app.Application(name, files, prior)
        # Only explicitly requested library entry points run without a lock.
        # Keep their original paths through a sequence, including module moves.
        self.package_targets = prior.package_targets if prior else {self.libs[pair] for pair in targets}
        self.folds = {} if a.action == "explore" else refactor_fold.bind(a, self.app, self.case_target)
        # The outer anchor compares packed images. Its nested source edit
        # checks the same calls with the original file and line identities.
        main = self.anchor if a.action == "anchor" else self.app
        self.tasks = {} if a.action == "explore" else refactor_tasks.bind(a, main, self.case_target)
        self.task_checks = None
        self.probes = bind_cases(a, self.case_target, self.app, self.consumers, (*self.folds, *self.tasks))
        self.case_locks = {name: self.consumers[name][0] if name in self.consumers else None for name in self.probes}
        self.track_sites = (prior.track_sites if prior else bool(self.linked_apps) or bool(getattr(a, "task_files", None)) or
                            any(op in ("signature", "bundle", "reorder") for op in [a.action, *(s[0] for s in a.then)]))
        self.task_sites = {self.base: prior.task_sites[prior.after] if prior else {}, self.after: {}}
        self.packed_sources = {}
        self.share = None
        self.virt = {self.base: prior.virt[prior.after] if prior else {}, self.after: {}}
        if getattr(a, "require_virt", False):
            require(set(self.tasks) == {self.app, *self.case_locks},
                    "E_CASE --require-virt는 각 앱의 시작 함수를 --task-case, --app-task-case로 지정해야 합니다.")
        self.checked = {key: digest(b) for key, b in self.snapshots.items()}
        # A lookup can be followed by adding consumers of any source count.
        # Use the same tool set for both fingerprints, including app checks.
        tools = (self.exe, Path(__file__), Path(__file__).with_name("refactor_ops.py"),
                 Path(__file__).with_name("refactor_scope.py"), Path(__file__).with_name("refactor_block.py"),
                 Path(__file__).with_name("refactor_explore.py"), Path(__file__).with_name("refactor_intent.py"),
                 Path(__file__).with_name("refactor_assist.py"), Path(__file__).with_name("refactor_sources.py"),
                 Path(__file__).with_name("refactor_guide.py"), Path(__file__).with_name("refactor_inline.py"),
                 Path(__file__).with_name("refactor_value.py"), Path(__file__).with_name("refactor_fold.py"),
                 Path(__file__).with_name("refactor_tasks.py"), Path(__file__).with_name("refactor_task_files.py"),
                 Path(__file__).with_name("refactor_trace.py"), Path(__file__).with_name("refactor_inputs.py"),
                 Path(__file__).with_name("refactor_share.py"), Path(refactor_app.__file__),
                 Path(__file__).with_name("refactor_app_explore.py"), Path(__file__).with_name("refactor_app_inputs.py"),
                 Path(refactor_anchor.__file__))
        self.tools = {p: digest(p.read_bytes()) for p in tools}
        scan = None
        if self.inventory_bytes is not None:
            locks, packages = self.inventory_bytes
            scan = [{k: digest(v) for k, v in locks.items()}, packages]
        bindings = self.case_locks
        if self.groups:
            bindings = [bindings, self.groups]  # File digests alone do not encode per-app order.
        observed = {file: self.checked[file] for file in self.sources}
        if self.input_list:
            observed[self.input_list] = self.checked[self.input_list]
        if self.lock:
            observed[self.lock] = self.checked[self.lock]
            for link in self.imports.values():
                key = self.libs[identity(link)]
                observed[key] = self.checked[key]
        scope = [self.sources, a.app_file] if self.linked_app else self.app
        def fingerprint(selection):
            return digest(encode([selection, self.lock, observed, list(self.tools.values())]))
        # Both projections of a single file observe exactly the same input.
        # The approval below still binds the specific editing mode.
        single = len(self.sources) == 1 and not self.input_list and not self.lock
        self.seen = fingerprint(self.app if single else scope)
        seen = getattr(a, "seen", None)
        # An app-wide inquiry can be narrowed to one file. A file-only
        # inquiry cannot be widened or switched to a different file.
        require(seen in (None, self.seen) or
                (self.linked_app and a.app_file and seen == fingerprint([self.sources, None])),
                "E_STALE 조회한 프로그램이나 도구가 달라졌습니다. 다시 살펴보세요.")
        self.basis = digest(encode([scope, self.lock, self.checked, list(self.tools.values()), scan,
                                    a.action, a.target, a.item, a.name, a.then, a.cases, self.probes, bindings,
                                    getattr(a, "also", []), sorted(self.kept),
                                    getattr(a, "fields", None), getattr(a, "request", None), getattr(a, "pick", None),
                                    getattr(a, "order", None), getattr(a, "drop", None),
                                    getattr(a, "remove_helper", False), getattr(a, "more", []),
                                    getattr(a, "usage", False), getattr(a, "no_growth", False),
                                    getattr(a, "unbox_inputs", False), getattr(a, "fold_key", None),
                                    getattr(a, "task_key", None), getattr(a, "run_memory", None),
                                    getattr(a, "edit_library", [])]))
        require(a.expect is None or a.expect == self.basis, "E_STALE 원본·요청·도구가 달라졌습니다. 다시 검토하세요.")

    def listed_inputs(self, a, handles):
        """Resolve the original list once. Recheck a private copy through
        --inputs so the compiler owns paths, module scope and import order."""
        require(handles is not None and not refactor_app.view_option_error(a), "E_SCOPE 앱 입력 목록의 작업을 확인하세요.")
        self.input_root = Workspace(a.source.parent, self.work)
        self.input_list = self.snapshot(a.source)
        listing = json.loads(self.run("read-source", "--inputs", absolute(a.source), "--dependencies"))
        require(listing["format"] in ("omnis-source-paths/1", "omnis-source-paths/2") and listing["sources"],
                "E_SCOPE 입력 목록에서 원문을 확인할 수 없습니다.")
        if listing["format"] == "omnis-source-paths/2":
            self.members = [(r.get("file", Path(r["path"]).name), r.get("module"), r.get("bindings"))
                            for r in listing["sources"]]
            require(len({label for label, _, _ in self.members}) == len(self.members)
                    and any(args for _, _, args in self.members)
                    and all(not args or module for _, module, args in self.members),
                    "E_SCOPE 구체화한 원문의 소속과 이름을 구별할 수 없습니다.")
        args = copy(a)
        args.source, *args.extra_sources = [Path(item["path"]) for item in listing["sources"]]
        args.lock = Path(listing["lock"]["path"]) if listing["lock"] else None
        args.library = [Path(item["path"]) for item in listing["libraries"]]
        require(bool(args.lock) == bool(args.library), "E_SCOPE 잠금과 패키지 목록이 일치하지 않습니다.")
        if args.app_file is not None:
            labels = ([m[0] for m in self.members] if self.members else
                      [args.source.name, *(p.name for p in args.extra_sources)])
            require(args.app_file in labels,
                    "E_SCOPE 입력 목록에 있는 원문 파일 이름을 지정하세요.")
        return args

    def read_input(self, path):
        if not self.input_root and self.a.action != "anchor":
            return path.read_bytes()
        path = absolute(path)
        if self.input_root:
            self.input_root.key(path)
        stream = self.input_handles.enter_context(refactor_fold.read_only(path))
        if self.a.action == "anchor" or (self.members and path.suffix.lower() == ".omni"):
            stat = os.fstat(stream.fileno())
            identity = stat.st_dev, stat.st_ino
            require(stat.st_ino and identity not in self.input_identities,
                    "E_PATH 한 원문을 여러 경로로 열 수 없습니다. " + path.name)
            self.input_identities.add(identity)
        limit = (8 if path.suffix.lower() == ".ons" else 1) * 1024**2
        data = stream.read(limit+1)
        require(len(data) <= limit, f"E_RESOURCE 입력 파일이 너무 큽니다. {path.name}")
        return data

    def inventory(self):
        if self.scope:
            return self.scope.inventory()
        folder = self.a.lock.parent
        result = {}
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() != ".lock" or absolute(path) == absolute(self.a.lock):
                continue
            require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 1024**2,
                    f"E_SCAN {path.name} 잠금 파일을 확인할 수 없습니다.")
            result[path.name] = path.read_bytes()
        return result, {}

    def add_consumer(self, app, name, folder):
        require(app != self.app and app not in self.consumers, f"E_PATH 추가 앱이 중복됐습니다. {app}")
        for file in self.groups.get(app, [app]):
            path = absolute(folder/file)
            require(not path.is_symlink() and path.is_file(),
                    f"E_CONSUMER {name}에 대응하는 {file} 원문이 필요합니다." +
                    (" 이름이 다르면 --pair 또는 --app-sources로 지정하세요." if self.scope else ""))
            if self.groups and path in self.keys:
                # Shared inputs must not depend on which lock was visited first.
                require(self.keys[path] == self.scope.key(path), f"E_PATH 원문 경로 표기가 다릅니다. {file}")
            else:
                self.snapshot(path)
        self.consumers[app] = (name, self.locks[name])

    def find_consumers(self):
        self.inventory_bytes = self.inventory()
        locks, _ = self.inventory_bytes
        pairs = {name: [name] for name in self.groups}
        if self.scope:
            require(self.lock in locks and locks[self.lock] == (self.base/self.lock).read_bytes(),
                    "E_STALE 기준 잠금 파일의 이름과 내용을 확인하세요.")
            for lock, app in getattr(self.a, "pair", []):
                name = self.scope.option(lock, ".lock")
                pairs.setdefault(name, []).append(self.scope.option(app, ".omni"))
        target = affected(self.imports, self.a) if self.scope else {identity(r) for r in self.imports.values()}
        wanted = {identity(r) for r in self.imports.values()}
        ids = dict(target)
        folder = self.scope.root if self.scope else self.a.lock.parent
        for name, raw in locks.items():
            if name == self.lock and name not in pairs:
                continue
            links = self.imports if name == self.lock else parse_links(name, raw)
            required = {identity(r) for r in links.values()}
            shared = {k for k, _ in required if k in ids}
            apps = pairs.get(name, [Path(name).with_suffix(".omni").as_posix()])
            if name != self.lock and required.isdisjoint(target) and not (shared and self.kept.intersection(apps)):
                self.skipped[name] = "differentRevision" if shared else "unrelated"
                continue
            if not self.scope:
                combined = wanted | required
                require(len(dict(combined)) == len(combined),
                        f"E_MIXED {name} 파일이 같은 패키지의 다른 판본도 요구합니다.")
                wanted.update(required)
            older = sorted(k for k, v in required if k in ids and ids[k] != v)
            if older:
                self.pinned[name] = older
            if name != self.lock:
                self.snapshot(folder/name, raw)
                self.locks[name] = links
            pairs.pop(name, None)
            for app in apps:
                self.add_consumer(app, name, folder)
        require(not pairs, "E_PAIR 확인 대상에 없는 잠금 파일입니다. " + ", ".join(pairs))
        return target

    def load_libraries(self, prior):
        wanted = {identity(r) for links in self.locks.values() for r in links.values()}
        paths = self.a.library
        if not paths:
            if self.scope:
                paths = [self.scope.root/name for name in sorted(self.inventory_bytes[1])]
            else:
                paths = sorted(self.a.lock.parent.glob("*.ons"))
        for path in paths:
            if self.scope:
                self.scope.key(path)
            elif not self.a.library and (not path.is_file() or path.is_symlink() or path.stat().st_size > 8*1024**2):
                continue
            suffix = path.suffix.lower() if self.input_list else path.suffix
            require(suffix == ".ons", "E_LIBRARY 연결 패키지는 .ons 파일이어야 합니다.")
            raw = self.read_input(path)
            try:
                pair = identity(json.loads(raw))
                if not self.a.library and pair not in wanted:
                    continue
            except (ValueError, TypeError, KeyError, RecursionError):
                if not self.a.library:
                    continue
                raise Refusal("E_PACKAGE 패키지 내용을 확인하세요.") from None
            key = self.snapshot(path, raw)
            if pair in self.libs:
                main = self.libs[pair]
                require(self.scope and raw == (self.base/main).read_bytes(),
                        "E_LIBRARY 중복된 패키지입니다. --library로 구별하세요.")
                self.copies[key] = main
            else:
                self.libs[pair] = key
        # A move may have left an unused package in the preceding candidate.
        if prior:
            current = set(self.libs.values()) | self.copies.keys()
            invariant(current == (prior.versions.keys() | prior.copies.keys()))
        else:
            require(self.libs and {k for k, _ in wanted} == {k for k, _ in self.libs},
                    "E_LIBRARY 잠금과 일치하는 .ons 파일을 --library로 지정하세요.")
            require(self.libs.keys() == wanted, "E_REVISION 연결 패키지와 잠금 파일의 판본이 다릅니다.")
        require(wanted <= self.libs.keys(), "E_REVISION 필요한 판본이 누락됐습니다.")

    def case_target(self, text):
        if self.scope and Path(text).suffix == ".ons":
            name = self.scope.option(text, ".ons")
            # Resolve against the inspected, locked inputs. Never open a path
            # supplied by a case or pick another revision by package ID alone.
            require(self.copies.get(name, name) in self.package_targets,
                    f"E_CASE 변경 대상 판본의 패키지가 아닙니다. {name}")
            return name
        name = self.scope.app_key(text) if self.scope else text
        require(name in self.consumers, f"E_CASE 검사 대상에 없는 앱입니다. {name}")
        return name

    def dependents(self, file):
        for app, lock in self.case_locks.items():
            if lock is None:
                if self.copies.get(app, app) == file:
                    yield app, None
            elif app not in self.kept and any(self.libs[identity(link)] == file for link in self.locks[lock].values()):
                yield app, lock

    def check_consumers(self, directory, phase):
        results = {}
        for i, (app, lock) in enumerate(self.case_locks.items()):
            try:
                results[app] = self.run_cases(directory, self.work/f"{phase}-{i}.obc", app, lock, self.probes[app])
            except Refusal as exc:
                raise Refusal(f"E_CONSUMER {app} 검사 중단 · {exc}") from None
        return results

    def relock(self, name, links):
        args = []
        for alias, link in links.items():
            args.extend([self.after/self.libs[identity(link)], link["module"], alias])
        self.run("lock", self.after/name, *args)
        raw = (self.after/name).read_bytes()
        actual = parse_links(name, raw)
        invariant({a: (r["module"], identity(r)) for a, r in actual.items()} ==
                  {a: (r["module"], self.versions[self.libs[identity(r)]]) for a, r in links.items()})
        self.generated[name] = digest(raw)

    def snapshot(self, path, raw=None):
        path = absolute(path)
        root = self.scope or self.input_root
        key = root.key(path) if root else path.name
        file = self.base/key
        require(path not in self.keys and not file.exists(), f"E_PATH 같은 파일을 두 번 사용할 수 없습니다. {key}")
        file.parent.mkdir(parents=True, exist_ok=True)
        (self.after/key).parent.mkdir(parents=True, exist_ok=True)
        data = raw if raw is not None else self.read_input(path)
        self.snapshots[key] = data
        self.keys[path] = key
        file.write_bytes(data)
        return key

    def run(self, *args, review_limit=None):
        self.commands += 1
        cmd = [str(self.exe), *map(str, args)]
        # Let the runner parse and enforce its own size units and bounds.
        # Leave compiler, lock and inspection commands on their usual budgets.
        limit = getattr(self.a, "run_memory", None)
        streaming = args[0] == "audit-tasks" and len(args) >= 3 and args[2] in ("--review", "--review-files")
        if streaming:
            cmd.insert(4, "--stream")
        if review_limit is not None:
            invariant(review_limit == limit and args[0] in ("run", "audit-tasks", "fold-rows", "plan-stream"))
            cmd[1:1] = ["--run-memory", review_limit]
            if args[0] != "audit-tasks":
                cmd.insert(1, "--memory-stats")
        elif limit is not None and args[0] in ("run-many", "fold-file"):
            cmd[1:1] = ["--run-memory", limit]
        if streaming:
            return refactor_trace.capture(cmd)
        proc = subprocess.run(cmd, capture_output=True, timeout=90)
        if args[0] in ("review-readers", "review-readers-linked") and not proc.stderr and proc.returncode in (0, 1):
            # A confirmed expired reader is a diagnostic, not a command failure.
            data = json.loads(proc.stdout, object_pairs_hook=refactor_fold.visible_fields)
            require(isinstance(data["findings"], list) and proc.returncode == int(bool(data["findings"])),
                    "E_READER 읽기표 진단과 종료 상태가 다릅니다.")
            return data
        if review_limit is not None and args[0] != "audit-tasks" and not proc.returncode:
            validate = refactor_tasks.valid if args[0] == "run" else refactor_fold.valid_memory
            return proc.stdout, refactor_fold.memory_sample(proc.stderr, validate)
        if proc.returncode or proc.stderr:
            error = proc.stderr.decode("utf8", errors="replace").strip()
            if args[0] == "check-target" and not error and proc.stdout:
                issue = json.loads(proc.stdout).get("error", {})
                error = f'{issue.get("code", "")} {issue.get("message", "")}'
                if issue.get("file"):
                    file = issue["file"]
                    if self.input_list:
                        for folder in (self.base, self.after):
                            if Path(file).is_relative_to(folder):
                                file = Path(file).relative_to(folder).as_posix()
                                break
                    error += f' {file}:{issue.get("line", "")} [{issue.get("path", "")}]'
            if "E_BATCH_EFFECT" in error:
                raise Refusal("E_EFFECT 파일·동시 작업이 포함된 프로그램은 일괄 비교할 수 없습니다.")
            raise Refusal(f"E_CHECK {args[0]} 검사 중단\n{error}")
        return proc.stdout

    def execute(self, directory, image):
        return self.run_cases(directory, image, self.app, self.lock, self.a.cases)

    def libraries(self, directory, lock):
        links = json.loads((directory / lock).read_bytes())["imports"]
        catalog = self.libs if directory == self.base else self.updated
        return [directory / catalog[pair] for pair in dict.fromkeys(identity(r) for r in links)]

    def library_args(self, directory, lock):
        args = []
        # --inputs already contains the exact lock and package selection.
        if lock and not self.input_list:
            args += ["--lock", directory/lock]
            for package in self.libraries(directory, lock):
                args += ["--library", package]
        return args

    def build(self, directory, image, app, lock):
        args = self.library_args(directory, lock)
        if app in self.linked_apps:
            self.linked_apps[app].build(self, directory, image, args)
        elif self.share and app in self.share.requests:
            self.share.build(self, directory, image, app, lock, args)
        else:
            self.run("build", directory/app, image, *args)
        if app in self.kept:
            self.kept_images[directory][app] = digest(image.read_bytes())
        if getattr(self.a, "require_virt", False):
            phase = "변경 전" if directory == self.base else "변경 후"
            self.virt[directory][app] = refactor_tasks.virt_builds(
                self.run, directory/app, args, self.tasks[app], self.a, image, phase)

    def run_cases(self, directory, image, app, lock, cases):
        # Resolve every replacement before replaying any candidate. Only
        # these builds have already been made, once, inside this edit.
        queried = self.share and app in self.share.requests
        if not queried or directory == self.base:
            self.build(directory, image, app, lock)
        try:
            if not queried:
                return self.check_image(directory, image, app, lock, cases)
            image, expected = self.share.prepared.pop(app)
            with refactor_fold.read_only(absolute(image)) as stream:
                require(file_digest(stream, "sha256").hexdigest() == expected,
                        "E_STALE 계산 조회 이후 실행 파일이 달라졌습니다.")
                return self.check_image(directory, image, app, lock, cases)
        except Refusal as error:
            limit = getattr(self.a, "run_memory", None)
            if limit is None or "--run-memory" not in str(error):
                raise
            phase = "변경 전" if directory == self.base else "변경 후"
            raise Refusal(f"{app} · {phase} 실행 한도 {limit} · {error}") from None

    def check_drivers(self, directory, image, app, lock, measure):
        if app not in self.tasks:
            return self.checked_file_runs(image, app, measure)
        original = None
        origins = bool(lock)
        if app in self.linked_apps:
            # The checked view covers every file and preserves record
            # declarations, including those without a permanent ID.
            origins = self.linked_apps[app].origins
        elif lock:
            # Linked task identities can use statement paths. Only share
            # may replace an expression in-place without moving a site.
            expected = self.checked[app]
            if directory == self.after:
                expected = self.verified_app_edits.get(app, expected)
            require(digest((directory/app).read_bytes()) == expected,
                    "E_SCOPE 연결 앱의 원문이 달라졌습니다.")
        elif directory == self.base and app.endswith(".omni"):
            # Assign missing identities just once. The edit must start
            # from the very same package whose trace we compare.
            _, package = self.read(app)
            original, image = image, self.work/"anchored.obc"
            self.run("build", package, image)

        mixed = app in self.folds
        with ExitStack() as guard:
            # Each driver guards its own calls. Close the gap between them
            # as well, including the unpinned original when assigning IDs.
            if mixed:
                guard.enter_context(refactor_fold.read_only(absolute(image)))
                if original:
                    guard.enter_context(refactor_fold.read_only(absolute(original)))
            change = self.task_checks if directory == self.after else None
            results, usage = refactor_tasks.execute(
                self.run, image, self.tasks[app], self.a, origins, original,
                observed=self.task_sites[directory].setdefault(app, {}) if self.track_sites else None,
                alignment=change.comparison(app) if change else None)
            self.check_task_coverage(app, results)
            self.task_images[directory][app] = image, usage["imageSha256"], origins
            if measure:
                checked_usage({"usage": usage}, len(results))
            if not mixed:
                return results, usage
            files, stats = self.checked_file_runs(image, app, measure)
            if original:
                raw, _ = self.checked_file_runs(original, app, False)
                field = refactor_fold.difference(raw, files)
                require(not field, "E_FOLD_RESULT 고정 ID를 부여하기 전후의 파일 실행 결과가 다릅니다." +
                        (" 표 변환 실패 위치가 바뀌었습니다. 원문 분리에는 .omapp 목록을 사용하세요."
                         if field and ".plan.failure" in field else ""))

        require(usage["imageSha256"] == stats["imageSha256"] and usage["imageBytes"] == stats["imageBytes"],
                "E_STALE 작업과 파일 예시에서 검사한 실행 파일이 다릅니다.")
        if measure:
            require(usage["ticksPerSecond"] == stats["ticksPerSecond"],
                    "E_USAGE 작업과 파일 예시의 시간 단위가 다릅니다.")
            usage["samples"].extend(stats["samples"])
        return results + files, usage

    def task_runs(self, app, *, files_only=False):
        for name, args in self.tasks[app]:
            pins = refactor_task_files.inputs(self.a, args)
            if pins or not files_only:
                for chunk, quantum, limit in refactor_tasks.schedule(self.a, pins):
                    yield name, args, quantum, chunk, limit

    def check_task_coverage(self, app, tasks):
        # Comparing before with after alone misses the same omitted run on
        # both sides. Check each ordered group against the requested runs.
        message = "E_COVERAGE 요청한 작업 예시와 실행 기록이 다릅니다."
        expected = list(self.task_runs(app))
        require(len(tasks) == len(expected), message)
        for index, (row, (name, args, quantum, chunk, limit)) in enumerate(zip(tasks, expected)):
            pins = refactor_task_files.inputs(self.a, args)
            refactor_fold.check_run(row, index, pins.values(), limit, message)
            require(row.get("entry") == name and row.get("args") == args
                    and row.get("chunkBytes") == chunk and row.get("quantum") == quantum
                    and row.get("channelBytes") == self.a.channel_bytes, message)

    def checked_file_runs(self, image, app, measure):
        # Check the assembled records, including the pre-ID image, before
        # mixing drivers or comparing two potentially incomplete runs.
        files, stats = self.check_files(image, app, measure)
        refactor_fold.check_coverage(self.folds[app], files, getattr(self.a, "run_memory", None))
        return files, stats

    def check_files(self, image, app, measure):
        results, usage = refactor_fold.execute(self.run, image, self.folds[app], measure,
                                               run_limit=getattr(self.a, "run_memory", None))
        if measure:
            checked_usage({"usage": usage}, len(results))
            if getattr(self.a, "unbox_inputs", False):
                observed, trial = refactor_fold.execute(self.run, image, self.folds[app], True, unbox=True)
                require(usage["imageSha256"] == trial["imageSha256"] and
                        not refactor_fold.difference(results, observed),
                        "E_UNBOX 파일 누적 기본 실행과 포장 생략 실행의 파일이나 결과가 다릅니다.")
                usage = paired_usage(usage, {"usage": trial})
        return results, usage

    def check_image(self, directory, image, app, lock, cases):
        measure = getattr(self.a, "usage", False)
        if app in self.tasks or app in self.folds:
            invariant(not cases)
            results, usage = self.check_drivers(directory, image, app, lock, measure)
            if measure:
                self.usage[directory][app] = usage
            return results
        args = ["--usage"] if measure else []
        for name, *values in cases:
            args += ["--case", name]
            for val in values:
                args += ["--arg", val]
        image_hash = digest(image.read_bytes())
        data = json.loads(self.run("run-many", image, "--expect", image_hash, *args))
        invariant(data["imageSha256"] == image_hash)
        invariant([[r["entry"], *r["args"]] for r in data["results"]] == cases)
        if measure:
            usage = checked_usage(data, len(cases))
            if getattr(self.a, "unbox_inputs", False):
                trial = json.loads(self.run("run-many", image, "--expect", image_hash,
                                            "--usage", "--unbox-inputs", *args[1:]))
                require(trial["imageSha256"] == image_hash and data["results"] == trial["results"],
                        "E_UNBOX 같은 파일의 기본 실행과 포장 생략 실행이 다릅니다.")
                usage = paired_usage(usage, trial)
            self.usage[directory][app] = dict(usage, imageSha256=image_hash, imageBytes=image.stat().st_size)
        return data["results"]

    def alias(self, name):
        require(name in self.imports, f"E_ALIAS 잠금에 {name} 별명이 없습니다.")
        return self.imports[name]

    def read(self, file):
        path = self.base/file
        if path.suffix == ".omni":
            if self.base in self.packed_sources:
                path, expected = self.packed_sources[self.base]
                require(expected == digest(path.read_bytes()), "E_STALE 원본의 고정 ID가 달라졌습니다.")
            else:
                path = self.work/"base.ons"
                self.run("pack", path, self.base/file)
                self.packed_sources[self.base] = path, digest(path.read_bytes())
        raw = path.read_bytes()
        doc = json.loads(raw)
        # Confirm byte-for-byte compatibility with this compiler's canonical serializer.
        require(serialize(doc) == raw, "E_FORMAT 이 도구가 손실 없이 보존할 수 없는 형식입니다.")
        return doc, path

    def write(self, file, doc):
        path = self.after/file
        raw = serialize(doc)
        package = self.work/"new.ons" if path.suffix == ".omni" else path
        package.write_bytes(raw)
        if package != path:
            self.packed_sources[self.after] = package, digest(raw)
        # The native reader must accept and reproduce the complete new tree, including IDs.
        source = path if package != path else self.work/f"check-{len(self.saved)}.omni"
        self.run("unpack", package, source, "--lang", "ko", "--compact")
        again = self.work/f"round-{len(self.saved)}.ons"
        self.run("pack", again, source)
        require(again.read_bytes() == raw, "E_ROUNDTRIP 새 패키지가 다시 저장할 때 달라집니다.")
        if self.a.show:
            old_path = self.base/file if package == path else self.packed_sources[self.base][0]
            old = json.loads(old_path.read_bytes())
            self.views[file] = self.changed_view(old, doc, package)
        self.generated[file] = digest(path.read_bytes())
        self.saved.add(file)
        return package

    def changed_view(self, old, doc, package):
        # Root positions are only for rendering. Compare declarations by persistent ID.
        prior, nodes = index(old), index(doc)
        removed = [prior[k]["attributes"]["name"] for k in old["roots"] if k not in nodes]
        positions = {str(i) for i, k in enumerate(doc["roots"], 1)
                     if any(prior.get(n["id"]) != n for n in descend(nodes, nodes[k]))}
        output = self.run("show", package, "--lang", "ko", "--compact").decode("utf8")
        lines = [line for line in output.splitlines()
                 if line.partition(" ")[0].partition("-")[0] in positions]
        return dict(removed=removed, source="\n".join(lines))

    def effects(self, path, uid):
        result = json.loads(self.run("effects", path, uid, "--summary"))
        require(result["selected"]["id"] == uid, "E_EFFECT 검사 대상 함수가 달라졌습니다.")
        return result["effects"]

    def pure(self, path, uid):
        require(self.effects(path, uid) == [],
                "E_EFFECT 파일·동시 작업의 실행 순서가 관련된 함수는 처리하지 않습니다.")

    def subject(self, value=False):
        a = self.a
        module, _, name = a.target.rpartition("::")
        file = self.app
        if self.lock:
            link = self.alias(module)
            file, module = self.libs[identity(link)], link["module"]
        doc, path = self.read(file)
        select = refactor_value.declaration if value else function
        fn = select(doc, name, module or None)
        return file, doc, path, fn

    def edit_function(self, previous=None):
        a = self.a
        file, doc, path, fn = self.subject()
        # Only pure calculations can leave a task body. Never move
        # a wait, send, spawn, cancellation or indirectly effectful call.
        guarded = a.action in ("extract", "block") and self.app in self.tasks
        if guarded:
            effects = self.effects(path, fn["id"])
            if effects:
                checks = TaskChecks(self, fn["id"])
                if self.lock:
                    checks.package(self, file, identity(doc))
                checks.observe_effects(self, fn["id"], index(doc), effects)
                if checks.needs_files:
                    self.task_checks = checks
        elif self.input_change:
            self.input_change.observe(self, path, fn["id"], index(doc))
        else:
            self.pure(path, fn["id"])
        edit = Edit(doc, fn)
        if a.action == "inline":
            root = None
            if a.name and NUMBER.fullmatch(a.name):
                require(self.initial_step and a.item != "@all",
                        "E_RANGE 문장 번호는 첫 단계에서 호출하는 함수 하나에만 사용할 수 있습니다.")
                owner = resolve_caller(doc, fn, a.item)
                rows = json.loads(self.run("locate", path, "--type"))["statements"]
                root = function_root(self, file, owner, rows)
                require(root, "E_RANGE 문장 번호를 구별할 수 없습니다. 고정 ID나 이름을 사용하세요.")
            tail_origin = None
            if previous and previous["operation"] == "block" and previous["change"]["mode"] == "tail":
                tail_origin = previous["change"]["helperId"]
            info = Inline(edit).apply(a.item, a.name, root, a.remove_helper, tail_origin)
            if a.remove_helper:
                original = index(edit.original)[fn["id"]]
                info["entryContract"] = entry_policy(self, path, edit.original, original)
            if has_effect_primitive(edit.original):
                for uid in info["callerIds"]:
                    self.pure(path, uid)
        elif a.action in ("extract", "block"):
            rows = json.loads(self.run("locate", path, "--type"))["statements"]
            facts = {r["id"]: r["type"] for r in rows}
            if a.action == "block":
                numeric = any(NUMBER.fullmatch(s) for s in a.item.split(".."))
                root = function_root(self, file, fn, rows) if self.initial_step else None
                require(root or not numeric, "E_RANGE 동명 함수는 문장 고정 ID나 이름을 사용하세요.")
                if getattr(a, "request", None):
                    from refactor_assist import requested_name
                    from refactor_explore import overview
                    from refactor_intent import check
                    helper = requested_name(a.request, a.name)
                    if getattr(a, "pick", None):
                        from refactor_guide import confirm
                        plan = confirm(self, (file, doc, path), helper)
                    else:
                        _, plan = overview(self, existing=(file, doc, path), helper=helper)
                selection = a.item
                feeding = a.item.startswith(("@direct:", "@chain:"))
                if feeding:
                    from refactor_sources import selector
                    ids, evidence = selector(self, path, doc, fn, a.item, root)
                    selection = ids[0] + ".." + ids[-1]
                block = Block(edit, selection, a.name, facts, root)
                if guarded and effects:
                    require(not block.propagates and all(block.old[k]["kind"] in ("const", "var")
                                                        for k in block.chosen),
                            "E_EFFECT 작업 함수에서는 실패를 전파하지 않는 연속된 계산 선언만 분리할 수 있습니다.")
                info = block.apply()
                if feeding:
                    invariant(info["selected"] == ids)
                    info["feeding"] = evidence
                if getattr(a, "request", None):
                    info["intent"] = check(plan, a.target, info["selected"])
            else:
                info = edit.extract(a.item, a.name, facts)
                if self.linked_app:
                    info["functionId"] = fn["id"]
        else:
            if a.action == "reorder":
                info = edit.reorder(a.order)
            elif a.action == "signature":
                info = edit.signature(a.item, order=a.order, drop=a.drop)
            else:
                info = edit.bundle(a.item, a.name or fn["attributes"]["name"] + "구현", getattr(a, "fields", None))
            # ONS packages are closed. In the absence of *any* effect primitive in
            # this package there is no need to launch effects once per caller.
            # When in doubt fall back to the compiler's transitive effect graph.
            self.input_change.check_shape(edit, info)
            if has_effect_primitive(edit.original):
                old = index(edit.original)
                for uid in dict.fromkeys(info["callerIds"] + info["launchCallerIds"]):
                    if uid != fn["id"]:
                        self.input_change.observe(self, path, uid, old)
        candidate = self.write(file, doc)
        if self.input_change:
            self.input_change.written(self, candidate)
        removed = info.get("removedIds", [])
        if guarded:
            if a.action == "block":
                helper_id = info["helperId"]
            else:
                call = edit.nodes[info["site"]]["attributes"]["value"]
                invariant(call[0] == "call")
                helper_id = call[1]
            invariant(helper_id in edit.new)
            self.pure(candidate, helper_id)
            require(self.effects(candidate, fn["id"]) == effects, "E_EFFECT 작업 함수의 효과가 달라졌습니다.")
        elif not self.input_change or fn["id"] not in self.input_change.effects:
            self.pure(candidate, info["callerIds"][0] if removed else fn["id"])
        info.update(addedIds=len(edit.new), preservedIds=len(edit.original["nodes"]) - len(removed))
        return info

    def move(self):
        src, dst = self.alias(self.a.target), self.alias(self.a.item)
        x, y = self.libs[identity(src)], self.libs[identity(dst)]
        require(x != y, "E_SAME 같은 패키지 안의 두 모듈입니다.")
        first, _ = self.read(x)
        second, _ = self.read(y)
        info = move_module(first, second, src["module"])
        self.write(x, first)
        self.write(y, second)
        origin, destination = identity(src), identity(dst)
        module = src["module"]
        for name, links in self.locks.items():
            if name in self.kept_locks:
                continue
            for link in links.values():
                if identity(link) != origin or link["module"] != module:
                    continue
                require(all(r["packageId"] != destination[0] or identity(r) == destination for r in links.values()),
                        f"E_MIXED {name}에서 이동 목적지의 다른 판본을 사용합니다.")
                link["packageId"], link["revision"] = destination
        return info

    def verify(self, previous=None):
        share = self.share = Share(self) if self.a.action == "share" else None
        if previous is None:
            before = self.before_results = self.execute(self.base, self.work/"before.obc")
            baseline = self.check_consumers(self.base, "before")
        else:
            invariant(previous["after"] == self.checked)
            before = previous["results"]
            baseline = previous["consumers"]
        inputs = self.a.action in ("signature", "bundle", "reorder")
        self.input_change = InputChange(self) if inputs and not self.linked_app else None
        self.task_checks = self.input_change
        if self.linked_app and inputs:
            from refactor_app_inputs import LinkedInputs
            self.linked_app.inputs = LinkedInputs(self)
            info = self.linked_app.inputs.apply(self)
        elif self.linked_app:
            info = self.linked_app.extract(self)
        elif share:
            info = share.apply(self)
        elif self.a.action == "move":
            info = self.move()
        elif self.a.action == "value":
            info = refactor_value.apply(self)
        else:
            info = self.edit_function(previous)
        if share:
            invariant(self.saved == {share.file, *share.sites})
        elif self.linked_app and inputs:
            invariant(self.saved == set(info["changedSources"]))
        else:
            invariant(len(self.saved) == (2 if self.a.action == "move" else 1))
        # Only changes to a locked package require a new lock. Source-only
        # edits of an app preserve the original lock bytes.
        refresh = self.lock and (not self.linked_app or not self.saved.isdisjoint(self.libs.values()))
        for key, data in self.snapshots.items():
            if key not in self.saved and (not refresh or key not in self.locks) and key not in self.copies:
                (self.after/key).write_bytes(data)
        for mirror, key in self.copies.items():
            (self.after/mirror).write_bytes((self.after/key).read_bytes())
            self.generated[mirror] = self.generated.get(key, self.checked[key])
        self.versions = {key: identity(json.loads((self.after/key).read_bytes())) for key in self.libs.values()}
        self.updated = {pair: key for key, pair in self.versions.items()}
        if refresh:
            preserve_versions(self)
            for name, links in self.locks.items():
                if name not in self.kept_locks:
                    self.relock(name, links)
        if share:
            # Resolve every replacement against the new lock and verify
            # the inverse before accepting a changed application for replay.
            share.verify(self)
            self.verified_app_edits = dict(share.edits)
        consumers = self.check_consumers(self.after, "after")
        invariant(baseline.keys() == consumers.keys())
        extra = {name: self.linked_apps[name].info for name in self.groups}
        for app, original in baseline.items():
            compare_cases(self, app, original, consumers[app])
            if app in self.tasks:
                checks = refactor_app.reader_checks(self, app, self.case_locks[app], consumers[app])
                if checks:
                    extra.setdefault(app, {})["readerChecks"] = checks
        after = self.execute(self.after, self.work/"after.obc")
        if share:
            invariant(not share.prepared and not share.answers)
        compare_cases(self, self.app, before, after)
        if self.task_checks:
            self.task_checks.verify(self, info)
        if self.app in self.tasks:
            checks = refactor_app.reader_checks(self, self.app, self.lock, after)
            if checks:
                info["readerChecks"] = checks
        if extra:
            info["consumerChecks"] = extra
        files = manifest(self.after)
        verify_kept(self, files)
        # Equal sample values alone cannot authorize extra edits to a consumer.
        require(files == (self.checked | self.generated), "E_SCOPE 검사한 변경 범위 밖에서 사본이 달라졌습니다.")
        report = dict(operation=self.a.action, basis=self.basis, change=info, consumers=consumers,
                      results=after, views=self.views, compilerCalls=self.commands, target=self.a.target,
                      item=self.a.item, before=self.checked, after=files,
                      changed=sorted(k for k in files if files[k] != self.checked.get(k)))
        if self.virt[self.base]:
            invariant(self.virt[self.base].keys() == self.virt[self.after].keys())
            report["virtBuilds"] = dict(before=self.virt[self.base], after=self.virt[self.after],
                                        guestExecuted=False)
        if getattr(self.a, "usage", False):
            initial = previous["usage"]["after"] if previous else self.usage[self.base]
            report["usage"] = dict(before=initial, after=self.usage[self.after])
        return report

    def freshness(self):
        if self.inventory_bytes is not None:
            require(self.inventory() == self.inventory_bytes, "E_STALE 조사한 잠금 파일 또는 패키지가 바뀌었습니다.")
        require(all(p.read_bytes() == self.snapshots[key] for p, key in self.keys.items()) and
                all(digest(p.read_bytes()) == h for p, h in self.tools.items()),
                "E_STALE 검사 도중 원본이나 도구가 달라졌습니다.")

    def publish(self, report):
        dest = self.a.out
        refactor_fold.check_inputs(self.folds)
        refactor_task_files.check_inputs(self.a)
        self.freshness()
        if dest:
            require(os.name == "nt", "E_PLATFORM 사본 폴더 확정은 Windows에서 지원합니다.")
            invariant(manifest(self.after) == report["after"])
            # Windows rename fails for an existing target, including an empty directory.
            self.after.rename(dest)


COUNTERS = {"instructions": "실행 명령 수", "gcPeakBytes": "관리 메모리 최고치(바이트)", "collections": "회수 횟수"}


def compare_cases(project, app, before, after):
    require(len(before) == len(after), f"E_BEHAVIOR {app}의 실행 예시 개수가 바뀌었습니다.")
    # Slot alignment belongs to task runs only, never to file callbacks.
    change = project.task_checks
    checks = change.checks.get(app) if change and change.direct and app in project.tasks else None
    if checks is not None:
        invariant(len(checks) == sum("tasks" in row for row in before))
    task_index = 0
    for i, (old, new) in enumerate(zip(before, after), 1):
        if "tasks" in old:
            compared = new
            if checks is not None:
                check = checks[task_index]
                require(check["rawSha256"] == new["tasks"]["historySha256"], "E_TASK_RESULT 작업 기록이 바뀌었습니다.")
                compared = dict(new, tasks=dict(new["tasks"], historySha256=check["alignedSha256"]))
            task_index += 1
            field = refactor_fold.difference(old, compared)
            if field:
                label = {"tasks.messagesSha256": "송신·수신 위치 또는 전달값",
                         "tasks.historySha256": "작업 선언·입력·연결 또는 완료 순서",
                         "value": "최종 반환값"}.get(field, "작업 결과")
                pair = [project.task_images[d][app] for d in (project.base, project.after)]
                if field.startswith("tasks.files"):
                    label = "파일 권한·읽기·인계·닫기"
                detail = refactor_tasks.explain(project.run, pair, old, new, project.a)
                limit = f', 조각 예산 {old["chunkBytes"]}바이트' if "chunkBytes" in old else ""
                if "runLimitBytes" in old:
                    limit += f', 실행 한도 {old["runLimitBytes"]}바이트'
                    a, b = (r["tasks"]["outcomes"]["resource"] for r in (old, new))
                    if a != b:
                        detail = f" 자원 중단 {a} → {b}건." + detail
                raise Refusal(f'E_TASK_CHANGE {app}의 {i}번째 실행(차례당 {old["quantum"]}명령{limit})에서 '
                              f'{label} 차이를 확인했습니다 ({field}).{detail}')
        elif "callbacks" in old:
            field = refactor_fold.difference(old, new)
            if field and field.startswith("result.plan.failure"):
                site = old["result"]["plan"]["failure"]
                moved = new["result"]["plan"]["failure"]
                hint = (" 원문 분리에는 .omapp 목록을 사용하세요."
                        if app.endswith(".omni") and app not in project.linked_apps else "")
                raise Refusal(f'E_BEHAVIOR {app}의 {i}번째 표 변환 실패 위치가 달라졌습니다 ({field}). '
                              f'{site["file"]}:{site["line"]} [{site["path"]}] → '
                              f'{moved["file"]}:{moved["line"]} [{moved["path"]}].{hint}')
            if field and field.startswith("result.review."):
                label = {"cellUses": "칸 사용 횟수", "cellUsesSha256": "칸 위치나 사용 방식·순서",
                         "statesSha256": "행마다 넘긴 상태나 처리 위치"}.get(field.split(".")[-1], "검사 조건")
                raise Refusal(f"E_ROW_TRACE {app}의 {i}번째 파일 예시에서 최종 결과는 같지만 "
                              f"{label} 기록이 다릅니다 ({field}). 의도한 변경인지 확인이 필요합니다.")
            require(not field, f"E_BEHAVIOR {app}의 {i}번째 파일 예시에서 {field} 항목이 달라졌습니다.")
        else:
            require(old == new, f"E_BEHAVIOR {app}의 {i}번째 실행 예시에서 결과나 상태가 바뀌었습니다.")


def checked_usage(data, count, unbox=False):
    usage = data.get("usage", {})
    frequency, samples = usage.get("ticksPerSecond"), usage.get("samples")
    keys = [*COUNTERS, "ticks"]
    if unbox:
        keys.append("unboxedInputs")
    require(type(frequency) is int and frequency > 0 and isinstance(samples, list)
            and len(samples) == count and all(
                isinstance(row, dict) and all(type(row.get(k)) is int and row[k] >= 0 for k in keys)
                for row in samples), "E_USAGE 실행 예시별 측정 기록이 불완전합니다.")
    return usage


def paired_usage(standard, trial):
    optimized = checked_usage(trial, len(standard["samples"]), unbox=True)
    require(standard["ticksPerSecond"] == optimized["ticksPerSecond"] and
            all(x["instructions"] == y["instructions"] and y["unboxedInputs"] <= y["instructions"]
                for x, y in zip(standard["samples"], optimized["samples"])),
            "E_UNBOX 시간 단위, 실행 명령 수 또는 포장 생략 횟수가 맞지 않습니다.")
    return dict(optimized, standard=standard)


def compare_usage(report, strict=False, show=False):
    usage = report["usage"]
    invariant(usage["before"].keys() == usage["after"].keys())
    for app, old in usage["before"].items():
        new = usage["after"][app]
        results = report["consumers"].get(app, report["results"])
        invariant(len(old["samples"]) == len(new["samples"]) == len(results))
        if show:
            print(f'{app}  ·  실행 명령 파일(.obc) {old["imageBytes"]} → {new["imageBytes"]}바이트')
        for i, (x, y) in enumerate(zip(old["samples"], new["samples"]), 1):
            case = f'{app} 예시 {i} {results[i-1]["entry"]}'
            counters = COUNTERS
            if "chunkBytes" in results[i-1]:
                case += f' 조각 예산 {results[i-1]["chunkBytes"]}바이트'
                counters = dict(COUNTERS, chunkPeakBytes="조각 보관 최고치(바이트)")
            if "runLimitBytes" in results[i-1]:
                case += f' 실행 한도 {results[i-1]["runLimitBytes"]}바이트'
                counters = dict(counters, runPeakBytes="출력 포함 실행 최고치(바이트)")
            if strict:
                comparisons = [("", x, y)]
                if "standard" in new:
                    comparisons.append(("기본 실행 ", old["standard"]["samples"][i-1],
                                        new["standard"]["samples"][i-1]))
                for mode, start, end in comparisons:
                    for key, name in counters.items():
                        require(end[key] <= start[key],
                                f'E_GROWTH {case} · {mode}{name} {start[key]} → {end[key]}')
            if show:
                stats = " · ".join(f'{label} {x[k]} → {y[k]}' for k, label in counters.items())
                t0 = x["ticks"] * 1e6 / old["ticksPerSecond"]
                t1 = y["ticks"] * 1e6 / new["ticksPerSecond"]
                timing = "단계 시간 합계" if "callbacks" in results[i-1] else "한 번 실행"
                print(f'{case}  ·  {stats} · {timing} {t0:.2f} → {t1:.2f}μs')
                if "standard" in new:
                    normal = new["standard"]["samples"][i-1]
                    print(f'  최종본 포장 생략 {y["unboxedInputs"]}회 · 같은 파일의 기본 실행 → 실험 '
                          f'관리 메모리 {normal["gcPeakBytes"]} → {y["gcPeakBytes"]}바이트 '
                          f'· 회수 {normal["collections"]} → {y["collections"]}회')


def report_step(report):
    info = report["change"]
    if "virtBuilds" in report:
        count = sum(map(len, report["virtBuilds"]["after"].values()))
        if info.get("deviceChecks"):
            count += len(info["deviceChecks"])
            print("직접 검사한 기기 입구  " + ", ".join(c["binding"]["mode"] for c in info["deviceChecks"]))
        print(f"가상 기기용 빌드 {count}건 변경 전후 통과 · 기기에서의 실행은 별도 검사")
    if report["operation"] == "reorder":
        print(f'{info["function"]}의 입력  {", ".join(info["inputs"])} → {", ".join(info["order"])}')
        print(f'이름으로 지정한 호출 {len(info["namedSites"])}곳과 작업 시작 {len(info["launchSites"])}곳 유지 · 추가 함수 없음')
        if info.get("bindingChecks"):
            print("작업에 전달한 값을 원래 입력 선언과 대조한 앱  " + ", ".join(info["bindingChecks"]))
    elif report["operation"] == "move":
        print(f'{report["target"]} 모듈의 선언 {len(info["declarations"])}개를 {report["item"]} 쪽으로 이동')
    elif report["operation"] == "block":
        print(f'{info["function"]} → {info["helper"]}  선택 {len(info["selected"])}개 · 하위 포함 {info["statements"]}개')
        feeding = info.get("feeding") or info.get("intent", {}).get("feeding")
        if feeding:
            level = "직접 입력" if feeding["mode"] == "direct" else "앞 단계 포함"
            print(f'원래 자리에 남는 문장  {feeding["sink"]}  ·  {level}')
        if "intent" in info:
            intent = info["intent"]
            from refactor_assist import describe
            what = "직접 고른 계산  " if intent.get("manual") else "요청에서 확인한 계산  "
            print(what + (describe(intent["take"]) or intent.get("position", "없음")))
            print("남길 계산  " + (describe(intent["keep"]) or "식별하지 못함"))
            print("표시된 이름과 구간만 대조했습니다. 요청 전체와 일치하는지 검토하세요.")
        print('입력  ' + (", ".join(info["captured"]) or "없음"))
        print('이어서 쓸 값  ' + (", ".join(info["outputs"]) or "없음"))
        if info["returns"] or info["propagates"]:
            print(f'반환 {info["returns"]}곳 · 실패 전파 ' + ("있음" if info["propagates"] else "없음"))
        if info["tailSuggestion"]:
            print(f'참고  바로 뒤의 반환까지 함께 옮기려면 {info["tailSuggestion"]} 범위를 검토하세요.'
                  ' 새 함수에서 최종값을 바로 돌려줄 수 있습니다. 이 대안은 별도로 검증해야 합니다.')
    elif report["operation"] == "value":
        for member in info["members"]:
            refactor_value.describe(member)
            action = "기존 자료형 사용" if member["shared"] else "새 자료형 생성"
            print(f'{action}  {member["valueType"]}  ·  그대로 전달 {member["passedThrough"]}곳')
        if "helper" in info:
            print(f'{info["function"]} → {info["helper"]}  ·  내부 호출 {info["calls"]}곳 변경, 기존 입구 유지')
    elif report["operation"] == "inline":
        print(f'{info["function"]} 본문을 함수 {len(info["callers"])}개 안의 호출 {info["calls"]}곳에 합쳤습니다.')
        print("변경한 함수  " + ", ".join(info["callers"]))
        if info["bindings"]:
            print(f'계산 순서와 횟수를 지키기 위해 값 {info["bindings"]}개를 따로 저장합니다.')
        if info["retainedEntry"]:
            print(f'기존 함수 유지  ·  같은 패키지에서 남은 호출 {info["remaining"]}곳')
        else:
            contract = info["entryContract"]
            if contract["status"] == "positional":
                print(f'주의  패키지를 단독 실행할 때 {info["function"]}을 시작 함수로 지정하던 명령은 새 사본에서 실패합니다.')
            elif contract["protectPosition"]:
                print(f'주의  이 패키지 밖에서 {info["function"]}을 쓰는 도구는 별도 확인이 필요합니다.')
            print(f'패키지 안에 호출이 남지 않은 함수 제거  ·  본문 ID {len(info["reusedIds"])}개 이전, '
                  f'ID {len(info["removedIds"])}개 제거')
    elif report["operation"] == "share":
        print(f'공개 함수 {info["helper"]}({", ".join(info["captured"])}) · 호출 {info["calls"]}곳')
        print(f'공용 계산의 반환 문장 ID  {info["returnId"]}')
        for site in info["sites"]:
            forward = " · 호출한 곳에서 실패 전파" if site["propagates"] else ""
            print(f'  {site["app"]} · {site["owner"]["name"]} {site["selector"]} [{site["site"]["path"]}]{forward}')
    elif report["operation"] == "extract":
        print(f'{info["function"]} → {info["helper"]}  입력 {", ".join(info["captured"]) or "없음"}')
        if "packageFile" in info:
            print(f'연결 패키지  {info["alias"]} · {info["packageFile"]}  '
                  f'{info["beforeRevision"][:12]} → {info["afterRevision"][:12]} · 앱 원문 유지')
        if "appFile" in info:
            moved = info["movedValue"]["after"]
            path = info.get("sourcePath", info["appFile"])
            print(f'옮긴 식  {path}:{info["line"]} [{info["path"]}] → '
                  f'{path}:{moved["line"]} [{moved["path"]}]')
    else:
        if report["operation"] == "signature":
            print(f'{info["function"]}({", ".join(info["inputs"])}) → {info["helper"]}({", ".join(info["order"])})')
            if info.get("appFile") and info["entryContract"]["protectPosition"]:
                print("기존 입력 순서를 쓰는 외부 입구를 보존했습니다. 이 입구를 통하면 전달 호출이 한 번 늘어납니다.")
            if info.get("canReorder"):
                print("입력 순서만 바꾸려면 reorder를 쓸 수 있습니다. 새 내부 함수로 전달하는 호출이 생기지 않습니다.")
            if info["dropped"]:
                print("새 함수에서 뺀 입력  " + ", ".join(info["dropped"]))
        else:
            print(f'{info["function"]} → {info["helper"]}  {report["item"]}({", ".join(info["fields"])})')
        if info["calls"]:
            print(f'함수 {len(info["callers"])}개 안의 호출 {info["calls"]}곳을 바꾸고 기존 함수의 입구를 유지했습니다.')
        else:
            print("기존 호출은 그대로 두고 원래 함수가 새 내부 함수에 입력을 전달합니다.")
        if info.get("separate"):
            print("개별 입력 유지  " + ", ".join(info["separate"]))
        if "taskChecks" in info:
            print("작업의 입력과 실행 기록을 대조한 앱  " + ", ".join(info["taskChecks"]["apps"]))
        if info["forwardedSites"]:
            print(f'작업의 정체성과 계산·실패 순서를 보존하기 위해 호출 {len(info["forwardedSites"])}곳은 기존 함수를 거칩니다.')
            print("해당 호출이 있는 함수  " + ", ".join(info["forwardedCallers"]))
    for path, entries in info.get("sharedSources", {}).items():
        print(f'공유 원문 {path} · 이 입력 목록에서 함께 바뀌는 모듈 {len(entries)}개')
        for entry in entries:
            print(f'  {entry["file"]}  {entry["bindings"]}')
    for other in info.get("alsoChanged", []):
        print(f'  {other["function"]} → {other["helper"]} · 호출 변경 {other.get("calls", 0)}곳')
    if info.get("sharedSources"):
        print("공유 원문 사본 저장에는 미리보기의 지문을 --expect로 지정하세요.")
    reviews = [("", row) for row in info.get("readerChecks", [])]
    for app, checks in info.get("consumerChecks", {}).items():
        reviews.extend((app+" · ", row) for row in checks.get("readerChecks", []))
    for app, row in reviews:
        print(f'{app}{row["entry"]} · 읽기표 사전 검사 유지 · 만료 {row["findings"]}건 · 조건부 {row["conditional"]}건'
              f' · 펼치지 못한 호출 {row["unexpandedCalls"]}건 · 반복 {row["unexpandedLoops"]}건'
              + (f' · 정리 순서 미확인 {row["unresolvedOrders"]}건' if row.get("unresolvedOrders") else ''))
    for app, samples in info.get("bindingChecks", {}).items():
        for i, sample in enumerate(samples, 1):
            accepted = sum(sample["accepted"].values())
            denied = sum(sample["denied"].values())
            print(f'{app} 예시 {i} · {info["function"]} 작업 시작 접수 {accepted}건 · 거절 {denied}건')
    for file, view in report["views"].items():
        print(f"\n[{file}]")
        if view["removed"]:
            reason = "내부 함수 제거" if report["operation"] == "inline" else "다른 패키지로 이동"
            print(reason + "  " + ", ".join(view["removed"]))
        if view["source"]:
            print(view["source"])
        print()


def next_step(a, step):
    nxt = copy(a)
    nxt.seen, nxt.pick, nxt.request, nxt.expect = None, None, None, None
    nxt.action, nxt.target = step[:2]
    nxt.item = step[2] if len(step) >= 3 else ""
    nxt.name = step[3] if len(step) >= 4 else None
    nxt.more = step[4:]
    nxt.then = []
    return nxt


def prepare(original):
    """Verify a sequence, leaving the final copy private until publication."""
    project, a = original, original.a
    steps = [project.verify()]
    for i, step in enumerate(a.then, 2):
        # Use exactly the validated intermediate project, including refreshed locks.
        work = original.work/str(i)
        work.mkdir()
        if step[0] == "block":
            require(not any(NUMBER.fullmatch(s) for s in step[2].split("..")),
                    "E_RANGE 앞 단계에서 문장 번호가 바뀔 수 있습니다. 이름이나 고정 ID를 지정하세요.")
        nxt = next_step(a, step)
        nxt.source = project.after/project.app
        if project.linked_app:
            nxt.extra_sources = [project.after/name for name in project.sources[1:]]
        if project.lock:
            nxt.lock = project.after/project.lock
            if project.scope:
                nxt.workspace = project.after
            nxt.library = [project.after/n for n in (*project.versions, *project.copies)]
        if project.input_list:
            # Snapshot the preceding private list, never flatten its modules
            # into --source. verify() compares every byte with the last step.
            nxt.source = project.after/project.input_list
            with ExitStack() as handles:
                project = Project(nxt, work, project, handles=handles)
        else:
            project = Project(nxt, work, project)
        require(project.tools == original.tools,
                f"E_STALE {i}단계 전에 편집 도구나 실행기가 바뀌었습니다. 처음부터 다시 검토하세요.")
        steps.append(project.verify(steps[-1]))
    if a.then:
        original.freshness()
    report = steps[0]
    if a.then:
        final = steps[-1]["after"]
        report = dict(operation="sequence", basis=original.basis, steps=steps,
                      consumers=steps[-1]["consumers"], results=steps[-1]["results"], before=original.checked, after=final,
                      compilerCalls=sum(step["compilerCalls"] for step in steps),
                      changed=sorted(k for k in final if final[k] != original.checked.get(k)))
    report["excludedLocks"] = original.skipped
    report["retainedPins"] = original.pinned
    report["consumerLocks"] = {app: name for app, (name, _) in original.consumers.items()}
    report["packageCopies"] = original.copies
    if getattr(a, "run_memory", None) is not None:
        report["runMemory"] = a.run_memory
    if original.kept or (project.scope and (project.linked_apps or None in project.case_locks.values())):
        report["appBindings"] = app_bindings(project, project.after)
    if original.kept:
        report["keptImages"] = project.kept_images[project.after]
    if getattr(a, "usage", False):
        report["usage"] = dict(before=steps[0]["usage"]["before"], after=steps[-1]["usage"]["after"])
        invariant(set(report["usage"]["before"]) == set(report["consumers"]) | {original.app})
        try:
            compare_usage(report, strict=a.no_growth)
        except Refusal as error:
            if report.get("change", {}).get("canReorder"):
                raise Refusal(f"{error}\n입력 순서만 바꾸는 경우 reorder로 새 함수에 전달하는 호출을 피할 수 있습니다.") from None
            raise
    report["unchecked"] = ["externalConsumers", "stringReferences", "generatedFiles", "otherInputs"]
    return project, report


def publish(original, project, report):
    if original.a.out and any(step["change"].get("sharedSources") for step in report.get("steps", [report])):
        require(original.a.expect, "E_SCOPE 같은 원문을 쓰는 모든 모듈이 바뀝니다. --out 없이 먼저 검토하고 --expect로 지문을 지정하세요.")
    if original is not project:
        original.freshness()
    project.publish(report["steps"][-1] if original is not project else report)


def display_report(report):
    if report["operation"] == "anchor":
        return refactor_anchor.display(report, display_report)
    steps = report.get("steps", [report])
    for i, step in enumerate(steps, 1):
        if len(steps) > 1:
            print(f"[{i}/{len(steps)}]")
        report_step(step)
    print("변경 파일  " + (", ".join(report["changed"]) or "없음 · 모든 파일이 원본과 같습니다."))
    if report.get("appBindings"):
        display_apps(report["appBindings"])
    print(f'실행 결과와 상태 {len(report["results"])}건 일치')
    if "runMemory" in report:
        print(f'원본과 각 변경 단계의 실행 메모리 한도  {report["runMemory"]}')
    if "usage" in report:
        compare_usage(report, show=True)
    for app, results in report["consumers"].items():
        print(f"함께 검사한 앱  {app} · 실행 결과와 상태 {len(results)}건 일치")
    for app, cases in [("기준 앱", report["results"]), *report["consumers"].items()]:
        for i, case in enumerate(cases, 1):
            if "tasks" in case:
                trace = case["tasks"]
                limit = ""
                if "runMemory" in report:
                    limit = (f'실행 한도 {case["runLimitBytes"]}바이트' if "runLimitBytes" in case else "기본 실행")
                    limit += " · "
                print(f'{app} 작업 예시 {i}  ·  한 차례 {case["quantum"]}명령  ·  '
                      f'{limit}시작 {trace["workers"]}건 · 연결 {trace["channels"]}개 · '
                      f'송신 {trace["sent"]}건 · 수신과 회수 {trace["delivered"]}건  ·  작업 기록 일치')
                if limit:
                    outcomes = trace["outcomes"]
                    print(f'  시작 거절 {trace["denied"]}건 · 자원 중단 {outcomes["resource"]}건 · '
                          f'취소 {outcomes["cancelled"]}건 · 실패 {outcomes["failed"]}건 · '
                          f'하위 작업 실패 {outcomes["childFailed"]}건')
                if "files" in trace:
                    f = trace["files"]
                    print(f'  파일 {len(f["inputs"])}개 · 열고 닫은 표 {f["opens"]}개 · 읽기 시도 {f["reads"]}회 · '
                          f'인계 성공 {f["moves"]}회 · 파일 동작 실패 {f["failures"]}회 · 권한과 이력 일치')
                    if "chunks" in f:
                        chunks = f["chunks"]
                        print(f'  조각 보관 {chunks["limitBytes"]}바이트 한도 · 대기 {chunks["parks"]}회 · '
                              f'재시도 {chunks["retries"]}회 · 대기 중 취소 {chunks["cancelledWhileParked"]}회 · '
                              f'공간 부족 {chunks["refusals"]}회')
            if "callbacks" in case:
                record = case["result"]
                tag = record["status"] if "plan" in record else record["root"]["tag"]
                status = "성공" if tag == "ok" else "실패"
                phase = {"start": "시작", "step": "누적", "finish": "마무리"}[record["phase"]]
                limit = f' 실행 한도 {case["runLimitBytes"]}바이트' if "runLimitBytes" in case else ""
                if "plan" in record:
                    plan = record["plan"]
                    if record["phase"] == "step":
                        phase = "변환"
                    if "inputs" in case:
                        read = " · ".join(f'원본 {n} {used["inputBytes"]}/{source["inputBytes"]}바이트 읽음'
                                          for n, (used, source) in enumerate(
                                              zip(plan["inputs"], case["inputs"], strict=True), 1))
                    else:
                        read = f'{plan["inputBytes"]}/{case["inputBytes"]}바이트 읽음'
                    if "separator" in plan:
                        read += f' · {plan["separator"].upper()} {plan["columns"]}열 · 자료 {plan["rows"]}행'
                        if "failure" in plan:
                            site = plan["failure"]
                            if "record" in site:
                                read += f' · {site["record"]}번째 기록'
                            read += f' · {site["file"]}:{site["line"]} [{site["path"]}]'
                    print(f'{app} 변환 예시 {i}{limit}  ·  {phase}에서 {status} 일치  ·  '
                          f'{read}  ·  출력 {plan["outputBytes"]}바이트 지문 일치 (변환 파일 미저장)')
                elif "review" in record:
                    print(f'{app} 표 예시 {i}{limit}  ·  {phase}에서 {status} 일치  ·  '
                          f'{record["columns"]}열 · 자료 {record["rows"]}행  ·  '
                          f'{record["bytesConsumed"]}/{case["inputBytes"]}바이트 처리  ·  칸 사용과 상태 일치')
                else:
                    print(f'{app} 파일 예시 {i}  ·  {phase}에서 {status} 일치  ·  '
                          f'{record["bytesRead"]}/{case["inputBytes"]}바이트 읽음')
    for name, ids in report["retainedPins"].items():
        print(f"일부 판본 유지  {name} · {', '.join(ids)}")
    for name, reason in report["excludedLocks"].items():
        if reason == "differentRevision":
            print(f"다른 판본 유지  {name} · 사본에 포함하지 않음")
    print("확인 범위 밖  나머지 앱, 문자열 참조, 생성 파일, 시험하지 않은 입력")


def display_apps(bindings):
    for app, row in bindings.items():
        if row.get("standalone"):
            print(f'{app} · 단독 실행 · {row["revision"][:12]}')
            continue
        print(f'{app} · {row["lock"]} · ' + ("기존 판본 유지" if row["keep"] else "변경 대상"))
        if "sources" in row:
            print("  원문 순서  " + " → ".join(row["sources"]))
        for entry in row["imports"]:
            print(f'  {entry["alias"]} · {entry["file"]} · {entry["revision"][:12]}')


def main(a):
    with ExitStack() as stack:
        refactor_fold.pin_cases(a, stack)
        refactor_task_files.pin(a, stack)
        return dispatch(a, stack)


def dispatch(a, stack):
    if a.action == "guide":
        from refactor_guide import guide
        return guide(a, Project, prepare, publish, display_report)
    if a.action == "assist":
        from refactor_assist import preview
        return preview(a, report_step)
    if a.out:
        require(not a.out.exists(), "E_DESTINATION 이미 있는 경로입니다. 새 폴더 이름을 지정하세요.")
    with TemporaryDirectory(prefix="om-refactor-", dir=a.out.parent if a.out else None) as tmp:
        if is_input_list(a.source) or a.action == "anchor":
            original = Project(a, Path(tmp), handles=stack)
        else:
            original = Project(a, Path(tmp))
        if getattr(a, "list_apps", False):
            original.freshness()
            bindings = app_bindings(original, original.base)
            if a.json:
                print(json.dumps(dict(apps=bindings, excludedLocks=original.skipped,
                                      compilerCalls=original.commands, executed=False), ensure_ascii=False))
            else:
                print("현재 연결과 변경 예정 범위 · 함수 확인, 빌드와 실행 전")
                display_apps(bindings)
                for lock, reason in original.skipped.items():
                    print(f'제외  {lock} · ' + ("다른 판본" if reason == "differentRevision" else "다른 패키지"))
            return
        if a.action == "explore":
            if original.linked_app:
                from refactor_app_explore import explore_app
                return explore_app(original)
            return explore(original)
        if a.action == "anchor":
            project, report = original, refactor_anchor.prepare_release(original, next_step, prepare)
        else:
            project, report = prepare(original)
        # Fail on a malformed report while the checked copy is still private.
        if a.json:
            message = json.dumps(report, ensure_ascii=False)
        else:
            with redirect_stdout(StringIO()) as rendered:
                display_report(report)
            message = rendered.getvalue()
        publish(original, project, report)
    if a.json:
        print(message)
        return
    if not a.out:
        print("미리보기")
    print(message, end="")
    print("원본·요청 지문  " + report["basis"])
    if not a.out and a.action == "anchor":
        print("저장하려면 --expect 지문 --out 새폴더를 지정하세요.")
    else:
        print(f"새 사본  {a.out}" if a.out else "저장하려면 --out 뒤에 새 폴더 이름을 지정하세요.")


if __name__ == "__main__":
    try:
        main(cli())
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, RecursionError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"중단  {exc}")
