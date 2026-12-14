# 옴니스 0.22~0.23 AI 편집 실험 재현

[restore_query.py](restore_query.py)는 요청을 옴니스 자료로 변환하고 [restore_trace.py](restore_trace.py)는 한 검토 기록 안에서 중복을 제거한다. [시험 144회와 개발 순서](../../docs/implementation/RESTORE-QUERY.md) · [응답 재검사](../../tests/verify_restore_query.py) · [질문별 비교](../../output/restore-query-0.23/OMNIS_조건으로찾기.html)

[restore_selection.py](restore_selection.py)는 두 판본에 묶인 복구 목록에서 항목별 제안을 읽는다. [자세한 판단](../../docs/implementation/BUILD-UNDO.md) · [96개 응답과 검증](../../tests/review_restore.py) · [직접 선택과 AI 비교](../../output/build-undo-0.23/OMNIS_선택복구.html)

[argument_history.py](argument_history.py)는 완료된 변경 기록에서 같은 인자를 접고 복원한다. 판본에 묶인 선택표에서 AI가 되돌릴 번호만 제안한다. [시험 결과 192회](../../docs/implementation/BUILD-ARGS.md) · [응답 재검사](../../tests/review_argument_history.py) · [조건별 비교 화면](../../output/build-args-0.23/OMNIS_입력되돌리기.html)

[slot_local.py](slot_local.py)는 한 곳으로 좁힌 제안의 긴 검토표를 동일한 고정 자료에서 복원한다. 승인은 기존 검사를 전부 거친다. [두 설명 96회 비교](../../docs/implementation/BUILD-OPT.md) · [저장 기록 재검사](../../tests/review_slot_local.py) · [화면에서 대조](../../output/build-opt-0.23/OMNIS_AI조건비교.html)

[slot_intent.py](slot_intent.py)는 조건, 위치와 원본 판본을 함께 확인한 뒤 후보만 만든다. [동일 위치의 다른 조건 차단](../../tests/test_slot_intent.py) · [48개 사례 읽기](../../output/build-small-0.23/OMNIS_AI위치검토.html)

[slot_query.py](slot_query.py)는 판본에 묶인 호출 목록에서 조건 하나를 조회한다. 제안한 위치는 기존 미리 보기로 확인한다. [세 방식 비교](../../docs/implementation/SLOT-QUERY.md) · [모델 호출 없는 검증](../../tests/review_slot_query.py) · [Python 대조](../../tests/slot_query_controls.py)

[launch_focus.py](launch_focus.py)는 편집기에서 선택한 문장의 판본·고정 식별자·표시 위치를 대조하고 그 한 곳만 보여준다. [오답과 재시도](../../tests/test_launch_focus.py) · [판단과 한계](../../docs/implementation/BUILD-DEMAND.md)

[location_pick.py](location_pick.py)는 번호 하나만 제안받는다. [두 모델 120회 비교와 재검증](../../docs/implementation/LOCATION-TRIAL.md) · [기록된 응답으로 재검증](../../tests/review_locations.py) · [실행 위치를 맞춘 Python 대조](../../tests/location_controls.py)

[launch_location.py](launch_location.py)는 열람 구분까지 같은 여러 문장을 위치와 수량으로 구분한다. [실제 후보와 오답 대조](../../tests/test_launch_location.py) · [세 가지 토큰 측정과 검증 기록](../../output/build-reread-0.23/locations.json) · [판단과 적용 범위](../../docs/implementation/BUILD-REREAD.md)

[launch_clarify.py](launch_clarify.py)는 문장을 구별하는 관찰값 하나를 묻고 미리 보기까지만 만든다. [반례 시험](../../tests/test_launch_clarify.py) · [답을 모르는 경우와 오답 비교](../../tests/review_clarify.py) · [측정과 한계](../../docs/implementation/BUILD-LOGIC.md)

[launch_board.py](launch_board.py)는 판본과 선택표에 묶인 임시 번호를 사용한다. 확인은 사용자가 맡는다. [직접 선택 시험](../../tests/test_launch_board.py) · [재시도 재구성](../../tests/review_board_replay.py) · [결과와 한계](../../docs/implementation/BUILD-SHIFTS.md)

[launch_preview.py](launch_preview.py)는 한·영 선택지로 받은 추천을 미리 보기에 연결한다. 프로그램 수정에는 별도 확인이 필요하다. [첫 추천 시험](../../tests/trial_launch_preview.py) · [결과와 한계](../../docs/implementation/BUILD-TRANSFER.md)

[launch_scope.py](launch_scope.py)는 편집 범위를 먼저 받는다. 사용자가 열람 조건을 정하면 모델을 생략한다. 조건 추천을 받아도 판본·문장·범위·수량을 독립적으로 확인한다. [시험 결과](../../docs/implementation/BUILD-ISOLATION.md) · [두 모델의 응답 대조](../../tests/trial_launch_scope.py) · [거절과 재현 시험](../../tests/test_launch_scope.py)

[launch_edit.py](launch_edit.py)는 보관한 기록에서 발급·읽기 건수를 대조하고 문장 전체 변경을 확인한 뒤 새 정규 패키지 후보를 만든다. [포장 예제와 AI 검토](../../docs/implementation/BUILD-ROUTES.md) · [독립 수정 검사](../../tests/test_launch_edit.py) · [두 모델의 후보 선택](../../tests/trial_launch_edit.py)

[ticket_review.py](ticket_review.py)는 검사한 실행 파일과 보관한 기록을 결합한다. 위치와 집계 기준을 모두 지정하면 해당 수치를 직접 확인할 수 있다. [예제 명령과 네 방식 비교](../../docs/implementation/BUILD-FLOWCHECK.md) · [실제 모델 시험](../../tests/trial_ticket_review.py) · [범위 및 지문 검사](../../tests/test_ticket_review.py)

[작업표와 취소 사유](../../docs/implementation/BUILD-DUTY.md)의 `--review`는 아무도 안 읽은 표와 담당 구역이 확인하지 못한 표를 겹침과 함께 표시한다. [질문 27개와 보류 기준](../../tests/trial_task_duty.py) · [원인과 전달 경로 검사](../../tests/test_duty_clients.py)

[task_audit.py](task_audit.py)는 한 실행에서 거절, 읽지 않은 실패, 담당 구역 미확인, 정리 실패를 각각 집계한다. [task_sites.py](task_sites.py)는 같은 판본을 재빌드하고 실행 기록과 기다림 후보를 결합한다. [작업 지도와 명령](../../docs/implementation/BUILD-AUDIT.md) · [두 모델의 읽기 전용 시험](../../tests/trial_task_audit.py) · [비용 재계산](../../tests/review_task_trials.py) · [Python과 옴니스 대조](../../tests/review_task_controls.py)

0.23의 [field_selection.py](field_selection.py)는 묶음의 칸이 도착하는 곳을 따라간다. 확인한 도착점과 요청의 범위가 있어야 하며 번호를 고른 뒤에는 원본 문장을 독립적으로 검토한다. [배송비 지도](../../docs/implementation/BUILD-STAGES.md) · [도착점 시험](../../tests/test_field_routes.py) · [실제 모델 응답 집계](../../tests/review_field_trials.py) · [Python 대조군](../../tests/trial_field_python.py)

0.23의 [copy_table.py](copy_table.py)는 한 판본에서 변경 없는 복사를 따라간 조회 결과에만 짧은 식별자를 붙인다. [예약 예제와 측정](../../docs/implementation/BUILD-RECORDS.md) · [복원과 거절 검사](../../tests/test_copy_uses.py) · [과거 응답 재사용과 Python 대조](../../tests/review_record_controls.py)

0.23의 [use_selection.py](use_selection.py)는 한 대입의 값을 받는 상수로 문장을 고른다. 같은 판본에서 다른 사용처가 있는지, 중간에 조건이 갈리는지 확인한다. [주문 예제와 결과](../../docs/implementation/BUILD-COLLECTIONS.md) · [응답 시험](../../tests/trial_use_choices.py) · [편집 검증](../../tests/test_use_client.py)

0.23의 [history_selection.py](history_selection.py)는 같은 변수에 직전에 들어간 값으로 문장을 구별한다. [공연 예제](../../docs/implementation/BUILD-RESULTS.md)에서 함수 본문과 번호를 쓰는 방법, 직전 장면을 쓰는 방법, 이미 열어 둔 문서를 재사용하는 방법을 나눠 측정했다. [모델 응답](../../tests/trial_history_choices.py)과 [판본 및 승인 확인](../../tests/test_history_client.py)을 따로 시험했다.

0.23의 [갈래별 대입 조회](../../docs/implementation/BUILD-CASES.md)는 한 대조에 직접 연결된 경우 이름을 한 번의 답변에만 쓴다. [응답 시험](../../tests/trial_case_choices.py)과 [실제 편집 검증](../../tests/test_case_client.py)에서 답변과 승인 권한을 구분했다.

0.23의 [write_selection.py](write_selection.py)는 같은 변수가 값을 여러 번 받을 때 한 소스 문장 전체를 바꾼다는 확인과 검토한 문장 번호를 요구한다. 특정 회차만 지정하거나 범위를 정하지 않았다면 AI를 호출하기 전에 멈춘다. [게임 예제와 비용 기록](../../docs/implementation/BUILD-PATHS.md) · [적용 범위 시험](../../tests/test_write_scope.py)

0.23의 [member_selection.py](member_selection.py)는 하나의 조회에서 AI의 번호 또는 이름 응답을 검토용 수정안으로 연결한다. 쓰기 명령과 승인 권한은 호출자에게 남긴다. [배송 예제와 측정 방법](../../docs/implementation/BUILD-FILLS.md) · [두 모델의 응답 72개 재생 시험](../../tests/test_member_selection.py)

폭을 다루는 연산도 `operator_owners.py PACKAGE --catalog --widths --numbered`로 조회할 수 있다. 보이는 각 행의 첫 수가 그 판본에서 쓰는 선택 번호다. `width_menu_trials.py --replay`는 패드 함수 두 개의 이름 변경과 여러 후보에서의 편집 보류를 두 언어에서 검산한다. [결과와 명령](../../docs/implementation/WIDTH-CONTRACTS.md)

0.23의 `operator_owners.py`는 검사한 패키지의 연산·입력·결과 종류로 함수를 찾는다. `--catalog`로 목록을 열고, 그 판본과 모듈에서만 유효한 번호로 이름을 고친 후보를 만들 수 있다. [명령 사용법과 72시행 결과](../../docs/implementation/OPERATOR-TYPES.md)

`source_bindings.py`에서 `--target-table`은 중복 선언을 한 응답의 표로 묶고, `--field-occurrence N`은 한 문장에서 N번째 칸 읽기와 같은 선언을 가리킨 횟수를 돌려준다. [사용법·모델 비교·재현 명령](../../docs/implementation/AI-BINDING-VIEW.md)

## 원문에서 이름이 가리키는 선언 찾기

`function_fields.py`는 모듈·함수·칸 이름으로 원문 묶음에서 실제 읽기를 찾는다. `--package`에서는 판본과 고정 주소를 확인해 이름을 바꾼 후보를 만들 수 있다. [패드 예제와 사용법](../../docs/implementation/BIT-INFERENCE.md)

수치 변환으로 고른 명단 원소도 선언과 연결한다. `fixed_lookup_trials.py`는 세 크기의 프로그램에서 전체 문장과 한 칸 조회에 같은 수정 과제를 준다. [실행 예제·두 모델과 Python 비교·재현 명령](../../docs/implementation/FIXED-INFERENCE.md)

즉석 목록에서 꺼낸 값의 칸을 조회하면 필요한 식까지 따라가 원소 자료형을 확인한다. 기본 조회와 `--expression-reader`에서 함께 사용한다. [명단 예제·오류·비용](../../docs/implementation/SOURCE-INFERENCE.md)

`source_expression.py SOURCE 문장번호`는 옴니스가 읽은 식의 트리와 낱말별 위치를 돌려준다. 이름 조회에서 같은 판독기를 사용하려면 `source_bindings.py`에 `--expression-reader`를 붙인다. [계산식 예제와 두 조회 경로의 비용](../../docs/implementation/SOURCE-EXPRESSION.md)

`source_bindings.py SOURCE 문장번호`는 그 문장에서 값을 읽고 쓰는 이름, 호출 함수·묶음, 인자 이름과 묶음 칸의 선언을 조회한다. `--at`으로 원문의 UTF-8 바이트 한 곳을, `--with`로 같은 패키지의 다른 원문을 지정할 수 있다. 판본 지문은 지정한 파일 모두를 포함한다. [경기·훈련 예제와 사용법](../../docs/implementation/SOURCE-BINDING.md)

## 원문에서 지정한 문장만 조회하기

`source_statement.py SOURCE 1-2`는 원본에서 읽은 바이트의 내용 지문, 줄, 바이트 구간, 문장 전체, 부모 위치를 돌려준다. 여러 번호를 주면 같은 복사본을 한 번 읽고 요청한 순서로 돌려준다. `--expect-sha256`로 이전 조회에서 받은 원문 지문을 확인할 수 있다. [실행 예제와 측정 범위](../../docs/implementation/SOURCE-LAYOUT.md)

`--tokens`를 붙이면 선택한 원문을 옴니스 판독기에 넘겨 낱말별 원래 표기, 읽은 값, 바이트 위치, 문장 종류와 선언 이름을 함께 받는다. 문장 종류와 선언 이름·위치만 필요할 때는 `--declaration`을 쓴다. [한·영 병기와 두 조회의 비용](../../docs/implementation/SOURCE-LEXER.md)

## 공개 함수 선택과 중단

`export_contract.py PACKAGE MODULE --select`는 한 판본의 공개 목록과 허용 답안을 표시하고 표준 입력에서 JSON 한 줄을 받는다. 답을 고정 주소와 입력 수로 복원하거나 중단을 반환한다. [PowerShell 예제, 독립 대조군과 시험 재생](../../docs/implementation/AI-FUNCTION-CHOICE.md)

## 0.23 개발판 · 같은 숫자를 준 선언 구분하기

선택한 칸을 한 정수 상수 선언으로 추적할 수 있을 때 그 선언을 고쳐 별도 후보를 만들 수 있다. 같은 선언의 다른 사용처도 함께 바뀐다. [실제 사용 예제와 Python 대조군](../../docs/implementation/ARRAY-ORIGINS.md)

```powershell
python -X utf8 experiments/ai_view/array_origin_trials.py --out output/fixed-arrays-0.23/ai --replay
python -X utf8 experiments/ai_view/array_origin_trials.py --out build/array-direct-check --direct
```

첫 명령은 저장한 모델 답변으로 후보 편집을 다시 검산한다. 둘째 명령은 같은 세 과제에서 칸·새 값·기대 출력이 주어졌을 때 모델 호출 없이 직접 편집한다. 새 모델 시행에는 비어 있는 결과 경로와 `--model`을 사용한다. 모델 시험은 이 PC의 Ollama에 연결한다.

## 0.23 개발판 · 한 번의 읽기에 값을 넣은 문장

같은 변수에 값을 여러 번 넣을 때 `value_history.py`는 작업과 함수 호출을 구분해 실제 사용한 대입을 알려준다. 전체 실행 기록에서 파일 끝에 닿은 경우만 조회할 수 있다. [예제·검증·한계](../../docs/implementation/VALUE-WATCH.md)

```powershell
python -X utf8 experiments/ai_view/value_history.py output/value-watch-0.23/branch.watch.jsonl --file-state end --occurrence 2 --artifact output/value-watch-0.23/branch.ons
```

## 0.23 개발판 · 읽기, 선언, 호출 중 한 곳 고르기

`--choices`는 해당 판본의 짧은 문장 번호와 수정 후보를 보여준다. `--origins`는 고정 주소·전달식·사용처를 펼친다. AI 비교의 두 조건 모두 실제 파일을 읽은 뒤 선택한 수정의 위치와 결과를 검산한다. [측정 범위와 예제](../../docs/implementation/VALUE-FLOW.md)

```powershell
python -X utf8 experiments/ai_view/file_sites.py output/value-flow-0.23/shared.jsonl --state end --artifact output/value-flow-0.23/shared.ons --choices
python -X utf8 experiments/ai_view/value_flow_trials.py --out output/value-flow-0.23 --replay
```

## 0.23 개발판 · 선택한 연결의 전달과 회수

기록 하나에서 연결 번호를 고르면 그 연결의 접수·전달·읽기·회수 횟수와 종료 원인이 나온다. `--events`를 붙이면 근거가 된 원래 줄을 펼친다. [취소 예제와 측정 범위](../../docs/implementation/CHANNELS.md)

```powershell
python -X utf8 experiments/ai_view/channel_view.py output/channels-0.23/buffered-cancel.jsonl --channel 1
python -X utf8 experiments/ai_view/channel_trials.py --out output/channels-0.23 --replay
```

새 실험에서 첫 명령은 실행 기록을 만들고, 두 번째는 직접 조회와 세 토크나이저를 계측한다. 마지막 명령은 로컬 Ollama에서 Qwen2.5-Coder 7B의 응답을 새로 얻는다. 지정한 연결의 접수·직접 전달·읽기·회수 횟수와 실제 종료 사유가 모두 맞아야 정답이다.

```powershell
python -X utf8 tests/test_channels.py --out build/channel-review
python -X utf8 experiments/ai_view/channel_trials.py --out build/channel-review
python -X utf8 experiments/ai_view/channel_trials.py --out build/channel-review --model
```

## 0.23 개발판 · 기다린 문장 찾기

작업표를 고르면 누가 어느 문장에서 멈췄고 결과를 몇 번 읽었는지 확인할 수 있다. `--facts`는 횟수와 첫 위치, `--events`는 선택한 사건의 원래 순서를 돌려준다. [사용 예제·측정 조건·승인 경계](../../docs/implementation/WAIT-SITES.md)

```powershell
python -X utf8 tests/test_wait_sites.py --out build/wait-review
python -X utf8 experiments/ai_view/wait_costs.py --out build/wait-review
python -X utf8 experiments/ai_view/wait_trials.py --out output/wait-sites-0.23 --replay
```

실제 모델 시험을 새로 하려면 첫 명령의 출력 폴더에 대해 마지막 명령을 `--replay` 없이 실행한다. 로컬 Ollama의 Qwen2.5-Coder 7B를 사용한다.

## 0.23 개발판 · 값 읽기 한 곳 수정

[후보 선택과 실제 편집 예제](../../docs/implementation/REFERENCE-EDIT.md)에서 기본 실행기와 후보 도구를 쓸 수 있다. 아래 순서로 독립 정답과 대조하고 두 로컬 모델의 응답을 검증한다. 모델 서버 없이 기존 시행을 검산하려면 마지막 네 명령에 보관된 `output/reference-edit-0.23`을 사용한다.

```powershell
python -X utf8 tests/test_replace_reference.py
python -X utf8 tests/review_reference_edits.py --out build/reference-check
python -X utf8 experiments/ai_view/reference_trials.py --out build/reference-check
python -X utf8 experiments/ai_view/reference_named_trials.py --out build/reference-check
python -X utf8 experiments/ai_view/reference_choice_trials.py --out build/reference-check
python -X utf8 experiments/ai_view/reference_choice_trials.py --out build/reference-check --open-response
python -X utf8 experiments/ai_view/verify_reference_trials.py --out build/reference-check
python -X utf8 experiments/ai_view/reference_named_trials.py --out build/reference-check --replay
python -X utf8 experiments/ai_view/reference_choice_trials.py --out build/reference-check --replay
python -X utf8 experiments/ai_view/reference_choice_trials.py --out build/reference-check --open-response --replay
```

## 0.23 개발판 · 보관함 진단 조회

[사용 예제와 비교 결과](../../docs/implementation/READER-RECORDS.md)에 읽기 전용 도구의 전체·요약·상세 경로가 있다. 다음 명령은 37개 프로그램의 실행을 이전 판본과 대조하고, 1·16·96개 진단 목록과 실제 로컬 모델의 두 시드를 재생한다. 모델 시험은 로컬 Ollama에 설치된 Qwen2.5-Coder 7B를 사용한다. 마지막 명령은 저장한 응답만으로 검산한다.

```powershell
python -X utf8 tests/review_record_reader_evidence.py --out build/reader-check
python -X utf8 experiments/ai_view/reader_scales.py --out build/reader-check/scales.json
python -X utf8 experiments/ai_view/reader_trials.py --evidence build/reader-check/verification.json --out build/reader-check
python -X utf8 experiments/ai_view/verify_reader_trials.py build/reader-check/verification.json build/reader-check
```

[설계 결정·결과·적용 범위](../../docs/implementation/AI-EDIT-REVIEW.md) · [검증 원자료](../../output/ai-view-0.22/)

## 편집 도구

`omnis_view.py`는 Python 표준 라이브러리와 저장소의 `build/omnis.exe`를 사용한다. 패키지 경로, 루트 ID 또는 표시 번호, 별도 출력 경로를 지정한다. 출력되는 JSON에서 `code`는 조회 화면, `schema`는 응답 규칙이다. 입력 채널마다 한 요청과 한 응답을 연결한다. 오래된 응답을 새 요청의 입력으로 전달하는 클라이언트는 이 계약을 어긴다. 비동기 클라이언트는 조회한 창과 응답을 같은 요청 객체에 묶어야 한다.

```powershell
python -X utf8 experiments/ai_view/omnis_view.py examples/modules/점수.ons 5 build/경기보너스후보.ons
```

화면을 확인한 뒤 `{"row":"126f489c-600c-4e69-a52f-5910b15e38f0","old":2,"new":5}`를 한 줄로 입력하면 검증된 후보 패키지가 생성된다. `--short`는 편집 가능한 줄에 임시 번호를 붙인다. `--echo-window`는 응답에 창 표식도 요구하는 첫 실험을 재현한다. 백엔드가 반환한 고정 ID와 판본은 오류 추적 또는 후속 검토에 쓸 수 있다. 사용자의 의도와 맞는지는 호출자가 검토한다.

## 대조 시험

공개 칸을 사용하는 소비자 문장을 조회하는 실험은 네 과제를 제공한다. 첫 명령은 정답 재생과 세 토크나이저 측정만 수행한다. 두 번째 명령은 설치된 로컬 Qwen2.5-Coder 7B로 별도 폴더에서 같은 과제를 수행한다. 기존 배포 증거 폴더는 이전 판본을 검산하는 데 사용한다. [질문 범위와 보고서 읽는 법](../../docs/implementation/LINKED-IMPACT.md)

```powershell
python -X utf8 experiments/ai_view/linked_impact_trials.py --out build/impact-offline
python -X utf8 experiments/ai_view/linked_impact_trials.py --out build/impact-model --model
python -X utf8 experiments/ai_view/verify_linked_impact.py --out output/linked-impact-0.23
```

### 선택한 정수 한 곳

경기 모듈 보너스의 반환문은 이 예제 판본에서 `5-2`다. 편집기나 호출자가 선택을 기록한 시점의 판본을 `--base`에 넣는다. 편집 시작 뒤 새 판본을 읽어 오래된 선택에 소급해서 붙이면 의도했던 대상을 잃을 수 있다. 다음은 새 값도 사용자가 지정해 모델 호출 없이 후보를 만드는 PowerShell 예제다.

```powershell
$selectedRevision = '803931946b065a0cbfe53fbf43da67e7e12212fb1d463c10e4773f587a2a1994'
'{"new":5}' | python -X utf8 experiments/ai_view/omnis_view.py examples/modules/점수.ons 5 build/선택한보너스.ons --select 5-2 --base $selectedRevision
./build/omnis.exe run build/선택한보너스.ons 주함수
```

출력은 `[15, 30]`이다. `--select`는 해당 판본의 구조번호 또는 고정 ID를 받는다. `--short`를 함께 써도 입력 선택자의 뜻은 같다. 현재 한 번 열린 입력 채널에서 한 번의 답을 받는다. 선택이 없는 기존 호출은 `row`, `old`, `new`를 사용한다. 새 시험은 보관된 결과와 다른 폴더에서 재현한다.

목표 출력까지 안다면 위 편집 명령 끝에 `--entry 주함수 --expect-output '[15, 30]'`을 붙인다. 선택한 문장의 변경을 검사한 뒤, 외부 파일 권한을 주지 않은 임시 후보를 실행한다. 출력 본문이 정확히 맞을 때만 목적지에 게시한다. 호출할 함수에 실행 인자가 필요한 경우에는 그 검사가 실패한다. 숫자가 같아도 다른 줄을 고쳤을 수 있으므로 기존 주소·판본 검사 역시 거친다.

```powershell
python -X utf8 experiments/ai_view/benchmark.py --out build/ai-selected-check
python -X utf8 experiments/ai_view/model_trials.py --bound --selected-literals --out build/ai-selected-check
python -X utf8 experiments/ai_view/benchmark.py --model-summary --out build/ai-selected-check
python -X utf8 experiments/ai_view/derived_trials.py --out build/ai-selected-check/derived
python -X utf8 experiments/ai_view/benchmark.py --model-summary --out build/ai-selected-check/derived
python -X utf8 experiments/ai_view/review_selected.py --out build/ai-selected-check --comparison build/ai-selected-check/comparison.json
```

### 이름 변경과 문장 이동

편집기에서 대상을 골랐다면 `--select`에 현재 구조번호나 고정 ID를 전달한다. 여러 문장의 순서는 옵션을 준 순서다. `--scope`는 조회·편집 범위이며, `--select`는 실제로 바꿀 문장을 고정한다. 기본 주소는 구조번호이고 모든 저장 작업은 고정 ID로 수행한다. `--address id --layout inline`이면 각 문장 옆에 고정 ID를 표시한다.

```powershell
python -X utf8 experiments/ai_view/refactor.py rename examples/modules/점수.ons build/경기득점후보.ons --select 1-1
```

한 줄로 `{"new":"득점"}`을 입력한다. 편집 전에 만든 요청을 재생하는 예제는 아래와 같다. 점수가 30에서 25가 되며, 같은 입력과 요청을 같은 목적지에 다시 적용할 수 있다.

```powershell
python -X utf8 experiments/ai_view/refactor.py move output/ai-refactor-0.22/examples/점수규칙.ons build/점수순서후보.ons --request output/ai-refactor-0.22/examples/점수문장이동.json
./build/omnis.exe run build/점수순서후보.ons 주함수
```

`--describe`는 보기를 반환한다. 별도 채널에 보관할 요청은 반환된 `view`와 `edit`를 한 객체로 저장하고 `--request`로 적용한다. 판본·범위·주소 방식·미리 고른 대상이 바뀌면 재생을 거절한다. `--impact`는 전후 직접 사용처와 영향을 받는 선언까지 출력한다.

```powershell
python -X utf8 experiments/ai_view/test_refactor.py
python -X utf8 experiments/ai_view/review_refactor.py --out build/ai-refactor/validation-paired.json
python -X utf8 experiments/ai_view/refactor_trials.py --out build/ai-refactor
python -X utf8 experiments/ai_view/refactor_trials.py --held-out --out build/ai-refactor/holdout
python -X utf8 experiments/ai_view/refactor_trials.py --inline-control --out build/ai-refactor/inline
python -X utf8 experiments/ai_view/refactor_trials.py --preselected --out build/ai-refactor/preselected
```

### 한 번의 실행에서 파일 수명 조회

실행 기록의 표 번호를 조회하는 예제다. 정규 프로그램 안의 선언 이름으로 들어가는 편집 명령은 [함수 이름에서 정수 교체까지](#함수-이름에서-정수-교체까지)에 있다.

저장한 작업 기록에서 실행표 3에 대한 사실을 직접 읽는 예제다. 반환하는 `destinations`는 인계 목적지들, `owner`는 닫기를 실행하도록 지시한 구역, `closed`는 관찰한 닫기의 성공 여부다. `lines`는 원래 실행 기록의 줄 번호다.

```powershell
python -X utf8 experiments/ai_view/file_lifetime.py output/seed-0.23-dev-handoff/읽기인계.trace.jsonl 3
python -X utf8 experiments/ai_view/trace_view.py output/seed-0.23-dev-handoff/읽기인계.trace.jsonl 3
```

두 번째 명령은 해당 표가 `actor`, `ticket`, `from`, `to` 중 한 곳에 나타난 사건 전체와 마지막 실행 결과를 준다. 여러 번호를 주면 합집합을 원래 순서로 받는다. 다시 조회할 때 `--sha256`에 앞서 받은 지문을 주면 파일이 바뀐 경우를 거절한다. 대상 번호는 한 번의 실행에 속한다. 두 명령 모두 입력 파일을 읽기만 한다. 기록에 남지 않은 인과관계와 다른 경로에서 발생할 수 있는 사건은 이 조회의 범위 밖이다.

```powershell
python -X utf8 experiments/ai_view/trace_trials.py --out build/ai-trace-check
python -X utf8 experiments/ai_view/review_trace.py --out build/ai-trace-check
```

첫 명령은 로컬 모델에서 두 입력 조건을 비교하고 두 번째 명령은 공개 조회 명령, 기대 사건, 성공당 비용을 재검산한다. [결과와 적용 범위](../../docs/implementation/AI-TRACE.md)

### 함수 이름에서 정수 교체까지

`find`는 검사한 소스와 정규 패키지에서 이름 있는 선언을 찾는다. 정확한 이름과 접두어, 모듈, 한글·영어 문장 종류, 특정 문장 아래 범위를 지정할 수 있다. 이름은 유니코드 NFC로 정규화하고 대소문자를 구별한다. 결과가 여럿이면 각각을 반환한다. 패키지 결과의 `revision`과 선언의 `id`가 다른 도구에 건네는 주소다. 보기 번호는 `--dense`와 소스 정렬에 따라 달라질 수 있다.

```powershell
$패키지 = './examples/modules/점수.ons'
$검색 = ./build/omnis.exe find $패키지 --module 경기 --name 보너스 --kind 함수 | ConvertFrom-Json
$함수 = $검색.matches[0].declaration.id
./build/omnis.exe replace-int $패키지 $검색.revision ./build/경기직접교체.ons $함수 2 5
./build/omnis.exe run ./build/경기직접교체.ons
```

위 예제의 검색 조건은 한 건에 일치한다. 여러 문서를 다루는 프로그램에서는 건수를 확인한 뒤 고른다. 같은 경로를 한 번에 수행하는 `named_literal.py`는 정확히 한 함수에 일치하는지 검사하고 기대 출력까지 확인한 후 게시한다. 이미 조회했던 판본에 대한 요청이면 `--base`를 준다. 숫자가 여러 번 쓰였을 때는 `show`로 범위를 확인하고 해당 문장의 고정 ID를 `replace-int`에 주거나, 기존 속성 편집기로 구체적인 식을 지정한다.

```powershell
python -X utf8 experiments/ai_view/named_literal.py ./examples/modules/점수.ons ./build/경기보너스5.ons 보너스 2 5 --module 경기 --expect-output "[15, 30]"
python -X utf8 experiments/ai_view/omnis_view.py ./examples/modules/점수.ons 보너스 ./build/대화형후보.ons --find-function --module 경기
```

두 번째 명령은 해당 함수 본문을 열고 기존 편집기의 정수 변경 응답을 받는다. `replace-int`는 목록·호출 인자·조건 등 식 안쪽도 조사한다. 현재 판본과 입력값을 모두 확인하고 원본과 다른 후보를 만든다. 숫자의 직접 부호는 값에 포함한다. 글자·분수·기계 비트값은 정수로 검색되지 않는다.

```powershell
python -X utf8 tests/test_find.py
python -X utf8 tests/test_replace_integer.py
python -X utf8 experiments/ai_view/test_named_literal.py
python -X utf8 experiments/ai_view/review_discovery.py --out output/ai-discovery-0.23
python -X utf8 experiments/ai_view/discovery_trials.py --named --out build/ai-discovery-new
```

네 번째 명령은 보관한 두 실행기와 모델 답변을 사용해 오프라인으로 다시 채점한다. 마지막 명령은 로컬 Ollama에서 새 모델 시행을 수행한다. [설계 판단과 실측](../../docs/implementation/AI-DISCOVERY.md)

### 정수 한 곳 편집

작업 폴더의 PowerShell에서 실행한다. 기존 `.tools/representation-check`와 `.tools/tokenizer-data`가 세 토크나이저를 제공한다. 계측에는 Python의 `psutil`, 변경분 대조에는 Git을 쓴다. 새 측정은 다른 출력 폴더에 저장해 발표 수치를 보존한다. 대표 예제는 옴니스와 Python 양쪽의 고정 정답으로 검증한다.

```powershell
python -X utf8 experiments/ai_view/test_window.py
python -X utf8 tests/test_structure_tools.py
python -X utf8 tests/test_tree_edit.py
python -X utf8 tests/test_dependencies.py
python -X utf8 experiments/ai_view/benchmark.py --out build/ai-review
```

실제 추론 시험은 로컬 Ollama에 설치된 `qwen2.5-coder:7b`를 사용한다. 결과 폴더의 모델 파일 지문과 설정이 일치할 때만 완료한 조합을 이어서 사용한다. 표기를 비교하는 마지막 묶음은 위에서 생성한 비교 원자료의 해시도 검사한다.

```powershell
python -X utf8 experiments/ai_view/model_trials.py --out build/ai-review
python -X utf8 experiments/ai_view/model_trials.py --bound --out build/ai-review/bound
python -X utf8 experiments/ai_view/model_trials.py --bound --holdout --out build/ai-review/holdout
python -X utf8 experiments/ai_view/model_trials.py --bound --surfaces build/ai-review/comparison.json --out build/ai-review/surfaces
python -X utf8 experiments/ai_view/benchmark.py --model-summary --out build/ai-review
python -X utf8 experiments/ai_view/benchmark.py --model-summary --out build/ai-review/bound
python -X utf8 experiments/ai_view/benchmark.py --model-summary --out build/ai-review/holdout
python -X utf8 experiments/ai_view/benchmark.py --model-summary --out build/ai-review/surfaces
```

`comparison.json`에 정적 보기 원문·바이트·세 토큰 수, 정답 편집의 직렬화와 시간·메모리 표본이 들어 있다. `model-trials.jsonl`은 작업별 실제 대화 이력·모델 답·수정 검증·재시도·시간·모델 계수를 담는다. `model-summary.json`에서 모든 시도의 비용을 성공 건수로 나누며, 성공이 0건인 셀은 JSON의 `null`로 기록한다. 이는 통계 보고에 쓰는 표기다. 창 표식은 실행마다 새로 생성하므로 토큰 수는 재실행 때 조금 달라질 수 있다. 모델 무작위 시드는 창 표식과 별도로 고정한다.
## 파일·작업 효과 조회 재현

프로젝트 루트에서 다음 명령을 실행한다. 첫 명령은 이전·현재 실행기를 대조하고 세 토크나이저로 전송량을 센다. 두 번째는 설치된 로컬 Ollama의 Qwen2.5-Coder 7B를 사용한다. 세 번째는 저장된 응답과 모델 호출 없이 얻은 정답을 다시 대조한다. 실행 효과 조회 자체에는 Python이나 Ollama가 필요 없다. [조회 방법과 검증 범위](../../docs/implementation/EFFECTS.md)

```powershell
python -X utf8 tests/review_effect_evidence.py --out build/effect-check
python -X utf8 experiments/ai_view/effect_trials.py --out build/effect-check
python -X utf8 experiments/ai_view/verify_effect_trials.py --out build/effect-check
```

## 파일표 하나의 조각 읽기 조회 · 2-3-1-15

첫 명령은 저장된 기록의 파일표 2에서 데이터·끝·오류 횟수와 마지막 읽기 줄을 찾아준다. 두 번째 명령은 24개 모델 시행의 답을 재채점한다. 직접 조회와 재채점에는 추론 서비스를 구동할 필요가 없다. [설계와 비교 조건](../../docs/implementation/FILE-CHUNKS.md)

```powershell
python -X utf8 experiments/ai_view/file_lifetime.py output/file-chunks-0.23/read-second.jsonl 2 --chunks
python -X utf8 experiments/ai_view/chunk_trials.py --out output/file-chunks-0.23 --replay
```

## 같은 메모리를 쓰는 파일표 두 개 · 2-3-1-16

같은 기록의 2번은 4,096바이트를 읽고, 3번은 대기한 뒤 공간 부족으로 거절된다. 첫 명령에서 번호를 바꾸면 각 표의 마지막 읽기와 공간 대기·거절 횟수를 확인할 수 있다. 이어지는 명령은 저장한 24회·8회 시험의 답과 도구 왕복 토큰을 다시 계산한다. [검토 지도와 해석](../../docs/implementation/CHUNK-BUDGET.md)

```powershell
python -X utf8 experiments/ai_view/file_lifetime.py output/chunk-budget-0.23/two-readers.jsonl 3 --chunks
python -X utf8 experiments/ai_view/chunk_trials.py --out output/chunk-budget-0.23 --budget --replay
python -X utf8 experiments/ai_view/chunk_trials.py --out output/chunk-budget-0.23 --cross-ticket --replay
```

## 파일 끝에서 수정 후보까지 · 2-3-1-17

`trace-files`는 파일을 읽은 문장과 결과를 실행 중에 연결한다. 저장한 기록을 대상으로 `file_sites.py`에서 상태나 입력 순번을 선택할 수 있다. 아래 명령은 대상 번호 없이 파일 끝을 찾고, 새 색인 규격에 따라 위치를 0으로 바꾼 후보를 검사한다. [읽기 결과의 의미와 수정 범위](../../docs/implementation/FILE-SITES.md)

```powershell
$run = 'output/file-sites-0.23'
python -X utf8 experiments/ai_view/file_sites.py "$run/marker.jsonl" --state end --artifact "$run/marker.ons"
python -X utf8 experiments/ai_view/repair_file_offset.py "$run/marker.jsonl" "$run/marker.ons" build/색인수정.ons --new 0 --expect-output "성공(성공([있음(65), 있음(73)]))" --read-file "$run/본문.bin" --read-file "$run/색인.bin"
python -X utf8 experiments/ai_view/file_site_trials.py --out $run --replay
```
