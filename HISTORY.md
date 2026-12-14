# 옴니스 누적 개발 기록

[현재 사용 안내](README.md) · [현재 빌드와 검증 범위](BUILD.md)

이 문서는 쪽 조회를 추가한 5c7bb83까지의 기록을 옮겨 놓은 자료다. 각 항목의 현재형 설명은 작성 당시를 기준으로 읽는다. 과거 실패, 미채택 결과와 비용 기록도 함께 보존했다. 별도 보관으로 표시한 경로는 이 저장소에 포함되지 않으며 현재 배포 파일로 제공하지 않는다. 다른 문서 안의 과거 링크도 별도 자료가 필요할 수 있다. 원래 문서 전체는 해당 커밋의 README.md에서 확인할 수 있다.

**같은 금액의 주문을 두 건씩 넘겨 보기 · 12-1-1-5**

[첫걸음](첫걸음.cmd) 10번은 주문 번호를 `[[41, 31], [32, 33], [51, 11]]` 순으로 보여 준다. 3,500원인 세 건이 두 쪽에 걸쳐 한 번씩 나온다. 읽던 목록과 새로고침한 목록의 차이도 직접 확인할 수 있다.

[결과 읽기와 책갈피 사용법](docs/implementation/PAGINATION.md) · [주문 예제](examples/data/주문쪽.omni) · [쪽 조회 원문](src/stdlib/relations/쪽조회.omni) · [검사 기록](docs/implementation/PAGINATION-CHECK.json)

**고객별 결제 금액과 승인 대기 건수 · 12-1-1-4**

[첫걸음](첫걸음.cmd) 9번의 고객 30은 3,500원과 1,201원을 결제했다. 취소 한 건은 빼고, 승인 대기 한 건은 따로 표시한다. 대기 중인 주문을 허용하지 않으면 5번째 행에서 조회를 멈춘다. 무료 주문, 주문 없음, 금액이 없는 결제도 구별한다.

[결과 읽기와 두 가지 조회 방식](docs/implementation/AGGREGATE.md) · [결제 예제](examples/data/결제요약.omni) · [집계 원문](src/stdlib/aggregate/집계.omni) · [검사 기록](docs/implementation/AGGREGATE-CHECK.json)

**고객과 주문을 연결하기 · 12-1-1**

[0원 주문과 주문 없음](docs/implementation/RELATIONS.md) · [주문 예제](examples/data/주문명단.omni) · [표 결합 원문](src/stdlib/relations/관계.omni) · [검사 기록](docs/implementation/RELATIONS-CHECK.json)

가람은 무료 주문 한 건, 나래는 주문 없음, 다온은 두 건이다. [첫걸음](첫걸음.cmd) 8번을 실행하면 `성공([있음(0), 없음, 있음(3500), 있음(1200)])`을 볼 수 있다. 옴니스로 작성한 관계 모듈이 정수 키로 두 표를 연결하고, 잘못된 참조나 결과 행 수 초과를 확인한다. 이번 구현은 메모리에서 실행한다.

**바꿀 값과 그대로 둘 값을 함께 검토하기 · 2-3-1-149**

[실내·테라스 요금 실습](BUILD.md) · [어디서 잘못 고쳤나](docs/implementation/AI-EDIT-149.md) · [요청별 비교 HTML](output/guard-0.23/OMNIS_유지조건.html) · [비용표](output/guard-0.23/비용표.md) · [검증표](output/guard-0.23/verification.json)

“테라스 요금만 바꾸고 실내는 그대로 둬.” 이미 무료인 실내는 유지 조건으로 기록하고, 테라스에 손님이 있을 때만 요금이 달라지는지 확인한다. 모델 없이 실습할 수 있다. [옴니스 함수](src/stdlib/contracts/유지계약.omni)와 [보호를 적용하는 편집 도구](src/tools/guard_review.py)를 분리했다.

🔴T3 [AI 생성] 위치 미지정의 정확한 완료는 기존 3/16회, 유지 조건 6/16회다. 잘못된 사본이 0개에서 3개로 늘어 선택 기능으로 둔다. 직접 수정도 처음에 요청한 결과와 대조하는 [후속 검사](src/tools/bound_review.py)는 사후 재생에서 세 건을 막았다. 새 요청에서의 효과는 확인 전이다.

**기능 이름과 입력 조건으로 고치기 · 2-3-1-148**

[이번 실험에서 확인한 점](docs/implementation/AI-EDIT-148.md) · [비용표](output/where-0.23/비용표.md) · [요청별 비교 HTML](output/where-0.23/OMNIS_조건선택.html) · [옴니스 조건 함수](src/stdlib/filters/조건선택.omni) · [검증표](output/where-0.23/verification.json)

🔴T3 [AI 생성] 위치를 알려 주지 않은 합성 요청 8개를 각각 두 번 실행했습니다. 예시 번호를 입력한 방식은 0/16회, 기능과 조건을 입력한 방식은 3/16회 완료했습니다. 후자의 완료당 비용은 실패까지 포함해 입력 14,950.67토큰, 출력 846.33토큰, 도구 호출 18.67회, 시간 89.75초입니다. 사용자에게 확인해야 할 때 임의 저장한 사례가 있어 기본 편집 방식은 유지했습니다.

비교 화면은 저장소를 내려받은 뒤 HTML 파일을 열면 됩니다. [개발 계획](docs/implementation/AI-EDIT-REVIEW.md)에서 다음 검사와 채택 조건을 확인할 수 있습니다.

이하 항목도 각 발표 시점의 기록이다.

**원하는 결과를 알려 주면 고칠 곳을 찾을까? · 2-3-1-147**

[AI 요청별 결과](output/aim-0.23/OMNIS_목표탐색.html) · [실패 포함 비용표](output/aim-0.23/비용표.md) · [채점과 한계](docs/implementation/AI-EDIT-147.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · [검증표](output/aim-0.23/verification.json)

🔴T3 [AI 생성] 위치를 알려 주지 않은 요청 8개를 두 번씩 시험했다. 위치 우선 안내는 2/16회, 결과 우선 안내는 3/16회 통과했다. 실패를 합친 완료당 입력은 각각 22,721토큰과 16,525.67토큰이다. 요청에 없는 구현 제약을 풀면 3/16회와 4/16회다. 질문이 필요한 대화 8회에서 모두 임의로 사본을 만들어 자동 저장으로 확대하지 않는다.

식당·열람실 실습판 〔별도 보관 · `output/aim-0.23/OMNIS_목표탐색_Windows-x64.zip`〕 · [실습 안내](docs/implementation/AIM.md) · [옴니스 코드](src/stdlib/aim/목표.omni)

식당에 한 명이 오든 여덟 명이 오든 일행당 500원만 받으려면 어느 칸을 고쳐야 할까? 예시 결과와 맞는 후보를 확인하고 사본을 따로 만드는 선택 기능을 추가했다. 공개 예시 일치만으로 모든 입력의 동작을 보장하지 않는다.

**어느 수정안이 부탁한 동작을 만들까? · 2-3-1-146**

수정안 비교 체험 〔별도 보관 · `output/route-0.23/OMNIS_수정안비교.html`〕 · Windows 실습판 〔별도 보관 · `output/route-0.23/OMNIS_수정안비교_Windows-x64.zip`〕 · 옴니스 원문 〔별도 보관 · `output/route-0.23/갈림.omni`〕 · [사용법과 한계](docs/implementation/ALTERNATIVES.md)

같은 500원을 입력해도 사람 수만큼 곱하는 요금과 일행당 한 번만 받는 요금은 8명일 때 달라진다. 새 옴니스 함수는 원본과 여러 수정안을 구별할 수 있는 입력을 찾는다. 세 개발 예제와 13개 사본을 직접 비교할 수 있다.

AI 편집 실험 〔별도 보관 · `output/route-0.23/OMNIS_경로실험.html`〕 · 실패를 포함한 비용 〔별도 보관 · `output/route-0.23/비용표.md`〕 · [판정과 정정 내역](docs/implementation/AI-EDIT-146.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/route-0.23/verification.json`〕

위치 미지정은 기존 목록과 문장별 실행 경로를 덧붙인 목록 모두 0/16회 완료했다. 성공당 비용은 양쪽 모두 산출 불가다. 경로 표시를 기본값으로 채택하지 않았다. 수정안 비교 기능은 별도로 검증했으며 모델 실험의 두 방식 모두 사용하지 않았다.

**AI가 수정할 위치를 알아서 찾았을까? · 2-3-1-145**

요청별 결과 화면 〔별도 보관 · `output/echo-0.23/OMNIS_요청다시보기.html`〕 · 실패를 포함한 비용 〔별도 보관 · `output/echo-0.23/비용표.md`〕 · [실험과 판정](docs/implementation/AI-EDIT-145.md) · [개발 계획과 다음 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/echo-0.23/verification.json`〕

위치를 알려 주지 않은 변경은 기존 방식과 요청을 다시 보여 준 방식 모두 0/16회 완료했다. 성공당 비용은 산출 불가다. 위치 지정은 1/4회와 2/4회로 따로 집계했다. 요청 재표시는 선택 기능으로 남겼다.

실행 경로 보기 〔별도 보관 · `output/echo-0.23/OMNIS_실행경로.html`〕 · Windows 실습판 〔별도 보관 · `output/echo-0.23/OMNIS_실행경로_Windows-x64.zip`〕 · 원문 빌드 자료 〔별도 보관 · `output/echo-0.23/OMNIS_원문빌드.zip`〕 · [사용법과 반례](docs/implementation/TRACE-EXAMPLES.md)

새 실행기는 예시를 넣었을 때 어느 문장에서 고정값을 읽었는지 보여 준다. 예시가 같은 두 값도 서로 다른 결과를 낼 수 있어 후보를 자동으로 지우지 않는다. AI 편집 완료율에 미치는 영향은 아직 측정하지 않았다.

**AI가 부탁한 곳을 정확히 고쳤을까? · 2-3-1-144**

실제 요청별 비교 〔별도 보관 · `output/side-0.23/OMNIS_미리보기실험.html`〕 · [실험과 비용](docs/implementation/AI-EDIT-144.md) · [개발 계획과 다음 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/side-0.23/verification.json`〕

위치 미지정 요청에서 기존 표시와 기능별 표시 모두 0/16회 정확히 완료했다. 성공당 비용은 양쪽 모두 산출 불가다. 요청별 화면에서 바뀐 곳과 유지할 곳, 질문 내용, 실패·재시도 비용을 대조할 수 있다.

기능별 비교 화면 〔별도 보관 · `output/side-0.23/OMNIS_기능별비교.html`〕 · Windows 실습판 〔별도 보관 · `output/side-0.23/OMNIS_기능별비교_Windows-x64.zip`〕 · [사용법](docs/implementation/GROUP-EXAMPLES.md) · [모으기.omni](src/stdlib/groups/모으기.omni) · 원문 빌드 〔별도 보관 · `output/side-0.23/OMNIS_원문빌드.zip`〕

`group-examples`는 기능마다 입력과 수정 전후의 결과를 나란히 보여 준다. 전시 요금 실습의 사본 02와 03은 관람객 1명일 때 같은 금액이 나온다. 0명일 때도 맞는지 비교해 볼 수 있다.

**긴 글에서 한 구간만 바꾸기 · 3-4-4-2**

Windows 실습판 〔별도 보관 · `output/stream-0.23/OMNIS_긴글편집_Windows-x64.zip`〕 · [사용법과 검사 결과](docs/implementation/STREAM-EDIT.md) · [옴니스 원문](src/stream/글자편집.omni) · 원문 빌드 〔별도 보관 · `output/stream-0.23/OMNIS_원문빌드.zip`〕 · 재검증 묶음 〔별도 보관 · `output/stream-0.23/OMNIS_긴글재검증.zip`〕 · 검증표 〔별도 보관 · `output/stream-0.23/verification.json`〕

`봄👩🏽‍💻날`의 가운데 한 글자를 바꿔 `봄꽃날` 사본을 만든다. 긴 파일도 512바이트 단위로 읽는다. 미리보기의 원본과 변경 조건이 그대로일 때만 새 이름으로 저장하고 사본을 다시 대조한다. 한글 10만 자를 포함한 사본 125건 〔별도 보관 · `output/stream-0.23/edits.json`〕과 저장을 거절한 89건 〔별도 보관 · `output/stream-0.23/guards.json`〕을 검증했다.

[AI 편집 목표와 다음 합격 기준](docs/implementation/AI-EDIT-REVIEW.md)은 사용자가 위치를 알려 주지 않았을 때의 정확한 변경 완료율을 우선한다. 이번 143차 비용 재검산 〔별도 보관 · `output/stream-0.23/recount.json`〕은 기존 결과를 확인한 작업이다. 파일 편집 검사는 AI 과제 수에 포함하지 않는다.

**한글과 이모지를 한 글자씩 읽기 · 3-4-4-1**

한 글자의 안쪽 〔별도 보관 · `output/text16-0.23/OMNIS_한글자의안쪽.html`〕 · Windows 실습판 〔별도 보관 · `output/text16-0.23/OMNIS_한글자_Windows-x64.zip`〕 · [사용법과 시험 결과](docs/implementation/TEXT16.md) · [옴니스 원문](src/stdlib/text16/문자.omni) · 원문과 재검증 묶음 〔별도 보관 · `output/text16-0.23/OMNIS_문자재검증.zip`〕 · 검증표 〔별도 보관 · `output/text16-0.23/verification.json`〕

`문자::길이("봄👩🏽‍💻날")`은 3이다. 가운데 한 글자를 ‘꽃’으로 바꾸면 ‘봄꽃날’이 된다. [한글 이름표](src/stdlib/text16/이름표.omni)와 [영어 이름표](src/stdlib/text16/nameplate.omni)는 같은 표준 라이브러리에 연결된다. [Unicode 16 공식 시험](https://www.unicode.org/Public/16.0.0/ucd/auxiliary/GraphemeBreakTest.txt) 1,093개의 모든 경계와 분리한 글자들의 바이트 복원을 확인했다.

긴 파일의 글자 수 집계는 별도 옴니스 프로그램에서 512바이트씩 진행한다. 한글 10만 자로 확인했다. 한 번에 모든 글자를 편집하는 일반 호출에는 실행기의 계산 한도가 남아 있다.

**거절된 값과 이유 확인하기 · 2-3-1-143**

요청별 결과 화면 〔별도 보관 · `output/diagnostics-0.23/OMNIS_거절이유.html`〕 · Windows 실습판 〔별도 보관 · `output/diagnostics-0.23/OMNIS_오류확인_Windows-x64.zip`〕 · [진단 사용법](docs/implementation/DIAGNOSTICS.md) · 원문 빌드 묶음 〔별도 보관 · `output/diagnostics-0.23/OMNIS_원문빌드.zip`〕 · [비용과 오답](docs/implementation/AI-EDIT-143.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/diagnostics-0.23/verification.json`〕

`diagnose`로 원문이나 패키지를 실행 전에 검사한다. `diagnose-value`는 여러 값을 바꾸다가 오류가 났을 때 항목과 입력 칸을 알려 준다. 확인표와 실제 적용 절차는 기존과 같다.

🔴T3 [AI 생성] 위치를 알려 주지 않은 새 합성 요청 8개를 두 번씩 실행한 결과 오류 코드만 전달하거나 이유까지 전달해도 양쪽 모두 0/16회였다. 성공당 비용은 산출 불가다. 위치를 지정했을 때만 2/4회에서 3/4회로 늘어 상세 설명은 선택 기능으로 유지한다.

**같은 값의 역할을 따라가기 · 2-3-1-142**

역할 지도 〔별도 보관 · `output/roles-0.23/OMNIS_역할지도.html`〕 · Windows 실행판 〔별도 보관 · `output/roles-0.23/OMNIS_값의역할_Windows-x64.zip`〕 · [전시 요금 실습](docs/implementation/VALUE-ROLES.md) · 원문 빌드 묶음 〔별도 보관 · `output/roles-0.23/OMNIS_원문빌드.zip`〕 · 요청별 실험 화면 〔별도 보관 · `output/roles-0.23/OMNIS_값의역할.html`〕 · [비용과 오답](docs/implementation/AI-EDIT-142.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/roles-0.23/verification.json`〕

`value-roles`는 같은 0도 조건식, 반환, 인자 등 코드에서 놓인 자리와 호출 관계를 구별해 보여 준다. 역할 지도에서 전시 요금 예시를 열거나 자신의 조회표를 읽을 수 있다. 실습판은 대표 출력이 같은 두 사본을 0명·1명·8명 입력으로 검증한다.

위치를 알려 주지 않은 새 합성 과제에서 기존 목록은 0/16회, 역할 표시는 2/16회 정확히 끝냈다. 역할 표시의 실패 포함 완료당 비용은 입력 42,770.5토큰, 출력 926토큰, 도구 32회와 162.11초였다. 두 회차 모두 성공한 요청은 없어 AI 편집의 기본 목록은 유지한다.

**여러 입력으로 변경 검증하기 · 2-3-1-141**

Windows 실행판 〔별도 보관 · `output/examples-0.23/OMNIS_입력예시_Windows-x64.zip`〕 · [좌석 안내 실습](docs/implementation/PUBLIC-EXAMPLES.md) · 원문 빌드 묶음 〔별도 보관 · `output/examples-0.23/OMNIS_원문빌드.zip`〕 · 요청별 결과 화면 〔별도 보관 · `output/examples-0.23/OMNIS_입력예시.html`〕 · [비용과 오답](docs/implementation/AI-EDIT-141.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/examples-0.23/verification.json`〕

주말에 좌석이 남은 경우에만 안내 문구를 바꾸는 예제다. 공개 입력 여섯 개를 저장해 두고 두 판본을 대조한다. 여러 입력에서 같은 기능이 바뀌면 한 번만 센다. 개수는 맞지만 평일을 고친 오답까지 직접 확인할 수 있다.

위치를 알려 주지 않은 합성 변경 요청에서는 기능 수가 다를 때 안내한 쪽과 확정을 막은 쪽 모두 0/16회 정확하게 끝냈다. 완료당 비용은 양쪽 모두 산출 불가다. 실패 비용과 대표 출력만 맞았던 사례를 결과 화면에 남겼다.

**두 판본에서 바뀐 기능 확인하기 · 2-3-1-140**

Windows 실행판 〔별도 보관 · `output/compare-0.23/OMNIS_바뀐기능_Windows-x64.zip`〕 · [사용법과 예제](docs/implementation/COMPARE-REVISIONS.md) · 원문 빌드 묶음 〔별도 보관 · `output/compare-0.23/OMNIS_원문빌드.zip`〕 · 실험 결과 화면 〔별도 보관 · `output/compare-0.23/OMNIS_변경전후.html`〕 · [비용과 오답](docs/implementation/AI-EDIT-140.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/compare-0.23/verification.json`〕

`compare-revisions`로 같은 정규 패키지의 두 판본을 대조한다. 실행판의 ‘바뀐기능’ 예제에서 오후반만 마감할 때 오전반까지 달라졌는지 확인할 수 있다. 이전 실행 파일과 캐시 없이 두 세대를 재조립해 배포본과 일치하는지 확인했다.

새 합성 과제에서 위치를 직접 찾아 수정한 결과는 미리보기를 요청할 때와 자동 표시할 때 모두 3/16회였다. 두 방식에서 각각 4회씩 두 기능을 바꿔 잘못 확정했다. ‘한 기능만 변경’ 조건으로 사후 검사한 결과를 따로 기록하고 자동 표시를 기본값으로 채택하지 않았다.

**AI가 위치를 직접 찾은 결과와 판본 확인 · 2-3-1-139**

요청별 실험 화면 〔별도 보관 · `output/lookup-first-0.23/OMNIS_조회와수정.html`〕 · [결과와 비용](docs/implementation/AI-EDIT-139.md) · [다음 실험 계획](docs/implementation/AI-EDIT-REVIEW.md) · Windows 실행판 〔별도 보관 · `output/lookup-first-0.23/OMNIS_판본빌드_Windows-x64.zip`〕 · [판본 빌드 예제](docs/implementation/REVISION-BUILD.md) · 검증표 〔별도 보관 · `output/lookup-first-0.23/verification.json`〕

수정할 위치를 주지 않은 합성 요청 8개를 각 두 번씩 시험했다. 처음부터 수정 선택지를 보여 주면 5/16회, 목록을 보고 나서 보여 주면 7/16회 정확히 끝냈다. 실패 포함 완료당 시간은 26.09초와 15.29초였다. 잘못 저장한 임시 사본도 3개에서 6개로 늘었다. 후보를 기본값으로 올리지 않았다.

실행판에는 단독 정규 패키지의 판본을 고정해 빌드하고 파일 전체를 대조하는 명령을 추가했다. 이 기능은 사본과 실행 파일의 일치를 확인한다. 변경 대상이 사용자 의도와 맞는지는 별도로 확인한다.

**글자·판정·정수를 한 곳씩 편집하기 · 2-3-1-138**

한 칸 바꾸기 실행판 〔별도 보관 · `output/scalar-0.23/OMNIS_값편집_Windows-x64.zip`〕 · [사용법과 예제](docs/implementation/SCALAR-EDIT.md) · 요청별 실험 화면 〔별도 보관 · `output/scalar-0.23/OMNIS_값과사용처.html`〕 · [검토 보고서](docs/implementation/AI-EDIT-138.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/scalar-0.23/verification.json`〕

같은 문장 안에서 중복된 값도 구분한다. 새 실행기는 사용처를 조회하고 검토한 값만 사본에 반영한 뒤 정규 패키지 전체를 다시 대조한다. 두 세대에서 제작한 실행 파일이 일치했다.

위치를 알려 주지 않은 글자·판정 변경에서 정확한 완료는 간결한 목록 2/16회, 사용처 포함 6/16회였다. 실패를 포함한 완료당 시간은 57.25초와 19.64초였다. 사용자가 변경 대상을 골라야 하는 경우 두 방식 모두 임시 사본을 8/8회 잘못 바꿨다. 자동 적용하지 않는다. 조회 전 편집을 막고 원래 동작과 대조하는 검토 경로는 개발 시험을 거쳤다. 해당 경로의 실제 모델 성적은 아직 없다.

**처음 보는 코드의 AI 편집 · 2-3-1-137**

요청별 결과와 비용 〔별도 보관 · `output/binding-0.23/OMNIS_항목검증.html`〕 · [상세 검토](docs/implementation/AI-EDIT-137.md) · [현재 목표와 다음 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/binding-0.23/verification.json`〕

위치를 알려 주지 않은 8개 요청을 두 번씩 시험했다. 금액이 가리키는 대상을 구분한 결과 정확한 완료는 4/16회에서 15/16회로 늘었다. 실패 비용까지 포함해 성공 한 건당 입력은 5,418 → 1,058.73토큰, 출력은 209.75 → 57.93토큰, 도구 호출은 9.75 → 2.33회, 시간은 24.88 → 6.81초였다. 총시간은 99.54초에서 102.18초로 늘었다. 8개 중 6개가 새로 지원한 ‘원짜리’ 표현이다. 합성 과제와 로컬 모델 하나에서 얻은 결과라 이 기능은 원화 항목 검토용으로 한정한다.

[한영 혼용 원문 찾기 예제](examples/values/원문찾기.omni) · 원문 찾기 실행판 〔별도 보관 · `output/binding-0.23/OMNIS_글자구간_Windows-x64.zip`〕 · 항목 대조 연습판 〔별도 보관 · `output/binding-0.23/OMNIS_항목대조_Windows-x64.zip`〕 · 실측 비용 검산 〔별도 보관 · `output/binding-0.23/OMNIS_편집실측_Windows-x64.zip`〕

**처음 보는 코드의 AI 편집 · 2-3-1-136**

요청별 결과와 비용 〔별도 보관 · `output/draft-0.23/OMNIS_정확한변경.html`〕 · [상세 검토](docs/implementation/AI-EDIT-136.md) · [현재 목표와 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/draft-0.23/verification.json`〕

사용자가 위치를 말하지 않은 12개 요청을 두 번씩 시험했다. 직접 조회에 검토안을 추가했을 때 정확한 완료는 13/24회에서 15/24회로 늘었다. 실패를 포함한 완료 한 건당 입력은 2,856.31 → 2,066.00토큰, 출력은 82.85 → 72.47토큰, 도구 호출은 4.85 → 3.80회, 경과 시간은 11.62 → 9.44초였다. 별도로 계산 경로까지 새로 구성한 4개 요청은 3/8회와 4/8회다. 로컬 모델 한 개의 합성 금액 과제 결과여서 선택 기능으로 유지한다. 질문 필요 집단에서 중단된 호출 한 건의 토큰은 확인 불가다.

읽기 전용 검토안 연습판 〔별도 보관 · `output/draft-0.23/OMNIS_검토안_Windows-x64.zip`〕 · 실패 비용 검산 도구 〔별도 보관 · `output/draft-0.23/OMNIS_편집실측_Windows-x64.zip`〕 · 누락을 구분한 집계 〔별도 보관 · `output/draft-0.23/costs.json`〕

**처음 보는 코드의 AI 편집 · 2-3-1-135**

요청별 결과와 비용 〔별도 보관 · `output/amount-0.23/OMNIS_정확한변경.html`〕 · [실험과 판단](docs/implementation/AI-EDIT-135.md) · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/amount-0.23/verification.json`〕

위치 미지정 변경은 두 방식 모두 9/24회 성공했다. 실패까지 포함한 완료당 비용은 입력 3,780.11토큰, 출력 100.33토큰, 도구 6.56회였다. 기존 검사 19.78초, 원문 금액 대조 추가 19.91초다. 사용자 전제와 실제 금액이 다른 별도 과제의 오저장은 7/32회에서 0/32회로 줄었다. 이번 시험은 원화 정수 금액 하나를 변경하는 합성 요청에 한정된다.

한 곳 제안 연습판 〔별도 보관 · `output/amount-0.23/OMNIS_한곳제안_Windows-x64.zip`〕 · 금액 대조 연습판 〔별도 보관 · `output/amount-0.23/OMNIS_요청금액_Windows-x64.zip`〕 · 비용과 저장 제안 재검산 〔별도 보관 · `output/amount-0.23/OMNIS_편집실측_Windows-x64.zip`〕

**처음 보는 코드의 AI 편집 · 2-3-1-134**

요청별 결과와 실패 비용 〔별도 보관 · `output/retry-0.23/OMNIS_정확한변경.html`〕 · [실험과 판단](docs/implementation/AI-EDIT-134.md) · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/retry-0.23/verification.json`〕

위치를 알려 주지 않은 변경은 12개 요청을 각각 두 번 시험해 두 방식 모두 11/24회 정확히 완료했다. 실패를 포함한 완료 한 건당 모델 입력 2,459.36토큰, 출력 80.91토큰, 도구 4.73회, 기존 15.28초와 재안내 15.57초가 들었다. 이 집단에서는 현재 값을 다시 알려 줄 기회가 없었다. 사용자 조건과 실제 값이 다른데도 저장한 별도 보류 사례가 있어 자동 편집 기본값은 유지했다.

조회값 선택 연습판 〔별도 보관 · `output/retry-0.23/OMNIS_조회값선택_Windows-x64.zip`〕 · 실측 재계산 꾸러미 〔별도 보관 · `output/retry-0.23/OMNIS_편집실측_Windows-x64.zip`〕

**처음 보는 코드의 AI 편집 · 2-3-1-133**

요청별 결과 보기 〔별도 보관 · `output/consent-0.23/OMNIS_정확한변경.html`〕 · [실험과 판단](docs/implementation/AI-EDIT-133.md) · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/consent-0.23/verification.json`〕

동의 여부에 따라 두 금액이 달라지는 프로그램으로 변경 조건을 검사했다. 미지정 변경은 이름 대조만 쓸 때 16/24회, 조건 확인 추가 시 14/24회 정확히 완료했다. 실패 포함 완료당 시간은 13.70초와 14.19초다. 별도 보류 과제의 잘못된 저장은 12/32회에서 4/32회로 줄었지만 정상 변경도 막아 자동 편집 기본값은 유지했다.

**직접 실행** · 모델 없이 두 요청 비교하기 〔별도 보관 · `output/consent-0.23/OMNIS_조건구분_Windows-x64.zip`〕 · 옴니스만으로 문장 단서 찾기 〔별도 보관 · `output/consent-0.23/OMNIS_문장단서_Windows-x64.zip`〕 · 실험 비용 검산하기 〔별도 보관 · `output/consent-0.23/OMNIS_편집실측_Windows-x64.zip`〕

**이전 AI 편집 비교 · 2-3-1-132**

요청별 결과와 동명 함수 비교 〔별도 보관 · `output/spaced-0.23/OMNIS_정확한변경.html`〕 · [개발 계획과 다음 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [시험과 한계](docs/implementation/AI-EDIT-132.md) · Windows x64 검산판 〔별도 보관 · `output/spaced-0.23/OMNIS_편집실측_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/spaced-0.23/verification.json`〕

위치를 주지 않은 변경 요청 12개를 두 번씩 시험했다. 띄어 쓴 기능 이름도 확인하니 정확한 완료가 5/24회에서 19/24회로 늘었다. 전체 입력과 출력은 늘었지만 실패를 포함한 완료당 시간은 23.85초에서 11.05초로 줄었다. 별도 검사에서 아직 바꾸면 안 되는 요청을 잘못 저장한 횟수도 1/32회에서 3/32회로 늘었다. 자동 편집 기본값은 유지한다.

**이전 AI 편집 비교 · 2-3-1-131**

사용자 요청마다 결과 보기 〔별도 보관 · `output/approval-0.23/OMNIS_정확한변경.html`〕 · [실험 결과](docs/implementation/AI-EDIT-131.md) · [개발 계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · Windows x64 검산판 〔별도 보관 · `output/approval-0.23/OMNIS_편집실측_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/approval-0.23/verification.json`〕

사용자가 위치를 지정하지 않은 변경 12건을 두 번씩 시도했다. 기존 방식과 조건 확인 방식 모두 15/24회 정확히 끝냈고, 실패 포함 완료당 13.51초와 13.50초를 썼다. 별도 집계한 미정 요청에서 잘못 저장한 횟수는 12/32회에서 3/32회로 줄었다. 기존 기본값을 유지한다. [옴니스 계산 원문](src/tools/편집실측.omni)으로 실제 입력과 출력 토큰, 도구 호출, 실패 시간과 완료당 비용을 다시 계산했다.

**큰 목록에서 한 자리만 고치기 · 10-2-2-21**

메모리 비교 〔별도 보관 · `output/pages-0.23/OMNIS_목록판본.html`〕 · Windows x64 실습판 〔별도 보관 · `output/pages-0.23/OMNIS_목록판본_Windows-x64.zip`〕 · 원문 빌드 〔별도 보관 · `output/pages-0.23/OMNIS_원문빌드.zip`〕 · [구현과 한계](docs/implementation/PAGES.md) · 검증표 〔별도 보관 · `output/pages-0.23/verification.json`〕

[목록판본 예제](src/pages/목록판본.omni)에서 정수 5만 개의 끝을 256번 바꾸고 전부 보관할 때 최대 물리 메모리 중앙값이 69.50 MiB에서 20.57 MiB로 줄었다. 한 번만 고치는 경우에는 1.81ms 더 걸렸다. 이전 판이 메모리 부족으로 멈춘 800회 변경은 새 판에서 6회 모두 성공했다.

**정수 목록과 긴 원문 · 10-2-2-20**

입력별 메모리 비교 〔별도 보관 · `output/dense-0.23/OMNIS_큰목록.html`〕 · Windows x64 실습판 〔별도 보관 · `output/dense-0.23/OMNIS_큰목록_Windows-x64.zip`〕 · 원문 빌드 〔별도 보관 · `output/dense-0.23/OMNIS_원문빌드.zip`〕 · [구현과 한계](docs/implementation/DENSE.md) · 검증표 〔별도 보관 · `output/dense-0.23/verification.json`〕

이전 판에서 번역이 멈추던 982,856바이트 글자를 원문에서 번역하고 실행했다. 524,288바이트 글자에서는 두 판의 보드 파일이 일치했고 최대 물리 메모리의 중앙값은 100.76 MiB에서 26.41 MiB로 줄었다. 정수 5만 개 예제의 시간은 약 2밀리초 늘었다. [목록 예제](src/dense/목록예제.omni)는 한 목록에 서로 다른 수를 추가했을 때 원본과 사본을 함께 보여 준다. AI 편집 128회 재생 〔별도 보관 · `output/dense-0.23/editor.json`〕에서도 직전 판의 판정과 비용을 유지했다.

**AI 편집 · 위치를 알려 주지 않은 변경부터 평가하기**

[개발 목표와 다음 실험 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 요청마다 들어간 비용 보기 〔별도 보관 · `output/verified-0.23/OMNIS_성공당비용.html`〕 · 실패 비용과 성공당 비용 대조 〔별도 보관 · `output/rom-0.23/paired.json`〕

124번의 미지정 변경 12개를 두 번씩 시험한 결과는 기존 17/24회와 조건 선행 검사 16/24회다. 실패까지 포함해 완료당 11.75초와 11.47초였다. 후보는 6번 요청을 두 번 다 잘못 보류해 그 요청에서만 16.38초를 덜 썼다. 전체 절감 시간은 16.28초다. 기존 기본값을 유지했다. 새 실행기에서 128회 재생 〔별도 보관 · `output/rom-0.23/editor.json`〕한 결과는 새 시험 성적에 더하지 않았다.

**시험 보드 · 한글과 기호를 담은 여덟 칸 · 10-2-2-19**

바이트 한 칸씩 읽기 〔별도 보관 · `output/rom-0.23/OMNIS_글자읽기.html`〕 · Windows x64 실습판 〔별도 보관 · `output/rom-0.23/OMNIS_글자읽기_Windows-x64.zip`〕 · 원문 빌드 〔별도 보관 · `output/rom-0.23/OMNIS_원문빌드.zip`〕 · [구현과 한계](docs/implementation/ROM.md) · 검증표 〔별도 보관 · `output/rom-0.23/verification.json`〕

[글자 예제](src/rom/글자예제.omni)에서 “A가🪐”는 8바이트다. 글자를 읽기 전용으로 한 번 담아 두고 길이와 위치를 확인한다. ‘가’ 256자를 반환할 때 실행 명령 수가 1,177개에서 27개로 줄었고 빈 글자는 25개에서 27개로 늘었다. 실물 기기 속도는 측정하지 않았다.

**시험 보드 · 0도와 측정값 없음 구분하기 · 10-2-2-18**

네 가지 상태 선택하기 〔별도 보관 · `output/states-0.23/OMNIS_네가지상태.html`〕 · Windows x64 실습판 〔별도 보관 · `output/states-0.23/OMNIS_네가지상태_Windows-x64.zip`〕 · 원문 빌드 〔별도 보관 · `output/states-0.23/OMNIS_원문빌드.zip`〕 · [구현과 한계](docs/implementation/STATES.md) · 검증표 〔별도 보관 · `output/states-0.23/verification.json`〕

일반 실행기에서 구분하던 실제 값 0, 값 없음, 미확인, 조회 실패를 시험 보드용 기계어에서도 구분한다. [센서](src/states/센서.omni)와 [연락처](examples/values/연락처.omni)를 포함한 96건을 일반 실행, 중간 코드, 자체 시험 보드와 독립 모사기에서 대조했다. 실물 기기에서는 아직 시험하지 않았다.

**AI 편집 · 실패를 포함해 한 건에 쓴 비용 보기**

요청별 비용 직접 비교 〔별도 보관 · `output/verified-0.23/OMNIS_성공당비용.html`〕 · [목표와 다음 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [검수 보고서](docs/implementation/VERIFIED.md)

위치를 직접 찾아 바꾼 12개 요청을 두 번씩 시험했다. 기존 방식은 17/24회 성공에 완료당 11.75초, 조건 선행 검사는 16/24회에 11.47초였다. 실패 시간도 포함한다. 새 실행기에서 124번 실험의 응답을 다시 적용해 판정이 유지되는지 확인했다. 새로 모델을 부른 횟수는 0회다.

**옴니스 원문 조립과 구성 검사 · 10-2-2-17**

Windows x64 실습판 〔별도 보관 · `output/verified-0.23/OMNIS_구성검사_Windows-x64.zip`〕 · 원문 빌드 묶음 〔별도 보관 · `output/verified-0.23/OMNIS_원문빌드.zip`〕 · [재조립 절차](build-verified.ps1) · 검증표 〔별도 보관 · `output/verified-0.23/verification.json`〕

옴니스가 원문 열 개를 조립한다. 두 세대의 결과 35개를 대조했고, 실행 전에 내장 부품 9개의 길이와 내용 지문을 확인한다. 실습판에서 `omnis doctor`로 검사 결과를 볼 수 있다. 초기 번역기와 일부 실행 환경은 여전히 C에 의존한다.

**옴니스 다시 만들기 · 10-2-2-16**

같은 비트를 두 방식으로 읽기 〔별도 보관 · `output/current-0.23/OMNIS_같은비트.html`〕 · Windows x64 실행 실습판 〔별도 보관 · `output/current-0.23/OMNIS_정수변환_Windows-x64.zip`〕 · 원문 빌드 묶음 〔별도 보관 · `output/current-0.23/OMNIS_원문빌드.zip`〕 · [구현과 한계](docs/implementation/CURRENT.md) · 검증표 〔별도 보관 · `output/current-0.23/verification.json`〕

이전 옴니스 실행 파일과 중간 결과가 없어도 원문에서 다시 만들 수 있다. Windows x64에서 PowerShell 7과 Zig 0.17.0으로 [새 빌드 절차](build-current.ps1)를 실행했다. 첫 실행기가 다음 판을 조립한 뒤 실행 파일을 포함한 20개 결과가 같은지 확인한다. 초기 도구와 기계어 출력 등 일부는 아직 C에 의존한다.

[정수 변환](src/targets/current/정수변환.omni)은 비트열과 배열에서 부호를 복원하고 변환 전 범위 검사 명령을 선택한다. 예를 들어 11111111은 부호가 있으면 −1이고 없으면 255다. 표시 화면에서 너비를 바꾸며 직접 확인할 수 있다.

**AI 편집 · 사용자가 위치를 알려 주지 않은 변경 · 2-3-1-124**

요청별 결과 16쌍 펼쳐 보기 〔별도 보관 · `output/condition-0.23/OMNIS_변경시점.html`〕 · [실패를 포함한 비용](docs/implementation/AI-EDIT-124.md) · [현재 목표와 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 조건 확인 실습판 〔별도 보관 · `output/condition-0.23/OMNIS_변경시점_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/condition-0.23/verification.json`〕

처음 보는 코드에서 위치를 스스로 찾아 정확히 바꾼 횟수는 기존 17/24회, 조건 선행 검사 16/24회다. 실패 포함 완료 한 건당 11.75초와 11.47초가 들었다. 기다려야 할 요청에서 잘못 저장한 횟수는 18/32회에서 3/32회로 줄었다. ‘이미 정해졌어’를 잘못 막아 명확한 변경을 한 번 더 놓쳤으므로 기본값은 유지한다. 시험 후 만든 읽기 전용 개발판은 이 표현과 승인 대기를 구분한다.

**시험 보드 · 성공한 0과 실패를 구분해 전달하기 · 10-2-2-15**

네 가지 실행 결과 펼쳐 보기 〔별도 보관 · `output/frames-0.23/OMNIS_함수호출.html`〕 · Windows x64 실습판 〔별도 보관 · `output/frames-0.23/OMNIS_함수호출_Windows-x64.zip`〕 · [동작과 한계](docs/implementation/FRAMES.md) · 검증표 〔별도 보관 · `output/frames-0.23/verification.json`〕

옴니스로 함수가 쓸 공간과 값을 전달할 순서를 계산한다. 0에서 0을 빼면 성공한 0이 전달되고, 부호 없는 8비트에서 1에서 2를 빼면 범위 오류가 전달된다. 입력 이름의 순서가 바뀌거나 다른 함수를 거쳐도 값과 성공 여부를 함께 확인한다.

**AI 편집 · 지금 변경해도 되는지 먼저 확인하기 · 2-3-1-123**

새 과제 20개 펼쳐 보기 〔별도 보관 · `output/repeat-0.23/OMNIS_변경조건.html`〕 · 읽기 전용 실습판 〔별도 보관 · `output/repeat-0.23/OMNIS_변경조건_Windows-x64.zip`〕 · [완료율과 실패 비용](docs/implementation/AI-EDIT-123.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/repeat-0.23/verification.json`〕

수정할 곳을 직접 찾아 정확히 끝낸 횟수는 기존 12/24회, 후보를 다시 보여 주면 15/24회였다. 실패 포함 성공당 시간은 10.55초와 9.46초였다. 조건이 미정인 요청 1건에서 두 방식 모두 두 번씩 잘못 저장해 기본값은 유지한다. 보완판은 이 경우 모델을 부르기 전에 되묻는다. 실습판의 `조건확인.cmd`로 문장을 넣어 볼 수 있다. 이 보완은 모델의 실험 성적에 포함하지 않았다.

**시험 보드 · 255에 1을 더하는 네 가지 결과 · 10-2-2-14**

자릿수와 결과 바꿔 보기 〔별도 보관 · `output/widths-0.23/OMNIS_고정폭.html`〕 · Windows x64 실습판 〔별도 보관 · `output/widths-0.23/OMNIS_고정폭_Windows-x64.zip`〕 · [원리와 비용](docs/implementation/WIDTHS.md) · 검증표 〔별도 보관 · `output/widths-0.23/verification.json`〕

부호 없는 8비트에서 255에 1을 더하면 기본 설정은 범위 오류를 돌려준다. 포화는 255, 순환은 0, 일반 정수는 256이다. 옴니스로 1~64비트의 산술과 결과 처리 명령을 선택한다. 독립 모사기로 23,040회 검사하고 잘못 바꾼 규칙 5개를 파일 출력 전에 차단했다.

**AI 편집 · 원문을 읽은 뒤 수정 후보 다시 보기 · 2-3-1-122**

122번 요청별 비교 〔별도 보관 · `output/recall-0.23/OMNIS_후보재확인.html`〕 · [비용과 실패 사례](docs/implementation/AI-EDIT-122.md) · [개발 계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/recall-0.23/verification.json`〕

위치를 지정하지 않은 새 요청 12건을 두 번씩 시험했다. 정확히 끝낸 변경은 기존 18/24회, 원문 뒤에 기존 후보·현재 값·연결된 공개 함수를 덧붙이면 21/24회였다. 전체 입력은 928토큰 늘었다. 실패 포함 성공당 시간은 10.80초와 10.16초였다. 추가 성공 3회가 모두 두 번째 회차에 나와 전체 기본값은 유지한다.

**시험 보드 · 정수 계산과 비교에 쓸 명령을 옴니스가 선택한다 · 10-2-2-13**

연산별 예제 176개 〔별도 보관 · `output/arithmetic-0.23/OMNIS_정수연산.html`〕 · Windows x64 실습판 〔별도 보관 · `output/arithmetic-0.23/OMNIS_정수연산_Windows-x64.zip`〕 · [원리와 한계](docs/implementation/ARITHMETIC.md) · 검증표 〔별도 보관 · `output/arithmetic-0.23/verification.json`〕

더하기·빼기·곱하기·나머지와 비교에 필요한 명령을 옴니스가 정한다. 이전 실행기의 명령과 대조하고 독립 모사기에서 9,552회 결과와 오류를 확인했다. 잘못 바꾼 규칙 네 가지를 모두 파일 출력 전에 차단했다. 실물 칩에서 측정한 결과는 없다.

**이전 AI 편집 실험 · 121번 · ‘할 때’가 들어간 문장에서 바꿀 곳을 찾기**

121번 요청별 비교 〔별도 보관 · `output/temporal-0.23/OMNIS_시점과조건.html`〕 · Windows x64 읽기 전용 실습판 〔별도 보관 · `output/temporal-0.23/OMNIS_후보근거_Windows-x64.zip`〕 · [개발 계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [비용과 실패 분석](docs/implementation/AI-EDIT-121.md) · 검증표 〔별도 보관 · `output/temporal-0.23/verification.json`〕

시간 표현을 집중해서 다룬 새 요청 12건을 두 번씩 시험했다. 위치를 스스로 찾아 정확히 끝낸 횟수는 같은 표본에서 기존 4/24회, 시점 구분 13/24회다. 실패까지 합한 성공당 시간은 21.33초와 9.61초다. 보완판에서 두 번 모두 성공한 요청은 2건이었다. 단일 모델과 합성 과제에서 나온 결과다. 전체 기본값은 유지한다.

실습판의 `근거보기.cmd`로 원문을 다시 연 뒤 모델에 보여 줄 수 있는 후보와 연결된 공개 함수를 확인할 수 있다. 이 추가 설명은 별도의 개발용 선택지다. 본시험에서 효과를 측정한 대상은 시점 구분 규칙이다.

**시험 보드 · 옴니스가 큰 정수를 만드는 명령을 선택한다 · 10-2-2-12**

숫자별로 한 단계씩 보기 〔별도 보관 · `output/constants-0.23/OMNIS_상수명령.html`〕 · Windows x64 실습판 〔별도 보관 · `output/constants-0.23/OMNIS_상수명령_Windows-x64.zip`〕 · [원리와 검증 범위](docs/implementation/CONSTANTS.md) · 검증표 〔별도 보관 · `output/constants-0.23/verification.json`〕

보드용 64비트 정수를 만들 때 더하기와 자리 이동을 어떤 순서로 쓸지 옴니스가 직접 정한다. 독립 검사기가 수를 복원한 뒤에만 명령을 출력한다. 기계어를 잘못 만드는 규칙 세 가지를 주입해 모두 출력 전에 멈추는지 확인했다.

**이전 AI 편집 실험 · 120번**

120번 요청별 결과 〔별도 보관 · `output/clauses-0.23/OMNIS_요청해석.html`〕 · Windows x64 읽기 전용 실습판 〔별도 보관 · `output/clauses-0.23/OMNIS_요청해석_Windows-x64.zip`〕 · [개발 계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [비용과 실패 분석](docs/implementation/AI-EDIT-120.md) · 검증표 〔별도 보관 · `output/clauses-0.23/verification.json`〕

새로운 위치 미지정 요청 12건을 두 번씩 시험했다. 정확히 끝낸 횟수는 기존 5/24회에서 14/24회로 늘었다. 실패까지 합한 성공당 시간은 19.82초에서 10.28초로 줄었고 전체 시간은 99.12초에서 143.92초로 늘었다. 위치를 지정한 경우에는 6/8회에서 4/8회로 줄었다. 한 모델로 합성 프로젝트의 정수 한 곳을 바꾼 결과다. 전체 기본값을 유지한다.

실습판의 `후보조회.cmd`에서 변경할 후보와 보호할 곳을 모델 없이 확인할 수 있다. 실습판에는 시험 후 시간 표현을 구분하도록 보완한 규칙이 들어 있다. 위 수치는 보완 전 본시험 결과다.

**시험 보드 · 원문에서 실행한 명령을 구간별로 확인하기 · 10-2-2-11**

명령 분포 펼쳐 보기 〔별도 보관 · `output/profile-0.23/OMNIS_명령분포.html`〕 · Windows x64 실습판 〔별도 보관 · `output/profile-0.23/OMNIS_명령분포_Windows-x64.zip`〕 · [원리와 검증 범위](docs/implementation/PROFILE.md) · 검증표 〔별도 보관 · `output/profile-0.23/verification.json`〕

`profile-rv64`로 실행 파일과 원문을 대조한 뒤 보드 모사기에서 명령 수를 센다. 연속득점 예제의 기본 설정에서는 원문 구간에서 명령 394개, 시작과 함수 준비에서 32개를 실행해 합계 426개다. 옴니스가 주소 구간을 직접 만들고 별도 검사기가 확인한다.

**이전 AI 편집 실험 · 119번**

119번 요청별 결과 〔별도 보관 · `output/separate-0.23/OMNIS_편집비교.html`〕 · [현재 목표와 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [실패 원인과 비용](docs/implementation/AI-EDIT-119.md) · 검증표 〔별도 보관 · `output/separate-0.23/verification.json`〕

새 요청 12건을 두 번씩 시험했다. 위치를 직접 찾아 올바르게 변경한 횟수는 기존 6/24회, 조회와 수정 양식을 분리했을 때 14/24회다. 실패·재시도·검증을 합친 성공당 시간은 40.85초와 11.42초다. 두 번 모두 마친 요청은 0건과 5건이었다. 위치를 지정한 4건과 질문이 필요한 4건은 별도다. 18번 되묻기에서 중단된 두 호출의 비용은 확인할 수 없다. 한 모델로 합성 프로젝트의 정수 한 곳을 바꾼 결과다. 전체 기본값과 기존 저장 규칙은 유지한다.

**시험 보드용 실행 파일을 옴니스로 작성하기 · 10-2-2-10**

Windows x64 실습판 〔별도 보관 · `output/elf-0.23/OMNIS_실행머리_Windows-x64.zip`〕 · [무엇을 옮겼나](docs/implementation/ELF.md) · 검증표 〔별도 보관 · `output/elf-0.23/verification.json`〕

옴니스가 보드용 실행 파일의 앞 120바이트를 만들고 별도 검사기가 주소와 길이, 권한과 빈 공간을 대조한다. `inspect-rv64`로 머리 부분을 읽고 `verify-rv64`로 본문을 원문과 대조할 수 있다. 실물 칩이나 운영체제에 올라간 결과는 아니다.

**이전 AI 편집 실험 · 118번**

118번 결과 펼쳐 보기 〔별도 보관 · `output/guide-0.23/OMNIS_편집안내.html`〕 · 자연어 미리보기 실험판 〔별도 보관 · `output/guide-preview-0.23/OMNIS_자연어미리보기_Windows-x64.zip`〕 · [계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [비용과 실패 분석](docs/implementation/AI-EDIT-118.md) · 검증표 〔별도 보관 · `output/guide-0.23/verification.json`〕

위치 미지정 변경은 기존 후보 안내와 반복 안내 모두 3/12건, 실패까지 포함한 성공당 시간은 49.89초와 52.90초였다. 전체 이름을 허용한 쪽은 4/12건, 35.98초였지만 이 과제들에서 전체 이름 변환은 한 번도 쓰이지 않았다. [117번](docs/implementation/AI-EDIT-117.md)과 표본이 다르다. 자연어 미리보기는 본시험 뒤 별도로 만든 읽기 전용 실험판이다. Windows x64와 Python을 사용한다. 실제 요청에는 로컬 Ollama 모델이 필요하다.

**조건에 따라 건너뛸 위치를 옴니스로 계산하기 · 10-2-2-9**

Windows x64 실습판 〔별도 보관 · `output/branches-0.23/OMNIS_조건이동_Windows-x64.zip`〕 · [원문과 검증 범위](docs/implementation/BRANCHES.md) · 검증표 〔별도 보관 · `output/branches-0.23/verification.json`〕

조건 구간의 끝을 표시하면 명령을 추가해도 실제 위치를 따라간다. 예제의 19곳에 명령을 여덟 개씩 추가한 별도 시험에서도 결과는 140이었다. 정상 배포판은 기존 보드용 기계어를 보존한다. 실물 반도체 검증이나 운영체제 부팅을 포함하지 않는다.

**필요한 계산 코드를 옴니스로 골라 배치하기 · 10-2-2-8**

프로그램에서 필요한 구간 따라가기 〔별도 보관 · `output/blocks-0.23/OMNIS_계산경로.html`〕 · Windows x64 실습판 〔별도 보관 · `output/blocks-0.23/OMNIS_계산경로_Windows-x64.zip`〕 · [원문과 검증 범위](docs/implementation/BLOCKS.md) · 검증표 〔별도 보관 · `output/blocks-0.23/verification.json`〕

정확한 수치 연산에 필요한 보조 코드를 옴니스가 고르고 각 구간의 위치를 계산한다. 연속 득점 예제에서 정수 전용 최적화를 켜면 98구간 중 46구간이 남는 이유를 볼 수 있다. 이전 판본과 같은 기계어를 생성한다. 명령 선택과 파일 작성 등에 C를 사용하는 시험 보드용 실습판이다.

**기계어의 위치와 이동 거리를 옴니스로 계산하기 · 10-2-2-7**

명령의 도착지와 실제 이동 비교 〔별도 보관 · `output/relocation-0.23/OMNIS_주소따라가기.html`〕 · Windows x64 실습판 〔별도 보관 · `output/relocation-0.23/OMNIS_주소계산_Windows-x64.zip`〕 · [원문과 검증 범위](docs/implementation/RELOCATION.md) · 검증표 〔별도 보관 · `output/relocation-0.23/verification.json`〕

함수와 문장별 명령 위치, 앞으로 가거나 뒤로 돌아가는 거리를 옴니스로 계산한다. 188개 기계어 실행 사례와 21개 확장 사례를 이전 판본과 대조했다. 이 판본은 시험 보드용이며 명령 선택과 큰 수 보조 코드의 내부 배치 등에 C를 썼다.

**프로세서 명령을 옴니스로 배치하기 · 10-2-2-6**

140점이 되기까지 426단계 따라가기 〔별도 보관 · `output/encoding-0.23/OMNIS_명령따라가기.html`〕 · Windows x64 실습판 〔별도 보관 · `output/encoding-0.23/OMNIS_기계어_Windows-x64.zip`〕 · [원문과 검증 범위](docs/implementation/ENCODING.md) · 검증표 〔별도 보관 · `output/encoding-0.23/verification.json`〕

기계어 명령 다섯 형식의 비트 배치와 입력 범위를 옴니스가 만든다. 새 실행기에서 `explain-rv64`로 원문 위치와 실제 기계 명령을 함께 읽을 수 있다. 이 판본에서는 명령 선택과 주소 계산을 C가 맡는다. 현재 시험 보드용이며 실물 프로세서와 운영체제 부팅은 검증 범위 밖이다.

**이전 비교 · 115번**

115번 결과 18건 보기 〔별도 보관 · `output/names-0.23/OMNIS_이름구분.html`〕 · [현재 계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [실험 보고서](docs/implementation/AI-EDIT-115.md) · Windows x64 실습판 〔별도 보관 · `output/names-0.23/OMNIS_이름구분_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/names-0.23/verification.json`〕

위치를 주지 않은 변경 12건에서 정확히 끝낸 건수는 6 → 10건이었다. 등록 이름과 조사를 구분한 쪽은 전체 48.55초를 더 썼고 실패까지 포함한 성공당 시간은 18.34 → 15.86초로 줄었다. 두 이름이 해당하는 경우에는 사용처를 다시 묻는다. 합성한 수량 계산 프로젝트에서 확인한 결과이며 전체 편집기의 기본값은 유지했다.

**이전 비교 · 114번**

114번 결과 18건 보기 〔별도 보관 · `output/independent-0.23/OMNIS_독립검토.html`〕 · [현재 계획과 합격 기준](docs/implementation/AI-EDIT-REVIEW.md) · [114번 실험 보고서](docs/implementation/AI-EDIT-114.md) · 이름 구분 실습판 〔별도 보관 · `output/independent-0.23/OMNIS_이름경계_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/independent-0.23/verification.json`〕

위치를 주지 않은 요청에서 정확히 끝낸 비율을 먼저 보고, 비슷하면 실패와 재시도까지 합친 성공당 비용을 비교한다. 재확인할 때 첫 답을 보여 준 쪽은 8/12건과 성공당 19.11초, 가린 쪽은 9/12건과 17.50초였다. 승패가 달랐던 12번은 가림 전에 이미 선택이 달랐다. 같은 대화에서 재확인한 7쌍은 두 방식 모두 5건을 완료했다. 전체 기본값은 유지했다.

**이전 비교 · 113번**

113번 결과 18건과 마이크 대여 실습 〔별도 보관 · `output/qualifier-0.23/OMNIS_적용범위.html`〕 · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · [113번 실험 보고서](docs/implementation/AI-EDIT-113.md) · 사본 편집 실습판 〔별도 보관 · `output/qualifier-0.23/OMNIS_적용범위_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/qualifier-0.23/verification.json`〕

‘마이크 한 대당 하루마다’와 ‘대여 일수와 관계없이 마이크 한 대당’을 구별하는 기능을 추가했다. 위치 미지정 12건에서 기존 인용은 4건, 범위 확인은 6건을 완료했다. 전체 시간은 99.35초에서 141.27초로 늘었고 실패를 포함한 성공당 시간은 24.84초에서 23.54초로 줄었다. 적용 구절을 다시 물은 6건은 모두 보류로 끝났다. 새 범위 검사는 실습판에서 선택해 쓸 수 있다. 전역 기본값은 유지했다.

**이전 비교 · 112번**

112번 결과 16건 보기 〔별도 보관 · `output/quote-0.23/OMNIS_인용검사.html`〕 · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · [112번 실험 보고서](docs/implementation/AI-EDIT-112.md) · 인용 검사 실습판 〔별도 보관 · `output/quote-0.23/OMNIS_인용검사_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/quote-0.23/verification.json`〕

수정 위치를 알려 주지 않은 새 요청 12건에서 계산 기준의 이름을 다시 고른 방식은 8건, 원문에서 수량 구절과 관계를 짚은 방식은 12건을 정확히 끝냈다. 두 방식 모두 4회 다시 물었다. 전체 시간은 136.33초에서 172.75초로 늘었고 실패를 포함한 성공 한 건당 시간은 17.04초에서 14.40초로 줄었다. 한 모델로 같은 유형의 수량 계산을 비교한 결과다. 전체 편집기의 기본값은 유지했다.

**이전 비교 · 111번**

111번 결과 16건 보기 〔별도 보관 · `output/basis-0.23/OMNIS_수량표현.html`〕 · Windows x64 실습판 〔별도 보관 · `output/basis-0.23/OMNIS_수량표현_Windows-x64.zip`〕 · 실행 방법 〔별도 보관 · `output/basis-0.23/먼저읽기.txt`〕 · [111번 실험 보고서](docs/implementation/AI-EDIT-111.md) · 검증표 〔별도 보관 · `output/basis-0.23/verification.json`〕

처음 보는 수량 계산 프로젝트에서 위치를 주지 않은 변경 12건을 비교했다. 기존 방식은 2건, 수량 표현을 더 읽은 방식은 7건을 정확히 끝냈다. 실패를 포함한 성공당 시간은 34.93초에서 18.56초로 줄었고, 전체 시간은 69.85초에서 129.95초로 늘었다. 실습판은 원본과 별도 사본을 비교하며 기존 편집기의 기본값은 유지했다.

**이전 비교 · 110번**

[현재 개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 110번 요청별 결과 〔별도 보관 · `output/retry-sample-0.23/OMNIS_편집완료.html`〕 · [실험 보고서](docs/implementation/AI-EDIT-110.md) · 검증표 〔별도 보관 · `output/retry-sample-0.23/verification.json`〕

110번 실험의 위치 미지정 변경 12건에서 두 방식 모두 같은 2건을 끝냈다. 실패까지 포함한 성공 한 건당 시간은 이름만 다시 보여 준 쪽이 35.31초, 계산 예시를 추가한 쪽이 36.34초였다. 예시가 실제로 나온 건 1건이다. 첫 선택을 맞히고도 편집기가 수량 표현을 확인하지 못한 5건은 다음 개발 과제로 분리했다.

**이전 비교 · 108번과 109번**

과제별 결과 〔별도 보관 · `output/labels-0.23/OMNIS_편집비용.html`〕 · 두 방식의 비교 기록 〔별도 보관 · `output/edit-outcomes-0.23/paired.json`〕

위치를 주지 않은 변경 요청 8건 중 두 방식이 함께 완료한 건 2건, 짧은 이름을 허용한 후보만 완료한 건 3건, 기존 방식만 완료한 건 0건, 둘 다 실패한 건 3건이다. 실제 저장과 동작·범위 검사까지 통과한 경우만 센다. 전체 기본값은 유지했다.

**연결한 문장의 메모리 검사 · 15-1-8**

[시험과 측정 방법](docs/implementation/OWNERSHIP.md) · 원자료 〔별도 보관 · `output/ownership-0.23/memory.json`〕 · 검증표 〔별도 보관 · `output/ownership-0.23/verification.json`〕

외부 패키지를 1·2·4·8개 연결해 문장을 넘기고 버리는 동작을 별도 시험판에서 검사했다. 잘못된 참조와 길이를 넣은 12건을 모두 거절했다. 여덟 개를 연결한 두 배포판의 빌드 시간 중앙값은 637.38 → 378.75ms, 최대 작업 집합 중앙값은 22.938 → 23.316MiB였다. 같은 시험 프로그램에서 만든 결과물은 바이트 단위로 같았다.

**연결한 규칙은 어떻게 다시 읽나 · 15-1-7**

Windows x64 실습판 〔별도 보관 · `output/readback-0.23/OMNIS_연결실행_Windows-x64.zip`〕 · 실행 방법 〔별도 보관 · `output/readback-0.23/먼저읽기.txt`〕 · [시간과 보존 조건](docs/implementation/READBACK.md) · 검증표 〔별도 보관 · `output/readback-0.23/verification.json`〕

한 번 실행하는 동안 외부 패키지의 낱말을 분석한 결과를 다시 쓴다. 전광판은 15개 문장을 다시 분석하지 않아도 됐다. 일반 실행 시간 중앙값은 71.59ms에서 60.09ms로 줄었고, 문서 의미 검사는 두 번 모두 수행했다. 기존 판은 그대로 제공한다.

**같은 계산을 두 번 하면? · 15-1-6**

입력 신호 직접 바꾸기 〔별도 보관 · `output/gates-0.23/OMNIS_같은계산.html`〕 · Windows x64 실습판 〔별도 보관 · `output/gates-0.23/OMNIS_같은계산_Windows-x64.zip`〕 · [규칙과 검사 결과](docs/implementation/GATES.md) · 검증표 〔별도 보관 · `output/gates-0.23/verification.json`〕

옴니스가 같은 논리식을 한 번만 계산할 조건과 한 자리 산술 연산의 연결 순서를 정한다. 새 명령 `explain-circuit`과 `explain-clock`은 선을 재사용한 원문 위치와 연산 수를 보여 준다. 세 예제 모두 회로 파일 생성 시간의 중앙값이 늘어 이전 판과 구분해 제공한다.

**회로 연결 검사 시험판 · 15-1-5**

Windows x64 실습판 〔별도 보관 · `output/wiring-0.23/OMNIS_회로추적_Windows-x64.zip`〕 · [연결 검사와 시간 측정](docs/implementation/WIRING.md) · 검증표 〔별도 보관 · `output/wiring-0.23/verification.json`〕

출력에 필요한 선을 옴니스로 고르고, 회로 파일에 반복해서 쓰는 숫자를 한 번 만들어 재사용한다. 부호 있는 64비트 덧셈의 파일 생성 시간 중앙값은 58.88ms에서 39.88ms로 줄었다. 한쪽 점수 예제에서는 시간 편차가 컸다.

**회로 한 줄 따라가기 · 15-1-4**

버튼과 신호 직접 바꿔 보기 〔별도 보관 · `output/logic-0.23/OMNIS_회로추적.html`〕 · Windows x64 실습판 〔별도 보관 · `output/logic-0.23/OMNIS_회로추적_Windows-x64.zip`〕 · 실행 방법 〔별도 보관 · `output/logic-0.23/먼저읽기.txt`〕 · [구현과 측정](docs/implementation/LOGIC.md) · 검증표 〔별도 보관 · `output/logic-0.23/verification.json`〕

조합·상태 회로의 Verilog 출력 규칙을 옴니스로 작성했다. 새 명령 `trace-circuit`과 `trace-clock`은 회로 파일의 한 줄에서 대응하는 옴니스 문장이나 선언으로 연결한다. 실습 화면에서는 97줄의 파랑 점수에서 입력 신호를 거슬러 갈 수 있다. 새 판에서 파일 생성 시간은 늘었다. 회로 연결망 생성과 실행 환경에는 여전히 C를 쓴다.

**AI 편집 실험 · 2-3-1-108 / 109**

요청별 결과와 비용 보기 〔별도 보관 · `output/labels-0.23/OMNIS_편집비용.html`〕 · [무엇을 검사했나](docs/implementation/AI-EDIT-108-109.md) · [현재 개발 계획](docs/implementation/AI-EDIT-REVIEW.md)

‘견적’을 생략한 이름을 알아보는 후보는 위치를 알려 주지 않은 8건 중 5건을 마쳤고, 기존 방식은 2건을 마쳤다. 실패·재선택·검증까지 포함한 성공당 시간은 24.59초에서 17.18초로 줄었다. 앞선 새 표본에서는 양쪽 모두 0/12건이어서 성공당 비용을 산출할 수 없었다. 두 실험은 분리한다. 기본 편집기와 원본 저장 규칙은 유지했다.

## 두 버튼과 전광판 · 15-1-3

전광판 직접 눌러 보기 〔별도 보관 · `output/board-0.23/OMNIS_두버튼.html`〕 · 두 쪽 설명서 〔별도 보관 · `output/pdf/OMNIS_두버튼_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/board-0.23/OMNIS_두버튼_Windows-x64.zip`〕 · 명령과 예상 결과 〔별도 보관 · `output/board-0.23/먼저읽기.txt`〕 · [구현과 검증](docs/implementation/BOARD.md) · 검증표 〔별도 보관 · `output/board-0.23/verification.json`〕

한 번 누른 버튼을 계속 누르고 있어도 한 점만 얻는다. 이 규칙을 하나의 옴니스 프로그램으로 실행하고 회로로 변환했다. 두 점수와 대기 상태, 버튼 입력의 512개 조합을 확인했다. 실제 칩의 제작과 전기적 시험은 포함하지 않는다.

단일 실행판에서 조합·상태 회로의 조회, 모의실험, 생성과 대조를 지원한다. 이전 AI 편집 실험 [2-3-1-107 계산 예시](docs/implementation/CONTRAST-TRIAL.md)의 위치 미지정 완료 수는 이름과 연결을 본 쪽이 7/12건, 예시를 함께 본 쪽이 5/12건이었다. 실패와 등록을 포함한 성공당 시간은 15.82초와 21.95초였다.

[2-3-1-99 목표 검산](docs/implementation/GOALS.md) · [2-3-1-100 원문 확인](docs/implementation/INTENT.md) · [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md) · [2-3-1-102 수량 근거](docs/implementation/QUANTITIES.md) · [2-3-1-103 모듈 간 단위](docs/implementation/CHOICES.md) · [2-3-1-104 사본에 이어서 고치기](docs/implementation/SUCCESSOR.md) · [2-3-1-105 원문 대조](docs/implementation/PHRASES.md) · [2-3-1-106 원문 위치](docs/implementation/SPANS.md)

## 계산법을 구별하는 입력 고르기 · 2-3-1-107 / 10-1-3-69

요청별로 펼쳐 보기 〔별도 보관 · `output/contrast-0.23/OMNIS_계산예시.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_계산예시_0.23-dev.pdf`〕 · 계산 예시 실습판 〔별도 보관 · `output/contrast-0.23/OMNIS_계산예시_Windows-x64.zip`〕 · 스위치 실습판 〔별도 보관 · `output/contrast-0.23/OMNIS_스위치와구별입력_Windows-x64.zip`〕 · [비교 실험](docs/implementation/CONTRAST-TRIAL.md) · [입력 선택기](docs/implementation/CONTRAST.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/contrast-0.23/verification.json`〕

위치를 알려 주지 않은 새 프로젝트 12개에서 이름과 호출 관계를 본 방식은 7/12건, 계산 예시도 본 방식은 5/12건을 정확히 마쳤다. 실패·등록·검증을 포함한 성공당 시간은 15.82초와 21.95초였다. 예시 조회는 선택 기능으로 둔다. 위치를 지정한 변경과 질문이 필요한 요청은 따로 집계했다.

새 `contrast` 명령은 사용자가 제공한 여러 입력 중에서 관찰한 계산법의 차이를 모두 보여 주는 가장 적은 입력을 고른다. 두 스위치로 세 가지 불빛 규칙을 구별하는 실습에도 같은 옴니스 코드를 사용했다.

[2-3-1-99 목표 검산](docs/implementation/GOALS.md) · [2-3-1-100 원문 확인](docs/implementation/INTENT.md) · [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md) · [2-3-1-102 수량 근거](docs/implementation/QUANTITIES.md) · [2-3-1-103 모듈 간 단위](docs/implementation/CHOICES.md) · [2-3-1-104 사본에 이어서 고치기](docs/implementation/SUCCESSOR.md) · [2-3-1-105 원문 대조](docs/implementation/PHRASES.md) · [2-3-1-106 원문 위치](docs/implementation/SPANS.md)

## 위치를 알려 주지 않은 AI 편집 · 2-3-1-106 / 10-1-3-68

요청별로 펼쳐 보기 〔별도 보관 · `output/spans-0.23/OMNIS_원문위치.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_원문위치_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/spans-0.23/OMNIS_원문위치_Windows-x64.zip`〕 · 실습 방법 〔별도 보관 · `output/spans-0.23/먼저읽기.txt`〕 · [전체 결과](docs/implementation/SPANS.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/spans-0.23/verification.json`〕

처음에는 모델이 조회 전에 모든 요청을 되물어 위치 미지정 변경을 0/8건 마쳤다. 새 표본에서 모델이 프로젝트를 먼저 조회한 뒤, 기존 편집기는 2/8건, 원문 위치와 연결 표현을 추가한 후보는 5/8건을 정확히 마쳤다. 실패와 등록을 포함한 성공당 시간은 23.30초와 15.23초다. 두 시험의 과제는 서로 다르다.

새 `spans` 명령은 같은 문장에 같은 숫자가 반복돼도 각각의 위치와 주변 원문을 보여 준다. 실습판에서는 온실과 노지가 같은 계산식을 쓰는 프로젝트에서 온실 쪽 여섯 번째 557만 바꾸는 과정을 확인할 수 있다.

[2-3-1-99 목표 검산](docs/implementation/GOALS.md) · [2-3-1-100 원문 확인](docs/implementation/INTENT.md) · [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md) · [2-3-1-102 수량 근거](docs/implementation/QUANTITIES.md) · [2-3-1-103 모듈 간 단위](docs/implementation/CHOICES.md) · [2-3-1-104 사본에 이어서 고치기](docs/implementation/SUCCESSOR.md) · [2-3-1-105 원문 대조](docs/implementation/PHRASES.md)

## 원문을 대조하고 여러 결과를 검산하기 · 2-3-1-105 / 10-1-3-67

실제 요청과 응답 펼치기 〔별도 보관 · `output/phrases-0.23/OMNIS_원문대조.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_원문대조_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/phrases-0.23/OMNIS_원문대조_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/phrases-0.23/먼저읽기.txt`〕 · [실험 결과](docs/implementation/PHRASES.md) · [묶음 실행](docs/implementation/BATCH.md) · [계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/phrases-0.23/verification.json`〕

[2-3-1-99 목표 검산](docs/implementation/GOALS.md) · [2-3-1-100 원문 확인](docs/implementation/INTENT.md) · [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md) · [2-3-1-102 수량 근거](docs/implementation/QUANTITIES.md) · [2-3-1-103 모듈 간 단위](docs/implementation/CHOICES.md) · [2-3-1-104 사본에 이어서 고치기](docs/implementation/SUCCESSOR.md)

위치를 주지 않은 8개 새 프로젝트에서 기존 규칙은 3건, 확장 규칙은 7건, 필요할 때만 AI를 호출한 경로는 Qwen과 Llama 각각 4건을 완료했다. 모델에 매번 물은 방식은 각각 2건과 1건이었다. 이번에만 쓰인 표현과 단위, 사본 검증 기준은 실험 기록에서 볼 수 있다.

실습판에 포함한 `run-many`는 검증한 실행 파일 하나에 여러 입력을 전달하는 새 명령이다. 실험 종료 후 모든 저장 결과를 재검산했다. 정규 저장 형식과 기존 실행 명령은 유지한다.

## 사본에 이어서 변경하기 · 2-3-1-104 / 10-1-3-66

요청별 결과 펼치기 〔별도 보관 · `output/successor-0.23/OMNIS_이어고치기.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_이어고치기_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/successor-0.23/OMNIS_이어고치기_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/successor-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/SUCCESSOR.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/successor-0.23/verification.json`〕

[2-3-1-99 목표 검산](docs/implementation/GOALS.md) · [2-3-1-100 원문 확인](docs/implementation/INTENT.md) · [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md) · [2-3-1-102 수량 근거](docs/implementation/QUANTITIES.md) · [2-3-1-103 모듈 간 단위](docs/implementation/CHOICES.md)

변경 전후의 연결 관계와 단위를 검산한 뒤 새 폴더에 저장한다. 자연어 실습은 이름표와 허용된 수정 위치까지 이어받는다. 첫 사본을 열어 다음 요청을 처리할 수 있다.

위치를 지정하지 않은 연속 변경 16건에서 기존 문장 해석은 3건, 등록 단위 대조는 13건을 끝냈다. 실패와 단위 등록을 더한 성공당 시간은 5.61초와 4.26초다. 두 방식 모두 모델을 호출하지 않았다. 추가 성공 10건 중 9건은 새로 지원한 단위에서 나왔다.

## 모듈 간 단위 검사와 편집 후보 대조 · 2-3-1-103 / 10-1-3-65

직접 비교하기 〔별도 보관 · `output/choices-0.23/OMNIS_후보대조.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_후보대조_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/choices-0.23/OMNIS_후보대조_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/choices-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/CHOICES.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/choices-0.23/verification.json`〕

[2-3-1-99 목표 검산](docs/implementation/GOALS.md), [2-3-1-100 원문 확인](docs/implementation/INTENT.md), [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md), [2-3-1-102 수량 근거](docs/implementation/QUANTITIES.md)를 이어서 앱과 여러 꾸러미의 단위를 함께 확인하는 `project-units`를 구현했다. 실습에는 두 모듈로 속력과 거리를 계산하는 예제도 있다.

위치 미지정 16건에서 기존 단위 검사는 6건, 규칙으로 후보를 대조한 방식은 10건을 끝냈다. 실패를 포함한 성공당 시간은 2.32초에서 2.01초로 줄었다. 후보 조회 뒤 필요한 경우 AI에 묻는 두 경로는 각각 8건과 7건을 끝냈다. 모델을 쓴 경로만 성공한 과제는 없었다.

## 상자당과 상자당 하루마다를 구분하기 · 2-3-1-102 / 10-1-3-64

직접 비교하는 화면 〔별도 보관 · `output/quantities-0.23/OMNIS_수량근거.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_수량근거_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/quantities-0.23/OMNIS_수량근거_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/quantities-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/QUANTITIES.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/quantities-0.23/verification.json`〕

[2-3-1-99 목표 검산](docs/implementation/GOALS.md), [2-3-1-100 원문 확인](docs/implementation/INTENT.md), [2-3-1-101 대안 비교](docs/implementation/EQUIVALENCE.md)에 입력별 단위와 여러 이름을 대조하는 읽기 전용 명령 `quantities`를 더했다.

위치 미지정 14건에서 모델 없는 편집 도구의 정확한 완료는 5건에서 10건으로 늘었다. 실패와 검증을 더한 성공당 시간은 1.62초에서 1.73초로 늘었다. 별도 AI 인용 실험에서는 Qwen 1건에서 0건, Llama 1건에서 2건으로 결과가 갈렸다. 수량 검사는 선택 기능이다.

## 두 수정 후보의 계산과 허용 범위 비교 · 2-3-1-101 / 10-1-3-63

직접 비교하는 화면 〔별도 보관 · `output/alternatives-0.23/OMNIS_대안비교.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_대안비교_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/alternatives-0.23/OMNIS_대안비교_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/alternatives-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/EQUIVALENCE.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/alternatives-0.23/verification.json`〕

[2-3-1-99 목표 검산](docs/implementation/GOALS.md)과 [2-3-1-100 원문 확인](docs/implementation/INTENT.md)에 같은 계산을 만드는 위치를 대조하는 명령을 더했다. 새 요청 16개에서 기존 규칙 1건, 계산 대조 4건, 구절 규칙 10건을 정확히 마쳤다. 구절 규칙은 시험 사본 한 건을 잘못 저장했다. 두 모델이 별도로 추가한 성공은 모두 구절 규칙으로도 해결됐다.

실습판의 `compare-literals`는 각 위치를 따로 바꿨을 때 정수 계산이 같아지는지 확인한다. 사용처와 허용 위치가 맞는지 검토하는 실습은 사본을 쓰지 않는다. 추가 구절 검사는 선택 사항이다.

## 자연어 요청에서 사용처와 조건 찾기 · 2-3-1-100 / 10-1-3-62

요청별 결과 화면 〔별도 보관 · `output/intent-0.23/OMNIS_요청근거.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_요청근거_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/intent-0.23/OMNIS_요청근거_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/intent-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/INTENT.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/intent-0.23/verification.json`〕

[2-3-1-99의 목표 검산](docs/implementation/GOALS.md)에 요청 원문과 적용 조건을 대조하는 옴니스 함수를 연결했다. 위치를 주지 않은 새 요청 12개를 두 모델에 배정했다. 번호 선택과 원문 인용은 각각 1/24회 정확했다. 모델 없이 규칙만 사용하는 별도 대조는 6/12건을 정확히 완료했고, 실패를 포함한 성공당 시간은 1.84초였다. 실습판은 검토 전용이다.

## 바꿀 동작부터 확인하기 · 2-3-1-99 / 10-1-3-61

직접 비교하는 화면 〔별도 보관 · `output/goals-0.23/OMNIS_목표검산.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_목표검산_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/goals-0.23/OMNIS_목표검산_Windows-x64.zip`〕 · 실행 안내 〔별도 보관 · `output/goals-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/GOALS.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/goals-0.23/verification.json`〕

하루 한 상자에 144원이라는 결과만 보면 기본료, 상자당 요금, 하루당 요금 중 어느 것을 바꿔도 맞아 보인다. 이틀 세 상자를 넣으면 각각 282원, 294원, 288원이 된다. 새 실행기는 원하는 동작과 유지할 기능을 먼저 받아 후보들을 비교한다. 사람이 목표와 변경 내역을 검토한 뒤 새 사본을 만들 수 있다.

위치를 주지 않은 새 합성 요청 8개를 두 모델로 시험했다. 숫자 위치를 고르는 방식과 목표를 고르는 방식 모두 16회 중 1회 정확히 완료했다. 실패를 포함한 성공당 비용은 각각 4,573토큰·34.56초와 4,504토큰·39.47초였다. 양쪽 모두 7회씩 잘못된 사본을 만들었다. 모델이 고른 목표로 자동 저장하는 기능은 채택하지 않았다.

## 여러 함수로 나뉜 금액 바꾸기 · 2-3-1-98 / 10-1-3-60

두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_호출추적_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/callflow-0.23/OMNIS_호출추적_Windows-x64.zip`〕 · 실행 안내 26절 〔별도 보관 · `output/callflow-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/CALLFLOW.md) · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · 검증표 〔별도 보관 · `output/callflow-0.23/verification.json`〕

위치가 없는 새 합성 요청 12개를 두 로컬 모델에 배정했다. 정확한 완료는 5/24회에서 21/24회로 늘었다. 성공당 모델 토큰은 221.40개에서 92.95개로 줄었고, 성공당 실행기 호출은 늘었다. 추가로 완료한 16회는 모두 여러 함수나 이차식을 쓰는 과제였다. 잘못 저장한 시험 사본 1건은 실패로 포함했다. 전체 실험 시간에는 채점 중단 1회의 측정 공백이 있다.

[옴니스 계산기](src/tools/호출계산.omni)는 한 번 더하는 금액과 수량에 곱하는 단가를 구분한다. [보완한 실습 명령](src/tools/omnis_checked_flow.py)은 같은 보조 함수를 다른 공개 함수도 쓰면 그 공통 부분의 수정을 막는다. 반복 조건과 금액 변화가 맞지 않아도 저장하지 않는다. 표가 있는 프로젝트에서 검토 후 새 사본을 만드는 선택 기능이다.

## 다시 편집할 수 있는 새 사본 만들기 · 2-3-1-97 / 10-1-3-59

요청별 결과 화면 〔별도 보관 · `output/rebind-0.23/OMNIS_사본편집.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_사본편집_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/rebind-0.23/OMNIS_사본편집_Windows-x64.zip`〕 · 먼저읽기 25절 〔별도 보관 · `output/rebind-0.23/먼저읽기.txt`〕 · [상세 결과](docs/implementation/REBIND.md) · 검증표 〔별도 보관 · `output/rebind-0.23/verification.json`〕

위치를 알려 주지 않은 합성 요청 12개를 두 모델에 배정했다. 프로젝트 용어표를 나중에 대조하면 6/24건, 먼저 참조하면 15/24건을 정확히 완료했다. 실패 비용까지 합쳐 성공 한 건당 각각 490.17토큰·4.66초와 28.40토큰·1.90초였다. 먼저 참조한 쪽의 완료 15건 중 14건은 모델을 부르지 않고 처리했다.

[공개 명령](src/tools/omnis_project.py)은 단위표와 용어표를 갖춘 프로젝트의 검토 결과를 사용자가 지정한 새 폴더로 저장한다. 원본을 유지하며 새 사본에서 다음 변경을 검토할 수 있다. [현재 계획](docs/implementation/AI-EDIT-REVIEW.md)에 사용 범위와 다음 검증 기준을 적었다.

## 같은 66이라도 주문당 금액과 상자 단가 구별하기 · 2-3-1-96 / 10-1-3-58

두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_단위검사_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/units-0.23/OMNIS_단위검사_Windows-x64.zip`〕 · 실행 안내 24절 〔별도 보관 · `output/units-0.23/먼저읽기.txt`〕 · [개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · [상세 결과](docs/implementation/UNITS.md) · 검증표 〔별도 보관 · `output/units-0.23/verification.json`〕

`66 + 66 × 상자 수`에서 앞의 66은 원, 뒤의 66은 상자당 원이다. 입력과 결과의 단위를 적으면 새 `omnis units` 명령이 나머지 단위를 계산한다. 단위를 확정할 수 없거나 서로 맞지 않으면 멈춘다. 기존 소스와 저장 형식은 유지한다. [실습 코드](src/tools/단위계산.omni)와 단위표 〔별도 보관 · `output/units-0.23/단위실습/program.units`〕를 함께 볼 수 있다.

[프로젝트 용어표를 쓰는 미리보기](src/tools/omnis_measured.py)는 등록비와 수강단가처럼 뜻이 다른 용어를 구별하고 보호 범위를 확인한다. 아래 15/20건은 이 기능을 추가하기 전의 기록이다. [다음 비교](docs/implementation/UNITS-PLAN.md)에서는 새 문제의 정확한 변경 완료율과 실패까지 포함한 성공당 비용을 먼저 확인한다.

## 세 구간에서 요청한 부분만 바꾸기 · 2-3-1-95 / 10-1-3-57

요청별 결과와 수강료 실습 〔별도 보관 · `output/segments-0.23/OMNIS_세구간편집.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_세구간편집_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/segments-0.23/OMNIS_세구간편집_Windows-x64.zip`〕 · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · [사전 기준](docs/implementation/SEGMENTS-PLAN.md) · [상세 보고서](docs/implementation/SEGMENTS.md) · 검증표 〔별도 보관 · `output/segments-0.23/verification.json`〕

위치를 알려 주지 않은 새 합성 요청 10개를 두 모델에 각각 한 번씩 맡겼다. 기존은 2/20건, 규칙으로 먼저 확인하고 필요한 경우에만 모델이 해석한 후보는 15/20건을 정확히 완료했다. 성공당 비용은 실패를 포함해 기존 29,351토큰과 138.47초, 후보 121토큰과 2.37초였다. 후보가 잘못 만든 사본이 한 건 있어 전역 기본값은 유지한다.

먼저읽기 23절 〔별도 보관 · `output/segments-0.23/먼저읽기.txt`〕의 수강료 실습은 [구간대조.omni](src/tools/구간대조.omni)를 별도 모듈로 불러온다. Windows에서 옴니스 실행기만으로 계산할 수 있다. 자연어 검토는 Python으로 연결한 [omnis_intervals.py](src/tools/omnis_intervals.py)를 사용한다. 수량마다 부과하는 돈인지 주문마다 한 번만 부과하는 돈인지 충돌하면 질문한다. 이 보호 규칙은 평가 후 추가했으며 원래 점수에 반영하지 않았다.

## 처음 보는 코드에서 요청한 동작을 바꾸기 · 2-3-1-94 / 10-1-3-56

요청별 결과와 요금 실습 〔별도 보관 · `output/behavior-0.23/OMNIS_변화조건.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_변화조건_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/behavior-0.23/OMNIS_변화조건_Windows-x64.zip`〕 · [현재 계획](docs/implementation/AI-EDIT-REVIEW.md) · [사전 기준](docs/implementation/BEHAVIOR-PLAN.md) · [보고서](docs/implementation/BEHAVIOR.md) · 검증표 〔별도 보관 · `output/behavior-0.23/verification.json`〕

위치를 알려 주지 않은 새 요청 8개를 두 모델에 각각 맡겼다. 기존 방식과 후보 모두 0/16건을 정확히 완료했다. 기존은 잘못 저장한 사본이 5개였고 후보는 16회 모두 보류했다. 성공당 비용은 양쪽 모두 산출할 수 없다. 기본 설정을 바꾸지 않았다.

별도 진단에서 모델 없이 제한된 한국어 규칙만 적용해 7/8건을 끝냈다. 실패 비용까지 포함해 성공당 0.947초였다. 먼저읽기 22절 〔별도 보관 · `output/behavior-0.23/먼저읽기.txt`〕에서 기본료와 단가를 구별하는 [옴니스 코드](src/tools/변화조건.omni)를 실행해 볼 수 있다. 모델을 쓰는 `omnis_effects.py`와 모델 없이 판독하는 `omnis_request.py`는 모두 저장하지 않고 검토 결과만 돌려준다.

## 저장하기 전에 경기와 연습 점수를 검산하기 · 2-3-1-93 / 10-1-3-55

점수판과 실험 결과 〔별도 보관 · `output/probes-0.23/OMNIS_저장전검산.html`〕 · 복사 가능한 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_저장전검산_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/probes-0.23/OMNIS_저장전검산_Windows-x64.zip`〕 · [현재 개발 계획](docs/implementation/AI-EDIT-REVIEW.md) · [사전 기준](docs/implementation/PROBES-PLAN.md) · [실험 보고서](docs/implementation/PROBES.md) · 검증표 〔별도 보관 · `output/probes-0.23/verification.json`〕

퍼즐에서 보너스를 올려 경기 점수만 125점에서 129점으로 바꾼다. 연습은 125점으로 남겨야 한다. 먼저읽기 21절 〔별도 보관 · `output/probes-0.23/먼저읽기.txt`〕에서 `--probe`로 실제 입력을 넣고 `--want`로 기대값을, `--keep`으로 유지할 결과를 지정한다. 검산을 통과한 제안만 같은 검토 지문으로 새 폴더에 저장할 수 있다.

새 자연어 편집 시험에서 위치 미지정 완료는 세 방식 모두 2/12건이었다. 성공당 총토큰은 기존 14,915.50개, 번호 8,008.00개, 번호와 실행 예 8,623.00개였다. 번호를 쓰면 잘못 저장한 사본이 1개에서 6개로 늘었다. 기존 설정을 유지한다. 두 후보의 개발용 미리보기는 `omnis_checked.py`를 사용한다. 질문에 수정값을 같이 보내도 즉시 멈춘다. 원본 자동 저장 권한은 없다.

## 같은 계산식 안에서 한 숫자만 고치기 · 2-3-1-92 / 10-1-3-54

인원수를 바꿔 보며 결과 확인 〔별도 보관 · `output/literals-0.23/OMNIS_계산식수정.html`〕 · 복사 가능한 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_계산식수정_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/literals-0.23/OMNIS_계산식수정_Windows-x64.zip`〕 · [현행 계획](docs/implementation/AI-EDIT-REVIEW.md) · [사전 합격 기준](docs/implementation/LITERALS-PLAN.md) · [실험과 비용 검산](docs/implementation/LITERALS.md) · 검증표 〔별도 보관 · `output/literals-0.23/verification.json`〕

“8명 이상일 때 예약 기본료만 3에서 6으로 올려 줘.” `인원 × 3 + 3`에서 앞의 3을 바꾸면 8명이 51원, 뒤의 3을 바꾸면 30원이다. 먼저읽기 20절 〔별도 보관 · `output/literals-0.23/먼저읽기.txt`〕에서 계산식의 두 정수를 구별하고, 수정 계획을 확인한 뒤 새 폴더에 저장해 옴니스로 검산할 수 있다.

이 실습과 분리한 새 평가에서 두 모델은 위치를 알려 주지 않은 20건 중 필요할 때 식을 조회하면 2건, 첫 목록에 식을 포함하면 1건을 정확히 끝냈다. 실패를 포함한 성공당 비용은 각각 23,518.50토큰과 48,646.00토큰이었다. 두 모델에서 우세한 방식이 달랐다. 첫 목록에 식을 추가하는 설정은 선택 기능으로 남긴다. AI 도구는 미리보기까지 제공하고 평가에서는 임시 사본만 저장했다.

## AI가 처음 보는 코드에서 변경을 끝냈는가 · 2-3-1-91 / 10-1-3-53

과제별 요청과 결과 〔별도 보관 · `output/clarify-0.23/OMNIS_변경확인.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_변경확인_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/clarify-0.23/OMNIS_변경확인_Windows-x64.zip`〕 · [중간목표](docs/implementation/AI-EDIT-PLAN.md) · [사전 합격 기준](docs/implementation/CLARIFY-PLAN.md) · [비용과 판정](docs/implementation/CLARIFY.md) · 검증표 〔별도 보관 · `output/clarify-0.23/verification.json`〕

가장 먼저 보는 지표는 **위치를 알려 주지 않은 명확한 변경의 정확한 완료율**이다. 두 번째는 실패·재시도·검증까지 합친 **정확한 완료 한 건당 총비용**이다. 두 로컬 모델이 각각 처음 보는 정수 목록 과제 10개를 풀었다. 기존 방식은 9/20건, 저장 전 요청 대조는 6/20건을 완료했다. 성공당 토큰은 3,617.33개에서 5,326.00개로 늘었다. 전체 기본값은 유지했다.

정보가 빠진 요청의 올바른 보류는 1/8건에서 8/8건으로 늘었다. 이 보류와 사람이 답한 뒤의 미리보기는 변경 성공으로 세지 않는다. 먼저읽기 19절 〔별도 보관 · `output/clarify-0.23/먼저읽기.txt`〕에서는 두 개의 13 중 어느 칸을 바꿀지 직접 선택한다. 실험은 사본에만 저장했으며 실습은 원본에 쓰지 않는다.

## 실제 이름 중에서 고르기와 보호할 기능 지정하기 · 2-3-1-90 / 10-1-3-52

과제별 실험 결과 〔별도 보관 · `output/target-choice-0.23/OMNIS_대상선택.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_대상선택_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/target-choice-0.23/OMNIS_대상선택_Windows-x64.zip`〕 · [사전 기준](docs/implementation/TARGET-CHOICE-PLAN.md) · [비용과 채택 판단](docs/implementation/TARGET-CHOICE.md) · 검증표 〔별도 보관 · `output/target-choice-0.23/verification.json`〕

새 합성 과제의 위치 미지정 변경은 대상 이름을 직접 입력하면 9/20건, 조회한 이름 중에서 고르면 11/20건을 정확히 끝냈다. 실패까지 합한 성공당 토큰은 3,368.89개에서 2,707.82개로 줄었다. 두 방식 모두 범위 오류 3건과 질문이 필요한 상황에서 잘못 저장한 7건을 기록했다. 전체 기본값은 유지한다. AI 실험은 임시 사본에만 저장했다.

먼저읽기 18절 〔별도 보관 · `output/target-choice-0.23/먼저읽기.txt`〕에서 이미 아는 사용처와 보호할 기능으로 후보를 좁혀 볼 수 있다. 옴니스로 작성한 범위 검사와 저장 없는 미리보기를 사용한다. 위치 미지정 실험에서 모델에게 이 조건을 제공하지 않았다.

## 먼저 읽으면 더 잘 고칠까? · 2-3-1-89 / 10-1-3-51

요청과 변경 결과 비교 〔별도 보관 · `output/edit-menu-0.23/OMNIS_조회후편집.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_조회후편집_0.23-dev.pdf`〕 · Windows x64 실습판 〔별도 보관 · `output/edit-menu-0.23/OMNIS_조회후편집_Windows-x64.zip`〕 · [현재 개발 목표](docs/implementation/AI-EDIT-PLAN.md) · [사전에 고정한 기준](docs/implementation/EDIT-MENU-PLAN.md) · [비용과 채택 판단](docs/implementation/EDIT-MENU.md) · 검증표 〔별도 보관 · `output/edit-menu-0.23/verification.json`〕

**중간목표**는 처음 보는 코드에서 자연어로 부탁한 변경을 정확히 끝내는 비율을 높이고, 실패와 재시도를 포함한 성공당 총비용을 낮추는 것이다. 두 로컬 모델에 새 합성 과제 16개를 두 방식으로 냈다. 위치를 알려 주지 않은 변경은 처음부터 편집을 표시하면 9/20건, 조회 뒤에 표시하면 10/20건을 완료했다. 성공당 입출력은 3,896.89토큰에서 3,172.40토큰으로 줄었지만 잘못된 저장이 1건에서 2건으로 늘어 기본값을 유지했다. 위치 지정과 올바른 보류는 따로 집계했다.

먼저읽기 17절 〔별도 보관 · `output/edit-menu-0.23/먼저읽기.txt`〕에서 옴니스로 작성한 도구 순서 규칙과 저장 없는 미리보기를 확인할 수 있다. 실험에서는 임시 사본에만 변경을 적용했다.

## 4개로 바꾸기와 4개 더하기 · 2-3-1-88 / 10-1-3-50

실제 요청 16개와 원답 비교 〔별도 보관 · `output/item-actions-0.23/OMNIS_증감수정.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_증감수정_0.23-dev.pdf`〕 · Windows x64 실행판과 실습 〔별도 보관 · `output/item-actions-0.23/OMNIS_증감수정_Windows-x64.zip`〕 · [사전 규칙](docs/implementation/ITEM-ACTIONS-PLAN.md) · [비용과 한계](docs/implementation/ITEM-ACTIONS.md) · 검증표 〔별도 보관 · `output/item-actions-0.23/verification.json`〕

`items --context`로 값과 사용처를 함께 보고 `--add`로 현재 정수에 지정한 양을 더할 수 있다. 먼저읽기 16절 〔별도 보관 · `output/item-actions-0.23/먼저읽기.txt`〕은 13개를 17개로 바꾸는 실습이다. 위치 미지정 12개 과제를 두 모델에 각각 냈다. 새 값만 제출하면 6/24, 증감량도 허용하면 10/24를 완료했다. 정보가 부족한 4건에서 후보 방식이 모두 잘못 저장해 AI 자동 적용은 켜지 않았다.

## 처음 보는 코드에서 부탁한 변경을 끝내기 · 2-3-1-87 / 10-1-3-49

요청별 AI 답변과 실행 결과 〔별도 보관 · `output/project-items-0.23/OMNIS_연결수정.html`〕 · [현재 개발 계획](docs/implementation/AI-EDIT-PLAN.md) · [채점과 비용](docs/implementation/PROJECT-ITEMS.md) · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_연결수정_0.23-dev.pdf`〕 · Windows x64 실행판과 실습 〔별도 보관 · `output/project-items-0.23/OMNIS_연결수정_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/project-items-0.23/verification.json`〕

사용자가 위치를 지정하지 않은 합성 과제 10개를 두 로컬 모델이 풀었다. 이름과 값만 먼저 보여 주면 5/20, 사용처까지 보여 주면 11/20을 정확히 끝냈다. 지정 과제와 보류는 별도 집계했다. 실행판의 먼저읽기 15절 〔별도 보관 · `output/project-items-0.23/먼저읽기.txt`〕은 사람이 직접 두 곳을 확인하고 새 폴더에 저장하는 실습이다. AI의 원본 자동 편집은 제공하지 않는다.

## 목록 한 칸만 미리 보고 고치기 · 10-1-3-48 / 2-3-1-85

눌러 보는 안내서 〔별도 보관 · `output/list-edit-0.23/OMNIS_한칸수정.html`〕 · 명령을 복사할 수 있는 PDF 〔별도 보관 · `output/pdf/OMNIS_한칸수정_0.23-dev.pdf`〕 · Windows x64 실행판과 예제 〔별도 보관 · `output/list-edit-0.23/OMNIS_한칸수정_Windows-x64.zip`〕 · 검증표 〔별도 보관 · `output/list-edit-0.23/verification.json`〕

`[13, 814, 13]`에서 13을 808로 바꾸고 싶다면 세 번째 칸인지 첫 번째 칸인지 먼저 정한다. 실행판을 풀고 먼저읽기 14절 〔별도 보관 · `output/list-edit-0.23/먼저읽기.txt`〕 A를 실행하면 파일을 쓰지 않고 결과를 검토할 수 있다. B는 확인한 결과가 같을 때 새 파일에 저장한다. [설계와 비용 비교](docs/implementation/LIST-EDIT.md)에 언제 멈추는지와 새 요청 48건의 결과를 적었다.

## 함수 입출력과 묶음 검색 · 10-1-3-47 / 2-3-1-84

함수와 AI 답변을 직접 보기 〔별도 보관 · `output/signature-0.23/OMNIS_함수와검색.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_함수와검색_0.23-dev.pdf`〕 · Windows x64 개발판과 예제 〔별도 보관 · `output/signature-0.23/OMNIS_함수와검색_Windows-x64.zip`〕 · [설계·검사·비용](docs/implementation/SIGNATURES.md) · 검증표 〔별도 보관 · `output/signature-0.23/verification.json`〕

Windows 개발판을 새 폴더에 풀고 PowerShell에서 세 줄을 실행한다.

```powershell
./omnis.exe build 게임입력전달.omni 게임.obc
./omnis.exe profile 게임.obc --functions
./omnis.exe profile 게임.obc --types
```

게임의 입력보내기 함수에서 11번 입력이 무엇을 전달하는지 따라갈 수 있다. 안내서 12~13절 〔별도 보관 · `output/signature-0.23/먼저읽기.txt`〕에 같은 판본에서 여러 위치를 확인하는 방법과 사용자가 고른 글자 그대로 비트열을 찾는 예제가 있다. 선택 도구에는 PowerShell 7.3 이상이 필요하다.

## 자료형을 따라가고 한 곳만 찾기 · 10-1-3-46 / 2-3-1-83

게임 입력과 AI 검색을 직접 보기 〔별도 보관 · `output/type-table-0.23/OMNIS_자료형과검색.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_자료형_0.23-dev.pdf`〕 · Windows x64 개발판과 예제 〔별도 보관 · `output/type-table-0.23/OMNIS_자료형_Windows-x64.zip`〕 · [설계와 측정](docs/implementation/TYPE-TABLE.md) · 검증표 〔별도 보관 · `output/type-table-0.23/verification.json`〕

새 폴더에 압축을 풀고 PowerShell에서 다음 세 줄을 실행한다.

```powershell
./omnis.exe build 게임입력전달.omni 입력.obc
./omnis.exe profile 입력.obc --types
./omnis.exe run 입력.obc
```

입력표본 7번에서 위치는 6번 좌표, 가로는 8번 부호 있는 16비트 정수다. 버튼의 모름과 압력의 없음도 구별된다. 안내서 11절 〔별도 보관 · `output/type-table-0.23/먼저읽기.txt`〕에서는 `--index`와 `--find`로 같은 줄의 세 가지 +를 구별한다. 두 기능은 읽기 전용이다. AI 응답 비교는 기록에서 재생한다.

## 어떤 기능이 왜 필요한가 · 10-1-3-45 / 2-3-1-82

파일과 위치를 고르는 화면 〔별도 보관 · `output/requirements-0.23/OMNIS_필요한기능.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_필요기능_0.23-dev.pdf`〕 · Windows x64 개발판과 예제 〔별도 보관 · `output/requirements-0.23/OMNIS_필요기능_Windows-x64.zip`〕 · 실행기만 〔별도 보관 · `output/requirements-0.23/omnis.exe`〕 · [설계와 측정](docs/implementation/REQUIREMENTS.md) · 검증표 〔별도 보관 · `output/requirements-0.23/verification.json`〕

압축을 새 폴더에 풀고 PowerShell에서 두 줄을 실행한다.

```powershell
./omnis.exe build 정수한칸.omni 한칸.obc
./omnis.exe profile 한칸.obc --why
```

결과의 `reasons.listReplace`는 목록 한 칸을 바꾸는 문장 1-6-2-3과 19번째 줄을 가리킨다. 먼저읽기.txt 10번에서 +가 한 곳 또는 여러 곳에 있을 때의 차이도 시험할 수 있다. 위치 찾기는 조건을 미리 정한 읽기 전용 예제다. 자유 질문을 이해하는 AI의 작업 비용은 [별도 실험](docs/implementation/AI-EDIT-REVIEW.md)에 정리했다. 개발 빌드는 `./build-portable.ps1 -Requirements`를 쓴다. 아래는 이전 판본의 기록이다.

## 실행 전 파일 검사와 AI가 한 곳을 찾는 비용 · 10-1-3-44 / 2-3-1-81

실행 전 확인 5가지 〔별도 보관 · `output/wire-profile-0.23/OMNIS_실행전확인.html`〕 · AI 응답과 비용 비교 〔별도 보관 · `output/wire-profile-0.23/OMNIS_AI검색비용.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_실행규격_0.23-dev.pdf`〕 · Windows x64 개발판과 예제 〔별도 보관 · `output/wire-profile-0.23/OMNIS_실행규격_Windows-x64.zip`〕 · 실행기만 〔별도 보관 · `output/wire-profile-0.23/omnis.exe`〕 · [설계와 측정](docs/implementation/WIRE-PROFILE.md) · 검증표 〔별도 보관 · `output/wire-profile-0.23/verification.json`〕

압축을 풀고 `./omnis.exe build 별나누기.omni 별.obc`를 실행한 다음 `./omnis.exe profile 별.obc`로 계산을 시작하기 전에 파일을 확인한다. 먼저읽기.txt 9번에는 내장 판독기를 옴니스 원문으로 다시 만드는 방법도 있다. 짧은 한 줄을 바로 읽는 경로를 도입했다. AI 검색은 새로 384회 시험했고 자동 편집은 열지 않았다. 소스에서 빌드할 때는 `./build-portable.ps1 -WireProfile`을 쓴다. 이전 개발판 기록은 아래에 보관했다.

## 한 줄 안의 계산과 한 칸만 바꾸는 요청 · 10-1-3-43 / 2-3-1-80

기호를 눌러 보는 안내 〔별도 보관 · `output/operand-0.23/OMNIS_한줄안의계산.html`〕 · 두 쪽 PDF 〔별도 보관 · `output/pdf/OMNIS_피연산자_0.23-dev.pdf`〕 · Windows x64 개발판과 예제 〔별도 보관 · `output/operand-0.23/OMNIS_피연산자_Windows-x64.zip`〕 · 실행기만 〔별도 보관 · `output/operand-0.23/omnis.exe`〕 · [설계·AI 실험·속도](docs/implementation/OPERAND.md) · 검증표 〔별도 보관 · `output/operand-0.23/verification.json`〕

압축을 푼 폴더에서 `./omnis.exe go 별나누기.omni`를 실행하면 9/4가 나온다. 먼저읽기.txt 7번에서 덧셈과 양수 부호를 구별하는 명령을 확인하고, 8번에서 같은 숫자가 두 번 나올 때 변경을 보류하는 예제를 실행할 수 있다. 새 읽기 전용 조회는 `layout --operands`다. 개발용 빌드는 `./build-portable.ps1 -Operand`를 쓴다. 네 가지 빌드 시험 중 세 가지에서 시간이 늘었다. 아래에 이전판을 보관했다.

## 한 줄에 있는 두 호출도 구별하기 · 10-1-3-42 / 2-3-1-79

세 경기 점수 바꿔 보기 〔별도 보관 · `output/instruction-0.23/OMNIS_세경기.html`〕 · Windows x64 실행판과 예제 〔별도 보관 · `output/instruction-0.23/OMNIS_명령배치_Windows-x64.zip`〕 · 실행기만 〔별도 보관 · `output/instruction-0.23/omnis.exe`〕 · 두 쪽 사용 안내 〔별도 보관 · `output/pdf/OMNIS_명령배치_0.23-dev.pdf`〕 · [설계·시험 범위](docs/implementation/INSTRUCTION.md) · 검증표 〔별도 보관 · `output/instruction-0.23/verification.json`〕

압축을 푼 폴더에서 `./omnis.exe go 여러경기.omni --lock 점수.lock --library 점수.ons`를 실행하면 예선과 결승을 합쳐 39점이 나온다. 먼저읽기.txt 6번에는 보너스가 3점인 꾸러미로 바꿔 42점을 확인하는 방법이 있다. `layout --callers`로 계산 함수를 직접 쓰는 세 위치를 볼 수 있다. 개발용 빌드는 `./build-portable.ps1 -Instruction`으로 만든다. 아래에는 이전 판본의 기록을 보관했다.

## 두 보너스가 같은 이름일 때 · 10-1-3-41 / 2-3-1-78

직접 눌러 보기 〔별도 보관 · `output/layout-0.23/OMNIS_실행배치.html`〕 · AI 답변 144개 비교 〔별도 보관 · `output/layout-0.23/OMNIS_AI함수찾기.html`〕 · 두 쪽 안내 〔별도 보관 · `output/pdf/OMNIS_실행배치_0.23-dev.pdf`〕 · Windows x64 실행판과 예제 〔별도 보관 · `output/layout-0.23/OMNIS_실행배치_Windows-x64.zip`〕 · 실행기만 〔별도 보관 · `output/layout-0.23/omnis.exe`〕 · [설계와 검증 범위](docs/implementation/LAYOUT.md) · 검증표 〔별도 보관 · `output/layout-0.23/verification.json`〕

압축을 푼 폴더에서 `./omnis.exe layout 시작.omni --lock 점수.lock --library 점수.ons`를 실행하면 경기 보너스가 남고 훈련 보너스가 빠진 이유를 확인할 수 있다. 점수 계산은 먼저읽기.txt의 5번에 있다. 개발용 실행판은 `./build-portable.ps1 -Layout`으로 만든다. 아래에는 이전 배포 기록을 남겼다.

## AI 수정 한 건의 비용과 실행 기록 · 2-3-1-77 / 10-1-3-40

문항별로 비교하기 〔별도 보관 · `output/writer-0.23/OMNIS_수정한건의비용.html`〕 · 두 쪽 안내 〔별도 보관 · `output/pdf/OMNIS_한건의비용과실행기록_0.23-dev.pdf`〕 · Windows x64 실행판과 예제 〔별도 보관 · `output/writer-0.23/OMNIS_실행기록_Windows-x64.zip`〕 · 실행기만 〔별도 보관 · `output/writer-0.23/omnis.exe`〕 · [AI 실험](docs/implementation/AI-COUNT.md) · [기록기 설계](docs/implementation/WRITER.md) · 검증표 〔별도 보관 · `output/writer-0.23/verification.json`〕

압축을 푼 폴더의 PowerShell에서 `./omnis.exe go 첫계산.omni`를 실행하면 성공(2/3)이 나온다. 옴니스가 직접 실행 명령을 기록하는 새 빌드는 `./build-portable.ps1 -Writer`로 만든다. 개발 중인 판본이다. 이전 배포는 아래에 보관했다.

AI의 답을 지정한 개수로 제한하는 방법과 자료형 중복을 줄이는 방법을 두 모델에서 192회 비교했다. 같은 점수를 얻고도 틀리는 문항이 달랐다. 문항별 화면은 잘못 선택한 항목까지 보여 준다. 자동 수정은 켜지 않았다.

## 한 파일로 바로 실행 · 10-1-3-39

Windows x64 실행판과 예제 〔별도 보관 · `output/portable-0.23/OMNIS_한파일_Windows-x64.zip`〕 · 옴니스 실행기만 〔별도 보관 · `output/portable-0.23/omnis.exe`〕 · 두 쪽 사용 안내 〔별도 보관 · `output/pdf/OMNIS_한파일_0.23-dev.pdf`〕 · [구현과 비용](docs/implementation/PORTABLE.md) · 검증 결과 〔별도 보관 · `output/portable-0.23/verification.json`〕

압축을 푼 폴더의 PowerShell에서 `./omnis.exe go 첫계산.omni`를 실행하면 성공(2/3)이 나온다. `./omnis.exe rebuild 원문 새도구`로 생성기와 검사기를 재조립할 수 있다. Windows 실행 파일 자체를 만드는 개발 명령은 `./build-portable.ps1`이다.

## AI 기록 전송과 컴파일러 원문 조립 · 2-3-1-76 / 10-1-3-38

복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_원문조립_0.23-dev.pdf`〕 · [AI 비용과 채택 기준](docs/implementation/AI-RECEIPT.md) · [원문 조립 설명](docs/implementation/SELF-ASSEMBLY.md) · Windows x64 재조립판 〔별도 보관 · `output/self-assemble-0.23/release/OMNIS_원문조립_Windows-x64.zip`〕 · 검증 기록 〔별도 보관 · `output/self-assemble-0.23/release/verification.json`〕

복구 기록 240건 중 138건만 전송용으로 더 줄이고 240건 모두 원문으로 복원했다. 최초 모델 호출 비용은 그대로다. 옴니스가 컴파일러 부품 44개의 순서와 번호를 처리한다. 재조립판을 푼 폴더의 PowerShell 7.5 이상에서 ./다시조립.ps1을 실행하면 두 결과 파일과 계산값 -3을 확인할 수 있다.

## AI 작업 한 건의 비용 · 2-3-1-75

질문과 성공 기준 바꿔 보기 〔별도 보관 · `output/number-reader-0.23/OMNIS_과제당비용.html`〕 · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_과제당비용_0.23-dev.pdf`〕 · Windows x64 재집계판 〔별도 보관 · `output/task-cost-0.23/OMNIS_과제당비용_Windows-x64.zip`〕 · [세 실험의 재검사](docs/implementation/TASK-COST.md) · [옴니스 계산 코드](src/tools/과제비용.omni)

기존 모델 과제 288건을 다시 집계했다. 질문에 공통 조건을 한 번만 적었을 때 복구 성공 한 건당 기록은 6,535.25 → 7,327.50토큰이었다. 어떤 문항을 제외할 때 결과가 바뀌는지와 Python 대조군을 볼 수 있다. 재집계판을 푼 폴더의 PowerShell 7.5 이상에서 `./과제비용.ps1`을 실행하면 분수로 정확한 값을 확인할 수 있다. 실행판 검사 57건 〔별도 보관 · `output/task-cost-0.23/verification.json`〕도 제공한다.

## 표에서 읽은 숫자를 정확히 더하기 · 7-2-3-5

여섯 주문의 합계 〔별도 보관 · `output/number-reader-0.23/OMNIS_정확한합계.html`〕 · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_정확한합계_0.23-dev.pdf`〕 · Windows x64 실행판 〔별도 보관 · `output/number-reader-0.23/OMNIS_정확한합계_Windows-x64.zip`〕 · [설계와 검증](docs/implementation/NUMBER-READER.md)

압축을 푼 폴더의 PowerShell 7.5 이상에서 `./표계산.ps1`을 실행하면 확정 주문의 합계 13/10이 나온다. 합이 0인 경우, 주문이 없는 경우, 잘못된 단가로 계산을 보류하는 경우를 구분한다.

## AI에게 보여 줄 표와 보관할 기록 · 2-3-1-74

AI가 고른 두 답 비교 〔별도 보관 · `output/restore-columns-0.23/OMNIS_AI검토표.html`〕 · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI검토표_0.23-dev.pdf`〕 · [실제 실험과 Python 대조](docs/implementation/RESTORE-COLUMNS.md)

같은 질문에서 공통 조건을 한 번만 적으니 복구 성공이 32건 중 12건에서 10건으로 줄었다. 기존 표시를 유지한다. 별도로 보관한 검토 기록 144개는 원문이 그대로 복원되는 범위에서 반복을 줄였다.

## 표를 한 행씩 읽기 · 7-2-3-4

주문표에서 조건 바꿔 보기 〔별도 보관 · `output/row-stream-0.23/OMNIS_표읽기.html`〕 · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_표읽기_0.23-dev.pdf`〕 · Windows x64 실행판 〔별도 보관 · `output/row-stream-0.23/OMNIS_표읽기_Windows-x64.zip`〕 · [설계와 검증](docs/implementation/ROW-STREAM.md)

차를 주문한 곳은 세 곳이다. 추가 주문으로 좁히면 2행과 5행이다. 압축을 푼 폴더의 PowerShell 7.3 이상에서 `./표찾기.ps1 -열 상품,주문 -값 차,추가 -개수 2`로 찾을 수 있다. 100만 행을 읽은 기록 〔별도 보관 · `output/row-stream-0.23/performance.json`〕도 함께 제공한다.

## 조건으로 복구할 곳 찾기 · 2-3-1-73

직접 주문 바꾸기 · AI 144건 〔별도 보관 · `output/restore-query-0.23/OMNIS_조건으로찾기.html`〕 · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_조건으로찾기_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/restore-query-0.23/OMNIS_조건으로찾기_Windows-x64.zip`〕 · [설계와 검증](docs/implementation/RESTORE-QUERY.md)

오른쪽 수량 하나를 지정하면 옴니스가 해당 위치를 찾는다. 왼쪽 수량은 바뀌지 않았으므로 복구를 보류한다. 압축을 푼 폴더의 PowerShell 7.5 이상에서 `./입력찾기.ps1 -입력 수량 -오른쪽 1`을 쓰면 미리 볼 수 있다. 다른 두 정규 판본도 비교할 수 있다.

## 고른 입력만 복구하기 · 2-3-1-72

직접 선택하고 결과 받기 〔별도 보관 · `output/build-undo-0.23/OMNIS_선택복구.html`〕 · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_선택복구_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-undo-0.23/OMNIS_선택복구_Windows-x64.zip`〕 · [설계와 검증](docs/implementation/BUILD-UNDO.md)

원본과 현재 파일을 비교하고, 오른쪽 주문의 수량만 되돌려 본다. 화면에서 8가지 실행 결과를 확인할 수 있다. 압축을 푼 폴더의 PowerShell 7에서 `./선택복구.ps1`을 실행하면 선택한 결과를 새로 만들고 검증한다.

## 두 주문 중 하나만 바꾸기 · 2-3-1-71

두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_한번에입력변경_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-args-0.23/OMNIS_두주문_Windows-x64.zip`〕 · AI 응답 192회 비교 〔별도 보관 · `output/build-args-0.23/OMNIS_입력되돌리기.html`〕 · [설계와 시험 근거](docs/implementation/BUILD-ARGS.md)

오른쪽 주문의 상품·수량·포장만 한 번에 바꾼다. 원본을 보존하고 검토한 세 곳과 새 파일 전체를 대조한다. 압축을 푼 폴더의 PowerShell 7에서 `./두주문확인.ps1`을 실행하면 된다. AI의 되돌리기 제안은 실험으로 두었다.

## AI의 조건 해석과 정수 계산 · 2-3-1-70 / 10-2-2-5

두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI조건과정수계산_0.23-dev.pdf`〕 · AI의 두 답 나란히 보기 〔별도 보관 · `output/build-opt-0.23/OMNIS_AI조건비교.html`〕 · [검사와 결정 근거](docs/implementation/BUILD-OPT.md) · Windows x64 정수 계산 체험판 〔별도 보관 · `output/build-opt-0.23/OMNIS_정수계산_Windows-x64.zip`〕

같은 요청을 짧게 설명했을 때 수정 성공이 32건에서 22건으로 줄었다. 기존 설명을 유지한 채 편집기에서 상세 검토표를 다시 만드는 방법을 시험했다. 계산에는 정수끼리 연산할 때 분모 처리를 생략하는 선택 옵션 `--exact-opt`를 추가했다.

## 필요한 기계어만 담고 AI가 찾은 위치 확인하기 · 10-2-2-4 / 2-3-1-69

`--exact-small`은 정확 연산에 쓰이는 명령을 따라가 필요한 부분만 담는다. AI 검토 화면에서는 결과는 맞았지만 조건을 다르게 이해한 사례를 확인할 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_작은기계어와AI검토_0.23-dev.pdf`〕 · 검토 화면 〔별도 보관 · `output/build-small-0.23/OMNIS_AI위치검토.html`〕 · Windows x64 계산 체험판 〔별도 보관 · `output/build-small-0.23/OMNIS_작은기계어_Windows-x64.zip`〕 · [검사와 한계](docs/implementation/BUILD-SMALL.md)

## AI가 위치를 설명하고 옴니스가 찾기 · 2-3-1-68

“오른쪽에서 세 번째”를 원본에 연결하는 방식을 두 로컬 모델로 시험했다. 조건 전달 방식은 36회 중 26회 정확히 수정했고 모델 응답은 느려졌다. 실험용 기능이며 원본을 자동으로 고치지 않는다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI위치조건실측_0.23-dev.pdf`〕 · [세 방식 144회와 Python 대조](docs/implementation/SLOT-QUERY.md)

## 정확한 분수와 큰 정수 · 10-2-2-3

1/6과 1/3을 더하면 기계어로도 1/2이다. 일반 실행기의 4,096자리 경계 오류도 고쳤다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_정확한분수와큰정수_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-rational-0.23/OMNIS_정확한분수와큰정수_Windows-x64.zip`〕 · [시험과 한계](docs/implementation/BUILD-EXACT.md) · [AI 편집 방식과 비용](docs/implementation/AI-EDIT-REVIEW.md)

## 정수 나머지와 한 문장 안의 호출 선택 · 10-2-2-2 / 2-3-1-66

252와 105의 최대공약수를 일반 실행기와 기계어 시험 보드에서 비교한다. 한 문장에 같은 숫자가 네 번 나와도 두 번째 호출의 입력 하나만 고쳐 볼 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_정수나머지와기계어검증_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-rem-0.23/OMNIS_정수나머지와기계어검증_Windows-x64.zip`〕 · [검사 수치와 한계](docs/implementation/BUILD-REM.md) · AI 호출 선택 96회 〔별도 보관 · `output/pdf/OMNIS_AI호출선택실측_0.23-dev.pdf`〕

## 입력 검사와 바로 선택 · 10-1-3-35 / 2-3-1-65

아홉 신호 중 처음과 끝의 상태만으로 포장 결과를 기다릴지 정한다. 이미 고른 문장은 후보 목록을 다시 열지 않고 그곳만 미리 볼 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_입력검사와바로선택_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-demand-0.23/OMNIS_입력검사와바로선택_Windows-x64.zip`〕 · [측정과 한계](docs/implementation/BUILD-DEMAND.md)

## 반복 입력과 문장 선택 · 10-1-3-34 / 2-3-1-64

같은 조건을 다시 읽으면 값이 유지된 구간을 추적한다. 실행 합계가 같아도 두 문장 중 고른 한 곳만 바꾼 후보를 만들 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_반복입력과문장선택_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-reread-0.23/OMNIS_반복입력과문장선택_Windows-x64.zip`〕 · [측정과 한계](docs/implementation/BUILD-REREAD.md) · AI 120회 실측 지도 〔별도 보관 · `output/pdf/OMNIS_AI문장선택실측_0.23-dev.pdf`〕 · [Python 대조](docs/implementation/LOCATION-TRIAL.md)

## 조건과 작업 확인 · 10-1-3-33 / 2-3-1-63

‘모름 그리고 거짓’은 거짓이다. 한글과 영어 조건식을 결합해도 어떤 작업을 기다리는지 검사한다. 틀린 제안은 읽은 장수 하나로 다시 찾을 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_조건과작업확인_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-logic-0.23/OMNIS_조건과작업확인_Windows-x64.zip`〕 · [측정과 한계](docs/implementation/BUILD-LOGIC.md)

## 반복 계산과 작업 선택 · 10-1-3-32 / 2-3-1-62

16,384회 덧셈 뒤의 기다림을 검사한다. 포장 문장을 직접 골라 원본을 유지하고 한 곳을 수정할 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_반복계산과작업선택_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-shifts-0.23/OMNIS_반복계산과작업선택_Windows-x64.zip`〕 · [측정과 한계](docs/implementation/BUILD-SHIFTS.md)

## 작업표를 127번 맞바꾸면 어느 표가 앞에 남을까? · 10-1-3-31 / 2-3-1-61

마지막 값의 출처를 옴니스로 계산한다. 128×128회 반복 뒤의 기다림을 검사하고, AI의 첫 추천을 새 문항으로 시험했다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_반복과작업표_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-transfer-0.23/OMNIS_반복과작업표_Windows-x64.zip`〕 · [규칙과 실측](docs/implementation/BUILD-TRANSFER.md)

## 한 번만 바꿀까, 매번 바꿀까? · 2-3-1-60 / 10-1-3-30

수정 범위를 먼저 정하고, 이전에 읽은 표와 문장 위치가 맞을 때 새 후보를 만든다. 다른 작업의 큰 반복문에서 검사가 중단돼도 독립된 누락을 알려 준다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_범위선택과분리검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-isolation-0.23/OMNIS_범위선택과분리검사_Windows-x64.zip`〕 · [사용법과 실측](docs/implementation/BUILD-ISOLATION.md)

## 같은 문장에서 두 번 시작하고 한 번만 확인한다면 · 10-1-3-29 / 2-3-1-59

포장 작업을 반복하며 실제로 읽힌 표를 구분한다. 수정할 위치와 적용 범위를 확인해 새 후보 파일을 만든다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_반복작업과수량수정_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-routes-0.23/OMNIS_반복작업과수량수정_Windows-x64.zip`〕 · [회차별 경로와 AI 수정 시험](docs/implementation/BUILD-ROUTES.md)

## 저장 결과를 놓치는 곳 찾기 · 10-1-3-28 / 2-3-1-58

작업표를 여러 함수에 건넨 뒤 어디에서 기다리고, 어느 갈래에서 그냥 끝나는지 실행 전에 확인한다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_실행전작업표검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-flowcheck-0.23/OMNIS_실행전작업표검사_Windows-x64.zip`〕 · [AI 조회 비용과 Python 대조](docs/implementation/BUILD-FLOWCHECK.md)

## 작업표를 건네면 책임도 넘어갈까? · 10-1-3-27 / 2-3-1-57

작업표를 여러 함수에 넘겼을 때 누가 결과를 읽었는지, 취소를 누가 시작했는지 확인한다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_작업표와취소사유_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-duty-0.23/OMNIS_작업표와취소사유_Windows-x64.zip`〕 · [선택 검사와 AI 시험](docs/implementation/BUILD-DUTY.md)

## 저장에 실패했는데 왜 성공일까? · 10-1-3-26 / 2-3-1-56

저장을 맡긴 뒤 결과까지 확인했는지 살펴본다. 모듈 안에서 기다릴 수 있는 두 문장 중 실제로 어느 쪽을 지났는지도 볼 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_작업결과와모듈검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-audit-0.23/OMNIS_작업결과와모듈검사_Windows-x64.zip`〕 · [실행과 AI 비용 비교](docs/implementation/BUILD-AUDIT.md)

## 일반 배송비만 3,500원으로 · 2-3-1-55 / 10-1-3-25

주문을 복사할 때 원래 배송비가 어디까지 이어지는지 확인한다. 결제 후 주소 확인에 실패하면 어떤 결과가 사라지는지도 볼 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_배송비와입력검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-stages-0.23/OMNIS_배송비와입력검사_Windows-x64.zip`〕 · [사용법과 Python·AI 비교](docs/implementation/BUILD-STAGES.md)

## 좌석은 B12인데 결제는 실패했다면? · 10-1-3-24 / 2-3-1-54

예약 결과를 두 번 복사한 뒤 결제와 좌석을 각각 확인한다. 옴니스가 실행 전에 막는 누락과, 새 검토 명령으로 찾아볼 비교를 직접 실행해 볼 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_예약확인과실패검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-records-0.23/OMNIS_예약확인과실패검사_Windows-x64.zip`〕 · [실행 안내와 AI 비용 대조](docs/implementation/BUILD-RECORDS.md)

## 배달 주문만 25분으로 · 10-1-3-23 / 2-3-1-53

같은 값을 세 번 계산해도 어느 주문에 쓰이는지 찾아 배달 시간만 바꾼다. 실패한 주문을 교체할 때 사유를 보존하는 예제도 실행한다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_주문시간과목록검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-collections-0.23/OMNIS_주문시간과목록검사_Windows-x64.zip`〕 · [안내서와 시험 결과](docs/implementation/BUILD-COLLECTIONS.md)

## 독주가 끝난 뒤에만 조명을 바꾸려면? · 10-1-3-22 / 2-3-1-52

같은 대기 조명 세 곳에서 독주 다음 한 곳만 찾아 밝기를 10에서 25로 바꾼다. 처리하지 않은 결과가 남은 채 반복을 중단하는 예제도 확인한다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_공연조명과결과검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-results-0.23/OMNIS_공연조명과결과검사_Windows-x64.zip`〕 · [예제와 AI 비교](docs/implementation/BUILD-RESULTS.md)

## 0도와 값 없음은 어떻게 다를까? · 10-1-3-21 / 2-3-1-51

센서가 측정한 0도, 값 없음, 미확인, 조회 실패를 구별한다. 옴니스로 작성한 검사기가 빠진 경우와 겹친 경우를 찾는다. 체험판에서는 미확인일 때만 다시 조회할 간격을 바꾼다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_센서재조회와갈래검사_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-cases-0.23/OMNIS_센서재조회와갈래검사_Windows-x64.zip`〕 · [예제와 AI 비교](docs/implementation/BUILD-CASES.md)

## 두 번째 회복만 바꾸려면? · 10-1-3-20 / 2-3-1-50

게임에서 같은 회복 문장을 두 번 실행하면 그 문장을 바꿨을 때 두 회복이 함께 달라진다. 두 번째 예제는 회차를 직접 세어 둘째 회복만 바꾼다. 옴니스로 작성한 검사기가 반환, 중단, 건너뜀과 다음 문장의 관계를 판정한다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_게임체력과실행경로_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-paths-0.23/OMNIS_게임체력과실행경로_Windows-x64.zip`〕 · [두 예제와 검증 결과](docs/implementation/BUILD-PATHS.md)

## 주문을 복사하면 무엇이 남을까? · 10-1-3-19 / 2-3-1-49

주문을 복사하면서 수량만 바꾸면 할인은 그대로 남는다. 체험판에서는 사본 수량을 6개로 고정하고 배송비를 0원으로 바꾼다. 공통 설정을 바꾼 뒤에도 사본 결제액은 5,500원이다. `edit-members`로 두 곳을 함께 지정하고 `verify-members`로 원본에서 다시 만들어 비교한다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_주문복사와필수입력_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-fills-0.23/OMNIS_주문복사와필수입력_Windows-x64.zip`〕 · [사용법과 시험 결과](docs/implementation/BUILD-FILLS.md)

## 결승 점수만 바꾸기 · 2-3-1-48 / 10-1-3-18

수정할 문장의 번호를 몰라도 `find-reads`로 값을 받는 함수나 묶음의 이름을 따라갈 수 있다. 예선과 결승에 모두 ‘점수’가 있어 세 곳이 나오면 체험판은 변경을 보류한다. 결승으로 좁힌 뒤 두 곳을 고치고 공통 설정을 바꿔도 결승은 97점으로 남는다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_결승점수와입력찾기_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-members-0.23/OMNIS_결승점수와입력찾기_Windows-x64.zip`〕 · [사용법과 AI 응답 72개 검증](docs/implementation/BUILD-MEMBERS.md)

## 두 경기의 점수를 한 번에 바꾸기 · 2-3-1-47 / 10-1-3-17

연습과 본편에 같은 이름의 함수와 묶음이 있어도 구분한다. `edit-reads`로 처음 원본에서 바꿀 자리를 모두 찾고, `verify-reads`로 후보 전체를 대조한다. 첫째는 70점으로 고정하고 둘째만 설정을 따라가게 했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_세경기와동시수정_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-space-0.23/OMNIS_세경기와동시수정_Windows-x64.zip`〕 · [구현과 검증 결과](docs/implementation/BUILD-SPACE.md)

## 낮의 가운데 조명만 바꾸기 · 2-3-1-46 / 10-1-3-16

낮과 밤 모두 ‘기본’과 ‘권장’을 쓴다. 낮의 가운데 조명을 권장 설정에 연결하면 설정이 60에서 55로 바뀔 때 따라가고, 60을 직접 적으면 그대로다. 옴니스가 각 이름의 선언을 고르고 `verify-read`로 한 자리만 달라졌는지 확인할 수 있다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_세조명과이름연결_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-names-0.23/OMNIS_세조명과이름연결_Windows-x64.zip`〕 · [모델 응답 72개와 빌드 검증](docs/implementation/BUILD-NAMES.md)

## 입장권 한 장만 고치기 · 2-3-1-45 / 10-1-3-15

두 번째 입장권을 할인가에 연결하는 경우와 8,000원으로 고정하는 경우를 비교한다. 지금은 같은 가격이지만 이후 할인가가 7,000원이 되면 결과가 달라진다. 독립 도구에서 `impact --read`로 한 자리와 선언의 변경 범위를 살피고 `--why`로 주함수까지의 연결을 따라갈 수 있다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_입장권과변경범위_0.23-dev.pdf`〕 · Windows x64 체험판 〔별도 보관 · `output/build-impact-0.23/OMNIS_입장권과변경범위_Windows-x64.zip`〕 · [사용법과 검증 기록](docs/implementation/BUILD-IMPACT.md)

## 조회한 연락처가 없을 때와 확인할 수 없을 때 · 10-1-3-14 / 2-3-1-44

연락처와 오류 양쪽에 모두 ‘정보’가 있다. `inputs` 명령에 `성공/확인/있음`을 지정하면 연락처 쪽 선언만 찾아낸다. Windows 실행 도구에서 바로 조회하고 별도 후보에 이름 변경을 적용할 수 있다. 식 안에 직접 쓴 자료형과 계산 결과도 따로 조회할 수 있다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_연락처조회와입력경로_0.23-dev.pdf`〕 · Windows x64 도구와 예제 〔별도 보관 · `output/build-annotations-0.23/OMNIS_연락처조회와입력경로_Windows-x64.zip`〕 · [사용 방법과 검증 기록](docs/implementation/BUILD-ANNOTATIONS.md)

## 같은 이름의 두 좌표를 구별하기 · 10-1-3-13 / 2-3-1-43

두 곳에 똑같이 `종류:좌표`라고 적어도 `locate --type`으로 각각 어느 선언을 가리키는지 확인할 수 있다. 화면 좌표의 이름을 바꿔도 공간 좌표는 그대로다. AI에게 대상을 고르게 한 108회 시험과 함수·모듈로 직접 지정한 9건을 비교했다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_자료형과두좌표_0.23-dev.pdf`〕 · Windows x64 도구와 예제 〔별도 보관 · `output/build-types-0.23/OMNIS_자료형과두좌표_Windows-x64.zip`〕 · [실행 방법과 검증 기록](docs/implementation/BUILD-TYPES.md)

## 40과 39 + 1을 다르게 고치기 · 10-1-3-12 / 2-3-1-42

한영 병기와 생략된 표지를 포함해 옴니스가 문장의 속성을 찾는다. `locate --field`로 값만 읽을 수 있다. 숫자 하나일 때만 1을 더하는 시험에서 값만 보자 Llama의 정답은 4/12에서 9/12로 늘고, Qwen은 10/12에서 9/12로 줄었다. 문장 전체 보기를 유지했다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_문장속성과AI편집_0.23-dev.pdf`〕 · Windows x64 도구와 기본점수 예제 〔별도 보관 · `output/build-fields-0.23/OMNIS_속성읽기_Windows-x64.zip`〕 · [AI 96회·Python 대조와 빌드 검증](docs/implementation/BUILD-FIELDS.md)

## 같은 ‘함수’가 문법이기도 하고 이름이기도 하다면 · 10-1-3-11

옴니스가 낱말을 분리하고 선언 이름을 찾아 빌드 도구에 넘긴다. 여러 줄에 걸친 문자열과 한영 병기를 읽고, 같은 문장이 다른 곳에 나타나도 각각의 위치와 이름 연결을 유지한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_낱말과선언이름_0.23-dev.pdf`〕 · Windows x64 도구와 예제 〔별도 보관 · `output/build-words-0.23/OMNIS_낱말과선언_Windows-x64.zip`〕 · [긴 글자 처리와 편집 비용](docs/implementation/BUILD-WORDS.md)

## 세 줄에 걸친 문장을 찾아 빌드하기 · 10-1-3-10

옴니스로 작성한 판독기가 여러 줄에 걸친 문장을 찾아 뒤에 적힌 부모 함수와 연결한다. 같은 위치표에서 문장 번호나 고정 ID로 원하는 부분만 조회할 수 있다. Windows 예제에서는 원본이 42, 한 문장만 고친 후보가 43을 반환한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_문장위치와독립빌드_0.23-dev.pdf`〕 · Windows x64 도구와 원문 〔별도 보관 · `output/build-layout-0.23/OMNIS_문장위치_Windows-x64.zip`〕 · [조회·빌드 비용과 검증 범위](docs/implementation/BUILD-LAYOUT.md)

## 같은 이름의 센서 함수 중 연료 쪽만 고치기 · 2-3-1-41 / 10-1-3-9

두 함수가 같은 값을 반환해도 어느 선언이 직접 쓰는지 구별할 수 있다. ‘연료눈금이 쓰는 변환’은 이름을 바꾸고, ‘함께보기가 쓰는 변환’은 두 개여서 보류한다. 실행 도구 안에서 조회·수정·빌드까지 수행한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_센서함수와직접참조_0.23-dev.pdf`〕 · Windows 예제 ZIP 〔별도 보관 · `output/operator-referrers-0.23/OMNIS_센서편집_Windows-x64.zip`〕 · [두 모델 비교와 실행 방법](docs/implementation/OPERATOR-REFERRERS.md)

## AI가 고른 판본을 확인하고 독립 도구로 실행하기 · 2-3-1-40 / 10-1-3-8

함수 이름을 바꾸려면 AI가 읽었던 판본을 함께 보낸다. 후보를 검증할 때 쓰는 Windows 도구는 이제 Python 없이 프로그램을 컴파일하고 실행한다. 배포한 도구로 생성기와 검사기를 두 번 다시 만들어 처음과 같은 바이트를 얻었다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI편집검증과독립빌드_0.23-dev.pdf`〕 · Windows x64 실행 도구 〔별도 보관 · `output/standalone-build-0.23/OMNIS_독립빌드_Windows-x64.zip`〕 · [AI 비용 대조와 실행 방법](docs/implementation/STANDALONE-BUILD.md)

## 같은 패드 코드를 AI가 고치고 회로가 실행하기 · 2-3-1-39 / 10-1-3-7

AI에게 “네 칸을 부호 있는 방향으로 읽는 함수”를 찾아 고치게 했다. 선택 번호를 표시한 보기에서는 검토 과제 6건을 모두 마쳤고 성공당 550모델 토큰을 썼다. 패드 입력 2,048개에서 옴니스 실행과 생성 회로의 결과도 일치했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_패드방향과세실행경로_0.23-dev.pdf`〕 · [Python 대조·실행 예제와 남은 작업](docs/implementation/WIDTH-CONTRACTS.md)

## 함수 이름을 몰라도 계산의 뜻으로 고칠 수 있을까 · 2-3-1-38 / 10-1-3-6

여덟 칸 조명에서 ‘정수 두 개를 나눠 분수를 반환하는 함수’를 찾아 이름을 고쳐도 같은 호출이 정확히 1/2을 돌려준다. AI가 번호만 고르는 방식은 새 과제에서 옴니스 3/6, 함수별 상세 보기에서는 4/6을 맞혔다. 72시행의 실패·재시도·Python 대조 결과와 실제로 열어볼 원본·후보를 함께 제공한다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_조명의절반과한칸_0.23-dev.pdf`〕 · [설계 결정과 재현 방법](docs/implementation/OPERATOR-TYPES.md)

## 미등록과 0점은 어떻게 구별할까 · 10-1-3-5 / 2-3-1-37

`[목록.조회([],1), 있음(0), 없음]`을 실행하면 **[없음, 있음(0), 없음]**이다. 옴니스는 같은 목록의 0점에서 빈 목록의 자료형을 알아낸다. AI는 지정한 문장에서 이 판단의 근거를 읽을 수 있다. 실제 모델로 한 문장 보기를 비교하고, Python을 포함한 기존 편집 실험과 적용 범위를 대조했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_빈목록과0점_0.23-dev.pdf`〕 · [판단 근거와 검증 기록](docs/implementation/CONTEXT-TYPES.md)

## 본선과 예선에 모두 ‘점수’ 함수가 있다면 · 10-1-3-4

본선과 예선 규칙으로 같은 선수를 계산하면 17점과 14점이다. 옴니스가 실제 빌드에서 호출할 모듈과 입력 자리를 정한다. 외부 패키지 두 개가 같은 이름을 써도 구별했고, 고정 주소로 비공개 함수를 부른 요청은 거절했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_본선과예선의점수_0.23-dev.pdf`〕 · [실행 명령과 검증 결과](docs/implementation/CALL-CONTRACTS.md)

## AI가 같은 이름의 두 점수 중 하나만 고칠 때 · 2-3-1-35 / 10-1-3-3

선택한 문장에서 실제 컴파일러가 찾은 선언을 조회하고 그 주소로 이름을 바꿀 수 있다. 2·24·97함수 보상 예제의 이름 변경에서 전체 보기와 한 문장 보기 모두 6건씩 성공했다. 성공당 모델 토큰은 옴니스 1,875.7 → 373.7, Python 623.7 → 170.0이었다. 대상과 새 이름을 확정한 직접 편집도 두 언어에서 검증했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_옴니스가찾은두점수_0.23-dev.pdf`〕 · [AI 24시행과 자체 컴파일러 검증](docs/implementation/LOCAL-CONTRACTS.md)

## 한 갈래를 고치는 AI와 실행 순서를 만드는 옴니스 · 2-3-1-34 / 10-1-3-2

AI가 잘못 고른 행에만 단서를 주는 선택 기능을 추가했다. 같은 첫 입력을 사용한 여섯 시행에서 옴니스의 의존 조회는 4건에서 6건으로, Python의 구문 트리 조회는 4건에서 4건으로 끝났다. 라운드 프로그램에서는 참·거짓·모름의 실행 순서를 옴니스가 생성하고, 거짓 갈래의 문구만 수정한 뒤 고정 주소와 세 입력의 결과를 검증했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI편집과세갈래실행_0.23-dev.pdf`〕 · [제안별 판단·96시행·실행 방법](docs/implementation/CONTROL-FLOW-CODEGEN.md)

## 옴니스가 자신의 계산식을 실행 명령으로 바꾸기 · 10-1-3-1

경기를 치른 적이 없으면 승률을 나누기 전에 멈춘다. 옴니스가 이 평가 순서를 실행 명령으로 만들고, 같은 생성기의 소스를 두 차례 다시 컴파일했다. 세 세대의 실행 파일이 바이트 단위로 일치했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_스스로_계산식을_컴파일하기_0.23-dev.pdf`〕 · [실행 방법과 검증 범위](docs/implementation/EXPRESSION-CODEGEN.md)

## 패드 입력으로 고른 선수의 점수 · 10-1-2-7

경기와 연습 모두에 있는 ‘점수’ 중 경기의 읽기 함수가 가리키는 칸만 이름으로 찾아 고칠 수 있다. 패드 입력 2,048가지에서 경기 프로그램과 생성 회로를 대조했다. 파일이나 줄을 미리 주지 않은 편집은 두 모델과 Python 대조군에서 64시행으로 확인했다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_패드로고른선수_0.23-dev.pdf`〕 · [직접 실행과 검토 근거](docs/implementation/BIT-INFERENCE.md)

## 숫자로 고른 선수의 점수를 AI가 고칠 때 · 10-1-2-6

8비트에 257을 순환시켜 명단의 첫 선수를 고른다. 옴니스가 그 선수의 점수 선언을 찾아 이름을 고쳤고, 담기에서 발생하는 범위 오류도 보존했다. 두 모델이 같은 칸을 고치는 비용은 Python과 함께 48시행으로 측정했다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_숫자로고른선수의점수_0.23-dev.pdf`〕 · [AI 제안별 결정과 검증 결과](docs/implementation/FIXED-INFERENCE.md)

## 명단에서 꺼낸 점수는 누구의 것인가 · 10-1-2-5

선수와 팀이 모두 `점수` 칸을 가질 때, 옴니스가 목록의 원소를 확인해 선수의 칸만 찾는다. 그 칸을 `득점`으로 바꾼 패키지에서 선수 계산 21과 팀 점수 17을 확인했다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_명단에서꺼낸점수_0.23-dev.pdf`〕 · [실행과 검증 범위](docs/implementation/SOURCE-INFERENCE.md)

## 옴니스가 계산식을 읽는 법 · 10-1-2-4

옴니스가 직접 `선수.점수 + 보너스()`를 읽어 칸 읽기와 함수 호출을 구별한다. 식 1,888개를 대조하고 AI가 같은 선언을 받는지와 조회 시간을 확인했다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_계산순서를읽는옴니스_0.23-dev.pdf`〕 · [실행법과 검증 범위](docs/implementation/SOURCE-EXPRESSION.md)

## AI가 같은 이름의 칸을 고칠 때 · 2-3-1-31

홈과 원정의 ‘점수’ 중 선택한 선언을 찾고, 같은 문장에서 그 칸을 몇 번 읽는지 직접 조회할 수 있다. 두 모델의 실제 이름 변경에서 짧은 선언표와 한 칸 조회가 어떻게 다른지 비교했다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI가같은이름을고칠때_0.23-dev.pdf`〕 · [96시행과 기존 97함수 수치 재현](docs/implementation/AI-BINDING-VIEW.md)

## 경기의 보너스와 훈련의 보너스 · 10-1-2-3

`선수.점수 + 보너스()`에서 세 이름이 가리키는 선언을 옴니스로 찾는다. 경기 모듈의 보너스만 골라 이름을 바꾼 뒤 두 점수와 패키지의 모든 고정 주소를 확인했다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_이름이찾아가는선언_0.23-dev.pdf`〕 · [실행 예제와 현재의 자료형 추론 범위](docs/implementation/SOURCE-BINDING.md)

## ‘함수’는 명령일까, 내가 붙인 이름일까? · 10-1-2-2

`함수(function)`은 하나의 문장 종류이고, `input 이름:함수`의 마지막 단어는 사용자가 붙인 이름이다. 옴니스가 두 자리를 구분한다. 분해해서 쓴 이름을 찾고 고정 주소로 바꾼 뒤 문자열의 원래 바이트까지 대조했다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_문법과이름과글자_0.23-dev.pdf`〕 · [실행할 예제와 검사 범위](docs/implementation/SOURCE-LEXER.md)

## 옴니스가 자기 원문에서 한 문장을 찾기 · 10-1-2-1

예제의 반환문 `1-2`는 세 줄에 걸쳐 있고, 그 문장이 속한 함수 `1`은 그 뒤에 나온다. 옴니스가 원본에서 두 위치를 찾았다. 같은 문장들을 한꺼번에 조회하는 기능을 추가하고, 두 로컬 모델과 Python 대조군에서 수정 48시행의 성공·재시도·비용을 확인했다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_원문의문장과부모_0.23-dev.pdf`〕 · [예제·측정·자체 컴파일러 개발 순서](docs/implementation/SOURCE-LAYOUT.md)

## AI가 함수를 고르거나 멈출 때 · 2-3-1-30

같은 요청을 두 AI 모델과 Python 대조군에 주고, 정확히 끝낸 한 건에 들었던 토큰을 셌다. 공개 함수의 고정 주소와 입력 수는 선택한 판본에서 복원할 수 있다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI함수선택과중단_0.23-dev.pdf`〕 · [제안별 판단·결과와 사용법](docs/implementation/AI-FUNCTION-CHOICE.md)

## 실행 파일의 본문과 지문을 대조하기 · 10-1-1-3

512개 점수 함수를 호출하는 실행 파일을 301조각으로 읽고 본문의 지문을 확인했다. [실행 방법과 검사 범위](docs/implementation/OBC-ENVELOPE.md) · 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_실행파일본문검사_0.23-dev.pdf`〕

## 큰 파일을 한 조각씩 검산하기 · 10-1-1-2

옴니스 지문 검사기가 자신의 정규 패키지와 씨앗 실행 파일을 처음부터 끝까지 읽는다. 같은 명령에 줄바꿈 세는 함수를 연결할 수도 있다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_큰파일의지문_0.23-dev.pdf`〕 · [실행 예제와 검증 범위](docs/implementation/FOLD-FILE.md)

## AI가 공개 함수 세 개에서 하나를 고르기 · 2-3-1-29

결과 자료형을 한 번만 적으면 같은 공개 규격을 433토큰에서 408토큰으로 줄일 수 있다. 실제 모델의 성공은 8/10에서 7/10으로 바뀌어 기존 표기를 기본으로 두었다. 복사 가능한 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI공개함수의계약_0.23-dev.pdf`〕 · [여섯 제안의 판단과 재현 방법](docs/implementation/EXPORT-CONTRACT.md)

## 옴니스가 자기 실행 파일을 검사하기 · 10-1-1-1

옴니스로 만든 SHA-256(내용 지문) 도구로 파일이나 옴니스 실행 파일의 본문을 검사할 수 있다. 이전 파일 순서 검토의 원본과 수정본도 각자의 지문으로 대조했다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_자기실행파일의지문_0.23-dev.pdf`〕 · [실행과 크기별 한계](docs/implementation/BOOTSTRAP-HASH.md) · [옴니스 원문](src/bootstrap/파일지문.omni)

## 이번에는 파일을 뒤부터 읽기 · 2-3-1-28

첫 점수를 고치면서 파일의 두 표식을 거꾸로 읽도록 지정할 수 있다. 두 판본이 모두 ‘확인 완료’를 반환하는 프로그램에서도 요청한 파일 순서를 지켰는지 독립적으로 검사한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_원하는파일순서_0.23-dev.pdf`〕 · [실행·대조 시험](docs/implementation/FILE-ORDER.md) · [옴니스 예제](examples/files/표식검사순서.omni)

## 점수만 바꿨는데 파일을 거꾸로 읽는다면 · 2-3-1-27

두 후보 모두 `[9, 8]`을 돌려줘도, 파일을 읽는 순서가 `0 → 1`에서 `1 → 0`으로 바뀐 후보는 저장이 거절된다. 두 병렬 작업이 파일을 닫는 순서까지 같은 방식으로 확인할 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_파일동작을보존하는수정_0.23-dev.pdf`〕 · [직접 실행과 검증](docs/implementation/FILE-EFFECTS.md) · [옴니스 예제](examples/files/점수와읽기순서.omni)

## 두 경기가 열릴 때만 첫 점수를 고치기 · 2-3-1-26

한 경기에서는 `[5, 0]`을 보존하고 두 경기에서만 `[9, 5]`가 된다. 두 입력 중 어느 쪽에서 검토를 시작해도 같은 후보를 저장할 수 있다. AI가 보는 한 문장으로 실제 결과표가 복원되는지도 검사한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_조건부점수정정_0.23-dev.pdf`〕 · [사용법과 Python 대조](docs/implementation/GUARDED-CALLS.md) · 실행할 후보 〔별도 보관 · `output/guarded-calls-0.23/conditional.ons`〕

## 첫 경기만 9점으로 고치기 · 2-3-1-25

두 경기가 같은 함수를 써도 첫 경기의 호출에서만 정정 규칙을 적용할 수 있다. 실제로 첫 경기만 열면 `[9, 0]`, 추가 경기도 열면 `[9, 5]`가 된다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_첫경기만정정_0.23-dev.pdf`〕 · [실행 방법과 AI·Python 비교](docs/implementation/CALL-SITES.md) · [정정 함수](examples/collections/첫경기정정.omni)

## 추가 경기가 열려도 한 칸만 바뀔까 · 2-3-1-24

같은 함수에 `--arg 거짓`과 `--arg 참`을 전달해 두 점수판에서 같은 수정을 시험할 수 있다. 한 경기에서 통과한 후보가 두 경기에서는 다른 칸까지 바꾸면, 실패한 입력과 바뀐 칸을 보여 준다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_여러입력의수정범위_0.23-dev.pdf`〕 · [실행 예제와 검증 결과](docs/implementation/ENTRY-CASES.md)

## 마지막 점수만 고칠까, 기본점수를 바꿀까 · 2-3-1-23

점수표 `[5, 5, 8, 5]`의 마지막 5를 9로 바꿀 때, 그 칸만 고치면 `[5, 5, 8, 9]`, 공유 기본점수를 고치면 `[9, 5, 12, 9]`가 된다. 이제 두 후보를 같은 입력으로 실행해 차이를 먼저 보고 하나를 저장할 수 있다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI수정범위_0.23-dev.pdf`〕 · [사용법·72회 모델 시험·설계 판단](docs/implementation/MEMBER-EDIT-SCOPE.md) · [실행할 예제](examples/collections/공유점수.omni)

## 배열에서 고른 숫자가 어느 선언에서 왔을까 · 2-3-1-22

세 칸의 값이 `배열[5, 8, 5]`다. 오른쪽 5를 고르면 왼쪽 5와 구별되는 원래 선언과 기준 판본을 볼 수 있다. 배열은 첫 칸을 0으로, 일반 목록은 1로 센다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI배열한칸_0.23-dev.pdf`〕 · [실제 편집 비용과 여섯 제안의 판단](docs/implementation/ARRAY-ORIGINS.md) · [고정 배열 예제](examples/collections/세칸배열.omni)

```powershell
.\build\omnis.exe result-at .\examples\collections\세칸배열.omni --member 2
python -X utf8 experiments/ai_view/operand_history.py output/fixed-arrays-0.23/three.jsonl --member 2 --constant-origin output/fixed-arrays-0.23/three.ons
```

## 원본을 보관하고 점수 한 칸 고치기 · 5-1-1-1

`목록.교체([5,7],2,8)`을 실행하면 `있음([5,8])`이 나온다. 전반 점수표를 가지고 있던 사람은 계속 `[5,7]`을 본다. 두 칸짜리 점수표에 세 번째 점수를 고치라고 하면 `없음`이다. 영어 표기는 `list.replace`다. [실행할 예제](examples/collections/득점정정.omni) · [교체 규칙과 검증](docs/implementation/LIST-REPLACE.md)

## 점수판에서 후반 원정 점수만 읽기 · 2-3-1-21

전반 홈과 원정은 각각 5점이다. 후반 원정은 원정의 5점에 2점을 더해 7점이 됐다. 실행 결과에서 한 칸을 고르거나 그 점수가 어느 줄에서 왔는지 펼칠 수 있다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_점수판의한칸_0.23-dev.pdf`〕 · [사용법과 검증](docs/implementation/MEMBERS.md)

```powershell
.\build\omnis.exe result-at .\examples\records\두팀점수.omni --member 2 --member 원정
```

## 계산식의 왼쪽과 오른쪽은 어디서 왔을까 · 2-3-1-20

파일에서 S, I, S를 차례로 읽는 예제다. 두 번째 위치는 `0 + (5 - 2)`다. `trace-operands`는 0을 넣은 분기와 5, 2를 넘긴 호출을 찾는다. 저장한 실행 기록에서는 원하는 항만 다시 펼칠 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_계산식의출처_0.23-dev.pdf`〕 · [실행과 검증](docs/implementation/OPERANDS.md)

## 이번 읽기에 쓰인 값은 어디서 왔을까 · 2-3-1-19

같은 문장이 파일을 세 번 읽는다. 새 규격일 때만 첫 바이트를 읽고, 옛 규격일 때는 파일 끝에 닿는다. `trace-value`로 위치 변수를 지켜보면 어느 대입이 첫째·둘째·셋째 읽기에 쓰였는지 볼 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_실제로읽은대입_0.23-dev.pdf`〕 · [예제와 검증](docs/implementation/VALUE-WATCH.md)

```powershell
python -X utf8 experiments/ai_view/value_history.py output/value-watch-0.23/branch.watch.jsonl --file-state end --occurrence 2 --artifact output/value-watch-0.23/branch.ons
```

## 한 곳을 고치면 어디까지 바뀔까 · 2-3-1-18

본문과 색인이 같은 위치 8을 읽고 있다. 색인 읽기만 위치 0으로 바꾸면 두 표식은 `[65, 73]`, 공통 선언을 바꾸면 `[97, 73]`이다. 옴니스는 값을 전달한 선언, 같은 값을 읽는 다른 문장, 호출별 인자를 보여준다. 원하는 범위를 고르면 후보를 따로 만들어 입력 두 개로 다시 실행한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_값의출처와수정범위_0.23-dev.pdf`〕 · [사용법과 AI·Python 비교](docs/implementation/VALUE-FLOW.md)

```powershell
python -X utf8 experiments/ai_view/file_sites.py output/value-flow-0.23/shared.jsonl --state end --artifact output/value-flow-0.23/shared.ons --choices
```

## 어느 문장이 파일 끝을 읽었는지 찾기 · 2-3-1-17

본문과 색인을 함께 읽는 프로그램이 `[있음(65), 없음]`을 반환했다. 실행기에 입력 순서와 원문 위치를 기록하게 하면, 파일표 번호를 몰라도 색인을 위치 8에서 읽은 문장 `1-7`을 찾을 수 있다. 이 예제의 새 색인 규격은 첫 바이트에 표식 73을 둔다. 위치 0으로 고친 후보는 `[있음(65), 있음(73)]`을 돌려준다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_파일끝에서원문까지_0.23-dev.pdf`〕 · [실행·수정 명령과 검증](docs/implementation/FILE-SITES.md)

```powershell
python -X utf8 experiments/ai_view/file_sites.py output/file-sites-0.23/marker.jsonl --state end --artifact output/file-sites-0.23/marker.ons
```

## AI가 같은 실행에서 파일 두 개를 구분하기 · 2-3-1-16

파일표 2가 4,096바이트를 읽는 동안 파일표 3은 메모리가 가득 차서 대기했다. 아래 조회는 3번이 실제로 전달한 양, 공간 부족으로 거절된 횟수와 근거 줄을 알려준다. 두 표가 같은 조각 예산을 쓰는 프로그램은 `--chunk-bytes`로 실행할 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI조회와조각예산_0.23-dev.pdf`〕 · [제안 A–F의 채택 여부와 실측](docs/implementation/CHUNK-BUDGET.md)

```powershell
python -X utf8 experiments/ai_view/file_lifetime.py output/chunk-budget-0.23/two-readers.jsonl 3 --chunks
./build/omnis.exe run ./examples/files/조각전달.omni --read-file ./examples/files/인사.txt --chunk-bytes 4144
```

## 파일을 조각으로 보내고 AI로 결과 조회하기 · 7-2-3-2

4,097바이트 파일을 읽으면 4,096바이트, 1바이트, 파일 끝 순서로 봉투가 도착한다. 중도 오류와 수신 취소도 따로 조회할 수 있다. 아래 예제 파일의 순서 검사값은 42,040이다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI조회와파일조각_0.23-dev.pdf`〕 · [같은 모델에서 전체 기록과 선택 조회의 비용](docs/implementation/FILE-CHUNKS.md)

```powershell
./build/omnis.exe run ./examples/files/조각전달.omni --read-file ./examples/files/인사.txt
```

## 게임 입력 한 묶음을 보내기 · 7-2-3-1

좌표와 버튼 상태를 같은 순간의 표본으로 전달할 수 있다. 예제는 가로 `-12`, 세로 `34`, 버튼 `모름`, 압력 `없음`을 한 번에 받는다. 이 64비트 실행기에서 연결 칸 예산을 776바이트로 주면 성공하고, 775바이트면 송신 작업을 시작하기 전에 공간 부족을 돌려준다. [게임 입력 예제](examples/tasks/게임입력전달.omni) · [메모리와 취소의 실행 규칙](docs/implementation/CHANNEL-RECORDS.md)

```powershell
./build/omnis.exe run ./examples/tasks/게임입력전달.omni --channel-bytes 776
```

## 두 작업이 값을 한 번씩 주고받기 · 7-2-1

한 칸에 3과 4를 차례로 보내면 수신 작업이 더해서 `성공(7)`을 돌려준다. 상대가 받기 전에 취소되면 접수된 값이 칸에 남아 한 번 회수할 수 있다. 직접 전달을 선택하면 양쪽이 만난 순간 값이 수신 작업으로 넘어간다. [송수신과 취소](docs/implementation/CHANNELS.md) · AI로 선택한 연결 조회 〔별도 보관 · `docs/implementation/CHANNELS.md#2-3-1-14--ai가-같은-연결을-조회할-때`〕

```powershell
./build/omnis.exe run ./examples/tasks/한칸전달.omni
```

## 준비 작업이 연 파일을 호출자가 이어서 읽기 · 5-2-2-2

호출자가 `파일.여기서받기()`로 인수권을 주면, 준비 구역이 `파일.읽기넘기기(읽기표,받을곳)`로 닫을 책임을 넘길 수 있다. 예제에서 준비가 끝난 뒤 호출자가 첫 바이트 `79`를 읽고 파일을 닫는다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_파일인계와작업예산_검토_0.23-dev.pdf`〕 · 수명·실패 규칙 〔별도 보관 · `docs/implementation/FILES.md#5-2-2-2--읽기표와-닫을-책임을-함께-넘기기`〕 · [예제](examples/files/읽기인계.omni)

```powershell
./build/omnis.exe run ./examples/files/읽기인계.omni --read-file ./examples/files/인사.txt
```

## 사용자가 건넨 파일 한 개 읽기 · 5-2-2-1

읽을 파일을 고르면 프로그램이 첫 바이트를 읽고 구역이 끝날 때 읽기표를 반납한다. 예제 파일은 `O`로 시작하여 `성공(성공(있음(79)))`가 나온다. 빈 파일이면 안쪽 값은 `없음`이다. [읽기권한과 반납 지도](docs/implementation/FILES.md) · [실행 예제](examples/files/첫바이트.omni)

```powershell
./build/omnis.exe run ./examples/files/첫바이트.omni --read-file ./examples/files/인사.txt
```

**현재 개발판은 0.23.0-dev다.** `작업.정리등록`은 구역이 끝날 때 호출할 함수와 지금의 입력값을 맡긴다. 구역에 속한 계산이 끝나면 마지막에 등록한 정리부터 실행한다. 정리가 실패해도 앞서 등록한 정리를 이어간다. 정상 종료·실패·취소·작업 예산 소진의 실행 기록을 확인할 수 있다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_정리등록_검토_0.23-dev.pdf`〕 · 실행 규칙 〔별도 보관 · `docs/implementation/TASKS.md#7-1-2-4--구역이-끝날-때-정리하기`〕 · [옴니스 예제](examples/tasks/정리순서.omni)

```powershell
./build/omnis.exe trace-tasks ./examples/tasks/정리순서.omni
```

**씨앗 실행기 0.22.0**은 같은 문법에서 한글·영어·병기와 명시형·간결형을 조합할 수 있다. 또한 문장 이동·삽입·삭제·반복 묶기와 표시용 연속 번호를 지원한다. 옴니스는 한글·영어 혼용 프로그램을 자체 바이트코드 파일로 만들어 원본 없이 실행할 수 있다. `run-ir`로 소스를 실행할 때는 시작 함수에서 호출할 수 있는 함수만 변환한다. 여러 판본을 차례로 비교할 때는 그대로인 함수의 명령을 다시 쓸 수 있다.

## AI에게 한 곳만 고쳐 달라고 할 때 · 2-3-1

실행 중 파스타 결과를 어느 문장에서 기다렸는지도 조회할 수 있다. `trace-waits`는 실제로 멈춘 순간과 결과를 읽은 순간을 원문 문장에 연결한다. 저장된 기록에서 작업표 하나의 답만 꺼내면 프로그램을 다시 실행할 필요가 없다. [저녁 준비 예제와 세 방식의 비용](docs/implementation/WAIT-SITES.md)

한 문장에서 같은 값을 두 번 읽으면 원하는 사용처 하나만 고를 수 있다. 읽기표 진단에서는 실제로 선택할 수 있는 보관함을 펼쳐 보고 수정 후보를 만들 수 있다. [참조 한 곳 수정 · 실행 예제와 두 모델의 결과](docs/implementation/REFERENCE-EDIT.md)

보관함에 든 읽기표를 복사하거나 다른 작업에 넘긴 뒤 어느 칸이 만료되는지 검사할 수 있다. AI용 보기는 확정 진단과 조건부 후보의 위치를 먼저 읽고 인계 근거를 펼친다. [한글 예제·전체 보고서와의 비용 비교](docs/implementation/READER-RECORDS.md)

파일을 넘긴 뒤 예전 사본을 다시 읽는 실수는 `review-readers`로 먼저 확인할 수 있다. [확정 진단과 조건부 검토 예제](docs/implementation/READER-REVIEW.md)

함수에서 파일을 열거나 다른 작업을 기다릴 수 있는지 목록으로 보고, 필요한 문장까지 호출 경로를 펼칠 수 있다. 라이브러리 후보에서 이 동작이 달라지면 검토할 소비자 문장을 알려 준다. [안내판 예제와 AI 측정](docs/implementation/EFFECTS.md)

여러 프로그램이 같은 라이브러리의 서로 다른 판본을 쓸 때는 `review-upgrade`로 후보 판본을 한 번에 검사할 수 있다. 동봉된 전광판·안내판 예제로 자료형 오류가 나는 프로그램과 그대로 연결되는 프로그램을 확인할 수 있다. [두 프로그램을 비교하는 예제](docs/implementation/UPGRADE-REVIEW.md)

공용 자료형을 고칠 때 `impact-linked`로 라이브러리와 소비자 프로그램의 사용처를 함께 찾을 수 있다. 경기 예제에서 점수를 직접 쓰는 소비자 문장은 `1-2 선수`다. [복사 가능한 조회 예제와 검토 지도](docs/implementation/LINKED-IMPACT.md)

**줄 번호를 몰라도 이름으로 찾을 수 있다.** 아래 첫 명령은 경기·훈련에 있는 두 보너스 함수와 각각의 소속을 보여 준다. 두 번째 명령은 경기 보너스의 2를 5로 바꾸고, 두 점수가 `[15, 30]`이 되는지 실행해 확인한 뒤 후보 패키지를 저장한다. 함수 안에 같은 정수가 여러 번 있으면 범위를 더 좁혀야 한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_이름으로찾아고치기_검토_0.23-dev.pdf`〕 · [검색부터 수정까지의 비용](docs/implementation/AI-DISCOVERY.md)

```powershell
./build/omnis.exe find ./examples/modules/점수.ons --name 보너스 --kind 함수
python -X utf8 experiments/ai_view/named_literal.py ./examples/modules/점수.ons ./build/경기보너스5.ons 보너스 2 5 --module 경기 --expect-output "[15, 30]"
```

실행 기록에서 어느 구역이 파일을 닫았는지 알고 싶으면 작업표 하나로 원본 사건을 조회할 수 있다. 대상과 질문이 정해졌다면 모델 없이 답과 근거 줄을 돌려준다. [실제 모델과 직접 조회 비교](docs/implementation/AI-TRACE.md) · 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI표현과실행조회_검토_0.23-dev.pdf`〕

숫자를 바꿀 줄을 선택하면 AI는 `{"new":5}`처럼 새 값만 답할 수 있다. 편집 도구가 선택 당시의 판본·고정 주소·옛값을 검증하고 별도 후보 파일을 만든다. 두 쪽 지도 〔별도 보관 · `output/pdf/OMNIS_AI선택편집_검토_0.23-dev.pdf`〕 · [Python 대조군과 실측 결과](docs/implementation/AI-SELECTED.md) · 실행 방법 〔별도 보관 · `experiments/ai_view/README.md#선택한-정수-한-곳`〕

이름 변경과 문장 이동에서는 사용자가 고른 줄을 그대로 맡길 수 있다. 경기와 훈련의 동명 칸을 구분하고, 두 문장을 순서대로 반복 밖으로 옮긴 뒤 원래 참조와 실행 결과를 검사한다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_이름과문장이동_검토_0.22.pdf`〕 · [두 모델의 결과와 결정](docs/implementation/AI-REFACTOR.md) · 재생할 예제 〔별도 보관 · `experiments/ai_view/README.md#이름-변경과-문장-이동`〕

AI가 기존 패키지의 필요한 선언을 보고, 줄 하나의 기존 값과 새 값을 제시하면 실행기가 별도 후보 파일에 적용한다. 같은 편집을 Python과 옴니스에 주고 실패와 재시도까지 포함해 비용을 측정했다. 두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_AI편집_검토_0.22.pdf`〕 · [설계 결정과 비교표](docs/implementation/AI-EDIT-REVIEW.md) · [직접 실행](experiments/ai_view/README.md)

## 화면을 닫을 때 어떤 일이 멈출까 · 7-1-2

`작업.구역`으로 시작한 화면이 실패하면 그 화면이 시작한 그림 작업에 취소를 요청한다. 그림 작업의 종료를 확인한 뒤 화면 결과가 전달된다. 구역 밖에서 시작한 작업에는 다음 실행 차례가 돌아온다.

```powershell
./build/omnis.exe run ./examples/tasks/화면닫기.omni
./build/omnis.exe trace-tasks ./examples/tasks/화면닫기.omni
```

두 쪽 검토 지도 〔별도 보관 · `output/pdf/OMNIS_작업구역_검토_0.22.pdf`〕 · 종료와 오류 처리 규칙 〔별도 보관 · `docs/implementation/TASKS.md#7-1-2-1--구역을-시작하고-닫는-규칙`〕

## 라면을 기다리는 동안 파스타 준비하기 · 7-1-1

`작업.시작`은 접수 결과를 돌려준다. 접수에 성공하면 작업표를 받는다. 라면과 파스타를 모두 시작해 두고, 부대찌개를 만들 때 라면표만 기다릴 수 있다. 이 예제는 분량을 정수로 계산한다.

```powershell
./build/omnis.exe run ./examples/tasks/저녁준비.omni
./build/omnis.exe trace-tasks ./examples/tasks/저녁준비.omni
```

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_작업과기다림_검토_0.21.pdf`〕 · [어휘와 실행 규칙](docs/implementation/TASKS.md) · 실제 작업 순서 〔별도 보관 · `output/seed-0.21-2026-12-07/저녁준비.trace.jsonl`〕

## 점수판이 이전 값을 기억하는 순간 · 15-1-2

두 번 득점하면 점수는 2, 직전 점수는 1이다. 기록할 순간에 두 칸 모두 이전 점수판을 읽는다. 같은 옴니스 함수로 일반 프로그램에서 값을 계산하거나, 클록 설정을 지정해 상태를 저장하는 회로를 만든다.

```powershell
./build/omnis.exe run ./examples/circuits/점수기록.omni
./build/omnis.exe sim-clock ./examples/circuits/점수기록.omni ./examples/circuits/점수기록.clock ./examples/circuits/점수기록.wave
```

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_상태회로_검토_0.20.pdf`〕 · [설정과 시간 규칙](docs/implementation/CLOCK.md) · 시점별 실제 출력 〔별도 보관 · `output/seed-0.20-2026-12-07/점수기록.trace.jsonl`〕

## 한 자리 덧셈을 회로로 만들기 · 15-1-1

세 입력은 두 숫자의 이번 자리와 이전 자리에서 올라온 올림이다. `1, 1, 0`을 넣으면 `0b10`이 나온다. 오른쪽의 0이 이번 자리의 답이고 왼쪽의 1이 다음 자리의 올림이다.

```powershell
./build/omnis.exe sim-circuit ./examples/circuits/한자리덧셈.omni 한자리덧셈 0b1 0b1 0b0
./build/omnis.exe build-circuit ./examples/circuits/한자리덧셈.omni 한자리덧셈 덧셈.v
./build/omnis.exe verify-circuit ./examples/circuits/한자리덧셈.omni 한자리덧셈 덧셈.v
```

두 쪽 회로 지도 〔별도 보관 · `output/pdf/OMNIS_조합회로_검토_0.19.pdf`〕 · [신호 규칙과 지원 범위](docs/implementation/CIRCUITS.md) · 생성한 회로 〔별도 보관 · `output/seed-0.19-2026-12-07/한자리덧셈.v`〕 · 독립 검증 기록 〔별도 보관 · `output/seed-0.19-2026-12-07/omnis-circuits.json`〕

## 불빛 네 칸 옮기기 · 3-2-3-5

`0b0011`은 오른쪽 두 칸이 켜진 네 칸의 비트열이다. 왼쪽으로 한 칸 옮기면 `성공(0b0110)`이다. 네 칸짜리를 네 칸 옮기려 하면 `실패("E_RANGE")`를 받는다. 유효한 이동에서도 바깥으로 밀린 비트는 버리고 빈 칸은 0으로 채운다.

```powershell
./build/omnis.exe run ./examples/circuits/불빛.omni
./build/omnis.exe run ./examples/circuits/불빛.omni 범위밖
./build/omnis.exe run ./examples/circuits/한자리덧셈.omni
```

마지막 예제는 논리 연산을 연결해 한 자리와 올림을 계산한다. 1과 1을 더하면 올림 1, 이번 자리 0이므로 `0b10`이다. 검증한 것은 프로그램의 계산 규칙이다.

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_비트열_검토_0.18.pdf`〕 · [문법과 검산](docs/implementation/BITS.md) · 0.18 기록 〔별도 보관 · `output/seed-0.18-2026-12-07/manifest.json`〕

## 255에 1을 더하면 · 3-2-3

`정수`로는 256이다. `무부호정수<8>`로는 0부터 255까지 담을 수 있다. 그 칸이 넘칠 때 어떻게 할지 [한 칸 예제](examples/numbers/한칸.omni)에서 골라 볼 수 있다.

```powershell
./build/omnis.exe run ./examples/numbers/한칸.omni
./build/omnis.exe run ./examples/numbers/한칸.omni 순환예제
./build/omnis.exe run ./examples/numbers/한칸.omni 포화예제
./build/omnis.exe run ./examples/numbers/한칸.omni 일반예제
```

위 순서대로 `실패("E_RANGE")`, `0`, `255`, `256`이다. 첫 줄의 실패는 프로그램이 받은 계산 결과다. 옴니스는 이 결과를 대조하거나 전파하거나 반환하도록 검사한다.

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_고정폭정수_검토_0.17.pdf`〕 · [사용법과 설계 이유](docs/implementation/FIXED.md) · 시험 기록 〔별도 보관 · `output/seed-0.17-2026-12-07/manifest.json`〕

## 프로세서용 기계어 만들기 · 10-2-2

[연속 득점](examples/rv64/연속득점.omni)의 다섯 점수는 10, 10, 30, 40, 50이다. 아래 명령은 미리 만든 파일을 자체 RV64 시험 보드에서 실행한다. 결과는 `140`이다.

```powershell
./build/omnis.exe run-rv64 ./output/seed-0.16-2026-12-06/연속득점.elf
```

새 파일을 직접 만들고 원본과 대조하는 방법도 있다. 파일이 이미 있으면 첫 명령은 거부한다. `verify-rv64`는 명령이 일치하면 계산을 실행하고, 실행 오류가 나면 원본 문장 번호를 붙인다.

```powershell
./build/omnis.exe build-rv64 ./examples/rv64/연속득점.omni ./build/내점수.elf
./build/omnis.exe verify-rv64 ./build/내점수.elf ./examples/rv64/연속득점.omni
```

외부 조립기·연결기 없이 RISC-V 기계어를 만든다. 이 파일은 옴니스 시험 보드의 주소·종료 규칙을 쓴다. Windows의 일반 실행 파일로 열 수 없다. 정수의 합·차·곱과 비교, 논리, 함수·조건·반복을 지원한다. 일반 정수에서 부호 있는 64비트를 넘는 중간 계산은 `E_RV_RANGE`로 멈춘다. 큰 정수와 분수는 일반 `run`으로 정확하게 계산할 수 있다.

검토 PDF 〔별도 보관 · `output/pdf/OMNIS_기계어_검토_0.16.pdf`〕 · [명령·파일 규격과 한계](docs/implementation/OM-RV1.md) · 검증 기록 〔별도 보관 · `output/seed-0.16-2026-12-06/manifest.json`〕

## 쓰지 않는 값의 메모리 되찾기 · 5-1-2

원본 목록은 그대로 두고 사본을 2,000번 바꾸는 예제 〔별도 보관 · `output/seed-0.14-2026-12-06/pressure14.omni`〕다. 이전 실행기로 만든 파일을 그대로 읽는다.

```powershell
./build/omnis.exe run ./output/seed-0.14-2026-12-06/pressure14.obc
```

결과 `1`은 마지막 사본에 원본보다 항목이 하나 더 있다는 뜻이다. 사용자가 이전 사본을 따로 보관하면 그 값도 유지한다. 실제로 필요한 값이 한도를 넘으면 `E_RESOURCE`로 중단한다.

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_메모리_검토_0.15.pdf`〕 · 검증 기록 〔별도 보관 · `output/seed-0.15-2026-12-06/manifest.json`〕 · [제안별 판단과 실측](docs/implementation/REPRESENTATION-REVIEW.md)

## 다른 패키지의 계산 가져오기 · 9-1-1

[시작 코드](examples/imports/시작.omni)는 [외부 패키지](examples/modules/점수.ons)의 `경기` 모듈을 `리그`라는 별명으로 쓴다. 미리 만든 실행 파일 〔별도 보관 · `output/seed-0.14-2026-12-06/리그.obc`〕은 점수 10에 보너스 2를 더해 `12`를 반환한다.

```powershell
./build/omnis.exe run ./output/seed-0.14-2026-12-06/리그.obc
```

다음은 프로젝트 폴더의 PowerShell에서 직접 연결하는 순서다. `리그.lock`과 `리그.obc`에는 아직 없는 파일 이름을 쓴다.

```powershell
$o = './build/omnis.exe'
$lib = './examples/modules/점수.ons'
$src = './examples/imports/시작.omni'
& $o exports $lib 경기
& $o lock ./리그.lock $lib 경기 리그
& $o link ./리그.obc ./리그.lock $src $lib
& $o verify-link ./리그.obc ./리그.lock $src $lib
& $o run ./리그.obc
```

- `exports`는 공개한 함수의 입력·출력과 묶음의 칸만 보여 준다. 고정 번호와 자료형의 연결을 보려면 끝에 `--ids`를 붙인다.
- `lock`은 패키지 고정 번호, 내용 지문, 모듈 이름, 별명을 [잠금 파일](examples/imports/점수.lock)에 기록한다. 경로는 기록하지 않는다. 모듈마다 `파일 소속 별명`을 반복한다. 공개 자료형이 다른 모듈에 속하면 그 소속도 지정한다.
- `link`는 호출하는 소스 하나와 각 외부 패키지 파일을 한 번씩 받는다. 패키지마다 판본과 공개 범위를 검사한 뒤 실행 파일에 필요한 명령을 담는다. 패키지가 바뀌면 오류가 난다. 새 판본을 사용하려면 변경을 검토하고 새 잠금 파일을 만든다.
- `imports 실행파일`은 내장된 잠금 내용을 읽는다. `verify-link`는 지정한 자료로 다시 만든 결과와 바이트까지 같은지 확인한다. 호출 소스의 파일 이름과 문장 위치도 비교에 포함된다. 두 명령 모두 제작자의 신원을 인증하지 않는다.

**이름 변경에 대비하려면** `bind`로 고정 번호를 붙인 소스를 저장하고 이후에는 그 파일을 연결한다. 별명이나 공개 선언의 이름이 바뀌더라도 번호와 접근 권한이 유지되면 같은 대상을 찾는다. `show-linked`에는 고정 번호와 외부 구현이 빠진다.

```powershell
& $o bind ./고정.omni ./리그.lock $src $lib
& $o show-linked ./리그.lock ./고정.omni $lib --lang ko --compact
```

현재는 직접 지정한 정규 패키지를 한 단계 연결한다. 외부 패키지가 또 다른 외부 패키지를 가져오는 방식, 원격 다운로드, 전자서명, 권한 격리는 미구현이다. 잠금 파일에 경로가 없으므로 자동 다운로드도 없다.

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_외부연결_검토_0.14.pdf`〕 · 0.14 검증 기록 〔별도 보관 · `output/seed-0.14-2026-12-06/manifest.json`〕

## 같은 이름을 다른 곳에서 쓰기 · 9-1-2

Module(모듈)은 선언의 소속이다. [경기](examples/modules/경기.omni)와 [훈련](examples/modules/훈련.omni)에는 각각 `계산` 함수와 `기록` 자료형이 있다. [시작 파일](examples/modules/시작.omni)은 `경기::계산(가)`와 `훈련::계산(나)`를 부른다. 점수 10에 경기에서는 2를 더하고, 훈련에서는 3을 곱한다. 첫 명령의 결과는 `[12, 30]`이다.

```powershell
./build/omnis.exe run ./examples/modules/점수.ons
./build/omnis.exe show ./examples/modules/점수.ons 2 --deps --lang ko --compact
```

함수나 묶음에 `모듈:경기`를 붙이면 여러 파일에서 같은 모듈을 구성할 수 있다. 파일 하나에 여러 모듈을 두어도 된다. 같은 모듈 안에서는 짧은 이름을 쓴다. 다른 모듈을 부를 때는 `소속::이름`으로 표시한다. 모듈 이름에는 콜론을 쓰지 않는다. 모듈을 쓰지 않은 기존 코드는 같은 무명 구역에 속한다. 이름이 있는 모듈이 이 구역의 함수를 가져다 쓸 수는 없다.

| 선언에 붙이는 표기 | 사용 범위 |
|---|---|
| `범위:모듈` 또는 생략 | 같은 모듈 안에서만 사용 |
| `범위:패키지` | 같은 패키지의 다른 모듈도 사용 |
| `범위:공개` | 외부에 제공할 선언으로 표시. 입력·출력·칸의 자료형도 공개여야 함 |

영어 표기는 `module:경기 visibility:public`이다. `visibility`에는 `module`, `package`, `public`을 쓴다. 외부 패키지로 연결할 때는 공개 선언만 사용할 수 있다. 공개 함수는 내부 함수를 호출할 수 있다. 고정 번호로 참조해도 공개 범위를 통과해야 한다. 공개 범위는 실수로 내부 구조에 의존하는 일을 막는다. 코드 숨김이나 보안 격리를 제공하지 않는다.

아래는 판본을 확인하고 모듈 이름 전체를 한 번에 바꾸는 예다. 원본은 그대로 두며, 다른 소속과 합치는 변경을 거부한다. 기본 시작 함수는 모듈을 지정하지 않은 `main` 또는 `주함수`다. 입력이 없는 패키지·공개 함수는 명령 끝에 `'소속::함수'`를 붙여 실행할 수 있다.

```powershell
$p = './examples/modules/점수.ons'
$rev = (Get-Content -Raw -Encoding UTF8 $p | ConvertFrom-Json).revision
./build/omnis.exe rename-module $p $rev ./리그.ons 경기 리그
./build/omnis.exe run ./리그.ons
```

모듈 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_모듈_검토_0.13.pdf`〕 · 검증 기록 〔별도 보관 · `output/seed-0.13-2026-12-06/manifest.json`〕

## 같은 프로그램을 다르게 읽기 · 1-1-2

프로젝트 폴더의 PowerShell에서 다음 두 줄로 같은 프로그램을 비교한다.

```powershell
./build/omnis.exe show ./examples/01-혼용-더하기.omni --lang ko --compact
./build/omnis.exe show ./examples/01-혼용-더하기.omni 2 --deps --lang both --explicit
```

`--lang ko|en|both`로 문법 낱말을 표시한다. 직접 지은 이름과 따옴표 속 글의 내용은 유지한다. 이름이 문법과 겹치면 따옴표나 소속을 붙여 뜻을 구분한다. 표시 옵션을 생략하면 기존 방식으로 출력한다.

`1-4 반환 값:(a + b)`와 `1-4 반환 (a + b)`는 모두 입력할 수 있다. **문장 바로 뒤의 첫 속성이 다음 역할일 때만** 이름표를 생략한다. 고정 번호는 속성으로 세지 않는다. 뒤에 오는 속성에는 이름표가 필요하다.

| 첫 속성의 역할 | 적용되는 문장 |
|---|---|
| 이름 | 함수, 묶음, 입력, 칸, 상수, 변수 |
| 종류 | 출력 |
| 값 | 반환, 조건, 호출, 대조 |
| 패턴 | 경우 |

`--explicit`은 생략해 쓴 이름표를 다시 보여 준다. 원래 쓰지 않은 선택 속성이나 자료형을 새로 만들어 넣지는 않는다. `--dense`는 표시 번호만 연속으로 바꾼다. `show`에는 고정 번호가 빠지므로 **같은 문장을 계속 편집하려면** 아래처럼 `unpack`으로 내보낸다. 뒤의 파일 이름에는 아직 없는 이름을 쓴다.

```powershell
./build/omnis.exe unpack ./examples/package/점수.ons ./한글.omni --lang ko --compact
./build/omnis.exe pack ./재저장.ons ./한글.omni
```

두 쪽 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_한영보기_검토_0.11.pdf`〕 · [제안별 판정과 실측](docs/implementation/REPRESENTATION-REVIEW.md)

## 정확한 수 계산 · 3-2

[일곱 조각](examples/numbers/일곱조각.omni)은 18,446,744,073,709,551,615에 1/7을 일곱 번 더해서 정확히 18,446,744,073,709,551,616을 얻는다. 작은 정수·분수는 값 안에 직접 담고, 범위를 넘으면 여러 자릿수 묶음으로 계산한다. 컴퓨터가 내부 공간을 바꿀 때 사용자가 선언한 자료형은 유지된다.

```powershell
./build/omnis.exe run ./examples/numbers/일곱조각.omni
```

두 쪽 수 계산 PDF 〔별도 보관 · `output/pdf/OMNIS_정확한수_검토_0.12.pdf`〕 · 계산·성능 원자료 〔별도 보관 · `output/seed-0.12-2026-12-05/numbers.json`〕

## 먼저 실행해 보기

프로젝트 폴더에서 **[첫걸음.cmd](첫걸음.cmd)를 두 번 클릭**하면 일곱 예제를 차례로 실행한다. 마지막 예제는 민지의 득점 전후 점수 `[30, 35]`를 보여 준다.

현재 제작된 실행 파일은 `build/omnis.exe`다. Windows x64에서 실행하며, 실행할 때 Python·Node.js·Zig를 따로 구동하지 않는다. C 라이브러리와 Windows 기능을 사용하는 임시 실행 기반이다.

프로젝트 폴더의 PowerShell에서:

```powershell
.\build\omnis.exe run '.\examples\01-혼용-더하기.omni'
```

결과는 `5`다. 예제 파일의 숫자 `2`, `3`을 바꾸고 다시 실행하면 된다. `omnis.exe`를 인자 없이 실행하면 사용법을 출력한다.

```text
1 function 이름:"더하기"
1-1 input 이름:a type:정수
1-2 입력 name:b 종류:integer
1-3 output 종류:정수
1-4 return 값:(a + b)

2 함수 name:"주함수"
2-1 출력 type:integer
2-2 반환 value:더하기(a:2, b:3)
```

`1-1`은 1번 함수에 속한 첫 입력이다. 함수는 이름 붙인 작업이고, 입력은 작업에 건네는 재료, 반환은 완성한 결과다. 마지막 주함수의 반환값을 실행기가 화면에 표시한다. 번호는 코드의 위치이며 아직 영구 식별자가 아니다.

## 10-2-3 파일 하나에 실행 명령 담기

Bytecode(바이트코드)는 옴니스 실행기가 읽는 명령이다. 선수의 기록을 담은 예제를 변환한 뒤 계산할 함수를 골라 보자.

```powershell
.\build\omnis.exe build '.\examples\records\선수.omni' '.\선수.obc'
.\build\omnis.exe check '.\선수.obc'
.\build\omnis.exe run '.\선수.obc' 득점전후
```

결과는 `[30, 35]`다. 이미 만든 파일이 있으면 첫 명령은 저장을 거부한다. 다시 만들 때는 새 이름을 쓴다. 다른 폴더로 옮길 때는 `omnis.exe`와 `선수.obc`만 있으면 된다. `.ons` 패키지도 같은 방법으로 변환한다. 편집할 원본은 따로 보관한다. [파일 구조·검사 규칙](docs/implementation/OBC1.md) · 검증한 예제 〔별도 보관 · `output/seed-0.9-2026-12-05/선수.obc`〕

## 지금 다루는 부분

- 한국어·영어 키워드를 섞어 쓴다. `function(함수)`처럼 같은 키워드를 병기할 수도 있다.
- 번호로 부모와 자식을 연결하고, 형제는 번호의 **수치 순서**로 실행한다. 들여쓰기는 결과에 영향을 주지 않는다.
- 함수, 이름 있는 입력, 반환, 상수, 변수, 값 변경, 조건의 두 갈래를 지원한다.
- 정수·분수·판정(참/거짓)·글자 값을 다룬다. 큰 정수와 분수는 자체 수 연산으로 계산한다.
- `0.1 + 0.2`는 정확히 `3/10`, `1/3 + 1/3 + 1/3`은 정확히 `1`이다. 이 단계의 출력은 정수 또는 기약분수로 표시한다.
- `+ - * / % ^`, 수 비교, 같은 종류의 글자·판정 값의 같음 비교, `and/그리고`, `or/또는`, `not/아님`을 지원한다.
- 변수·함수 이름을 정규화해 같은 한글의 서로 다른 유니코드 조합을 같은 이름으로 처리한다. 글자 값의 내용은 바꾸지 않는다.
- 실행 전에 **모든 함수와 조건 양쪽의 구조·자료형**을 검사한다. 없는 이름, 중복 번호, 자료형 오류, 반환 누락을 거부한다.
- 실행 중 0 나눗셈이나 자원 한도 초과는 위치와 오류를 표시하고 종료한다. 성공값으로 바꾸거나 근삿값을 대신 내지 않는다.

기본 문법은 [0.1 씨앗 명세](docs/implementation/SEED-0.1.md)에 있다.

## 10-2-1 같은 계산을 다른 실행기로 확인하기

`run`은 검사한 문장을 따라간다. `run-ir`은 같은 프로그램을 IR(중간 표현)로 바꾼다. 예를 들어 조건문의 ‘참이면 여기로, 거짓이면 저기로’가 한 함수 안의 명령 위치가 된다. 아래 두 명령 모두 민지의 경기 전후 점수 `[30, 35]`를 출력한다.

```powershell
.\build\omnis.exe run '.\examples\records\선수.omni' 득점전후
.\build\omnis.exe run-ir '.\examples\records\선수.omni' 득점전후
```

`ir 파일`은 실행 전에 변환하고 검사한 명령을 JSON으로 보여 준다. `.omni`와 기존 `.ons` 모두 받는다. 실행 시작 함수가 없는 라이브러리도 살펴볼 수 있다. 명령의 줄·구조번호와 원본에 있는 고정 ID를 함께 표시한다. 분기 목적지는 해당 함수 안에서 0부터 센 명령 위치다. 이 출력은 진단용이다. 파일에 실행 명령을 저장할 때는 `build`를 사용한다.

두 실행기는 구문·자료형 검사와 수 연산을 공유한다. 조건 분기, 반복, 호출, 실패 전파는 별도로 실행한다. 본문 결과, 종료 상태, 오류 위치를 서로 대조할 수 있고, 수 계산은 별도로 계산한 기댓값으로도 시험한다. 컴파일과 실행에 필요한 메모리가 서로 달라 128 MiB 예산이 소진되는 시점에는 차이가 생길 수 있다.

### 10-2-1 여러 판본으로 같은 함수 실행하기

아래 예제는 같은 점수 파일을 두 번 건네 재사용을 확인한다. 두 번째 경로에 수정한 파일을 넣으면 판본 변경을 비교할 수 있다.

```powershell
.\build\omnis.exe run-revisions 주함수 '.\examples\package\점수.ons' '.\examples\package\점수.ons'
```

각 줄은 해당 파일의 결과다. 첫 줄의 `value: "5"`는 점수, `lowered: 2`는 새로 변환한 함수 두 개를 뜻한다. 둘째 줄은 결과가 같고 `lowered: 0`, `reused: 2`다. 호출한 함수의 계산식만 바꾸면 호출자는 새 함수를 그대로 부른다. 그 과정에서 계산값·변수·실행 예산은 판본마다 새로 시작한다.

모든 판본에서 원본 전체를 먼저 검사한다. 함수의 입력·출력, 전역 선언의 순서, 묶음의 칸 배치 등이 바뀌면 보관한 명령을 버린다. 같은 문장이 다른 줄에 옮겨지면 현재 파일의 오류 위치를 쓴다. 함수 내부의 공백을 편집해도 해당 함수는 다시 변환한다. 재사용은 한 번의 `run-revisions` 호출 안에서만 이뤄지며 보관 공간은 전체 관리 예산 128 MiB 안에서 최대 16 MiB다. 잘못된 판본에서 멈추면 그 전에 출력한 줄은 앞선 판본의 결과다.

## 3-4-1 선수 이름과 점수를 한 값으로 다루기

```text
1 묶음 이름:선수
1-1 칸 이름:성명 종류:글자
1-2 칸 이름:점수 종류:정수
1-3 칸 이름:별명 종류:선택<글자>
```

`선수(성명:"민지", 점수:30)`은 선수 한 명의 기록이다. 점수를 빠뜨리면 실행 전에 어느 칸을 채워야 하는지 알려 준다. 별명은 선택 칸이라 생략하면 `없음`이다. `묶음.복사(경기전, 점수:35)`는 성명과 별명을 이어받은 새 기록을 만든다. 경기 전 기록의 점수는 30으로 유지된다. 동등성 비교는 같은 종류의 묶음끼리 각 칸의 값으로 판정한다. 결과를 담은 칸은 각각 처리하거나 넘겨야 한다. [선수 예제](examples/records/선수.omni)

```powershell
.\build\omnis.exe run '.\examples\records\선수.omni' 득점전후
.\build\omnis.exe show '.\examples\records\선수.omni' 5
.\build\omnis.exe show '.\examples\records\선수.omni' 5-4 --deps
```

두 번째 명령은 5번 함수와 그 아래 문장만 보여 준다. 세 번째 명령은 반환문 5-4가 속한 함수 전체와 그 함수가 쓰는 선수 묶음까지 보여 준다. 구조번호 대신 저장된 고정 번호도 사용할 수 있다. `--deps`는 다른 함수 호출과 자료형 선언을 재귀적으로 따라간다. 상호 참조한 선언은 한 번씩 출력한다. 읽기 보기를 생성할 때 원본 전체를 먼저 검사하며, 원본의 고정 번호를 보존한 채 고치려면 편집용 파일을 사용한다.

## 3-4-3 점수 목록과 6-2-2 반복

[점수판](examples/collections/점수판.omni)의 합산 함수는 점수를 하나씩 읽어 합계에 더한다. 점수가 하나도 없으면 한 번도 더하지 않아 합계가 처음 값인 `0`이다.

```text
1 함수 이름:합산
1-1 입력 이름:점수들 종류:목록<정수>
1-2 출력 종류:정수
1-3 변수 이름:합계 종류:정수 값:0
1-4 반복 방식:각각 모음:점수들 이름:점수
1-4-1 바꾸기 대상:합계 값:합계 + 점수
1-5 반환 값:합계
```

- **3-4-3 목록**에서 `[10, 20, 30][1]`은 `있음(10)`, 같은 목록의 4번 조회는 `없음`이다. 0번, 음수, 빈 목록 조회도 `없음`이다. 위치에 글자를 쓰면 검사 오류가 난다. 항목의 종류를 문맥에서 알 수 없는 빈 목록에는 `목록<정수>.만들기()`처럼 종류를 적는다. `목록.길이`는 개수를, `목록.추가`는 끝에 항목을 붙인 새 목록을 돌려준다.
- **6-2-2 반복**은 네 가지다. `각각`은 시작할 때의 목록 순서로, `정해진횟수`는 지정한 횟수만큼, `동안`은 매번 확인한 조건이 참인 동안, `계속`은 중단이나 반환까지 실행한다. 씨앗 실행기의 계산 예산은 네 경우 모두 적용된다. 반복 중 원본 변수에 새 목록을 넣어도 이번 순회에서 읽을 점수는 그대로다.
- **6-2-3 반복의 범위**는 구조번호로 읽는다. 위에서 `1-4-1`은 반복하고 `1-5`는 반복이 끝난 뒤 한 번 실행한다. `중단`은 가장 가까운 반복을 끝내고, `건너뜀`은 그 반복의 다음 차례로 간다. 바깥 반복을 지정할 때는 `중단 대상:"1-4"`처럼 쓴다. 고정 번호를 붙이거나 패키지로 저장하면 대상 반복과의 연결도 함께 보존한다.
- **3-3-3 실패 처리와의 연결**에서 `결과`를 담은 목록을 순회하다 남은 결과를 버릴 수 있는 중단·반환은 검사 오류다. 길이가 실행 시점에 결정되는 목록에서는 마지막 항목까지 처리했다는 사실을 검사기가 추론하지 못할 수 있다.

```powershell
.\build\omnis.exe run '.\examples\collections\점수판.omni' 첫점수
.\build\omnis.exe run '.\examples\collections\점수판.omni' 빈점수판
```

## 3-3 연락처가 없을 때와 알 수 없을 때

[연락처 예제](examples/values/연락처.omni)는 전화번호부를 조회하는 네 가지 결과를 준비해 같은 함수에 건넨다. 예제 안에서 결과를 만들기 때문에 실제 전화번호부나 인터넷 연결은 필요하지 않다.

| 건네는 값 | 뜻 | 예제에서 표시하는 결과 |
| --- | --- | --- |
| `성공(확인(있음("내선 204")))` | 번호를 확인했다 | 내선 204 |
| `성공(확인(없음))` | 조회했고 등록된 번호가 없다 | 등록된 연락처 없음 |
| `성공(미확인("전화번호 확인 권한이 없음"))` | 조회는 끝났지만 번호를 확인할 수 없다 | 전화번호 확인 권한이 없음 |
| `실패(503)` | 조회 요청이 실패했다 | 조회 요청 실패 |

```powershell
.\build\omnis.exe run '.\examples\values\연락처.omni' 미확인예제
```

- **3-3-1** `선택<T>`는 값의 유무, `관측<T>`는 확인 여부, `결과<T,E>`는 작업의 성공과 실패를 나타낸다. `T`는 담을 값의 종류, `E`는 오류값의 종류다. 입력이나 반환 자리가 종류를 알려 주면 `없음`처럼 짧게 쓸 수 있다. 따로 지정할 때는 `선택<글자>.없음()`처럼 쓴다. 미확인 사유는 이 버전에서 글자로 받는다.
- **3-4-2** `대조`는 어떤 값이 들어왔는지 보고 해당 `경우`를 실행한다. 예제에서 `성공(확인(없음))`에 해당하는 경우를 제거하면 검사가 빠진 패턴을 알려 준다. 패턴에서 꺼낸 번호는 그 경우 안에서만 읽을 수 있다.
- **3-3-2** `논리`는 참·거짓·모름, `판정`은 참·거짓을 담는다. 논리를 조건으로 쓰면 `모름일때` 갈래가 필요하다. 미확인인 두 번호의 `=` 비교는 모름이다. 두 조회 기록의 사유까지 같은지는 `관측.구조같음(왼쪽, 오른쪽)`으로 비교한다.
- **3-3-3** `전파(조회())`는 성공하면 내용을 꺼낸다. 실패하면 그 자리에서 현재 함수의 계산을 끝내고 같은 오류값을 돌려준다. 실패 종류가 서로 맞아야 한다. 저장한 결과를 처리하거나 넘기기 전에 덮어쓰거나 실행 경로를 끝내면 검사 오류가 난다. 결과를 다른 함수 인자로 넘기면 받는 쪽도 검사한다. 이 버전은 각 조건의 갈래를 따로 검사하며, 서로 다른 조건식이 같은 사실을 뜻하는지까지 추론하지 않는다.

## 이름을 바꾸고 결과 확인하기

[뺄셈 예제](examples/refactor/01-차이.omni)의 1번 함수 이름을 `차이`에서 `차액`으로 바꿔 보자. 이 예제에서 `1`은 현재 보이는 구조번호다. 변경본을 새 파일에 저장하면 선언과 호출에 같은 고정 번호가 붙는다. 번호를 숨긴 보기에서는 `차액(오른쪽:4, 왼쪽:9)`가 보이고 실행 결과는 `5`다.

```powershell
.\build\omnis.exe rename '.\examples\refactor\01-차이.omni' 1 '차액' '.\내-차액.omni'
.\build\omnis.exe show '.\내-차액.omni'
.\build\omnis.exe run '.\내-차액.omni'
```

- `stamp 원본 새파일`은 모든 문장에 UUID v4(고정 식별번호)를 발급하고 참조를 연결한다. 이미 발급된 번호는 유지한다. Windows의 난수 공급 기능을 사용한다.
- `rename 원본 구조번호또는UUID 새이름 새파일`은 함수·입력·상수·변수·패턴에서 꺼낸 값·반복 항목의 선언과 그 선언을 쓰는 자리를 바꾼다. 기본 시작 함수의 이름 변경은 실행 시작점에 영향을 주므로 거부한다. 겹치는 이름이나 다른 함수의 입력 번호도 오류다.
- 함수 호출·값 읽기·값 변경 대상은 `이름@"UUID"`로 연결한다. 이름 있는 인자에도 `입력이름@"UUID":값`을 쓴다. 옛 표시 이름이 남아도 접근 가능한 올바른 번호가 대상을 결정한다. 잘못된 번호는 오류로 표시한다.
- `show 파일`은 실제 선언 이름으로 읽기용 코드를 출력한다. 고정 번호가 필요한 교환·편집에는 저장 파일을 사용한다. 단일 입력을 생략한 호출은 저장할 때 입력 이름과 번호를 명시한다.
- `rename`과 `stamp`는 편집 결과를 검사한 뒤 새 경로에 저장한다. 해당 경로에 파일이 있으면 기존 파일을 보존한다.

## 2-3-1 어디가 영향을 받는지 보고 필요한 속성만 수정하기

`impact 파일 구조번호또는UUID`는 선택한 문장을 쓰는 곳을 조회한다. `directUses`는 검사기가 연결한 문장(추론한 자료형 포함), `affectedRoots`는 그 연결과 포함 관계를 역으로 따라가 다시 확인할 최상위 함수·묶음이다. 예컨대 선택 칸을 생략한 생성자도 그 칸을 필수로 바꾸면 영향을 받는다. 이때 생성자는 묶음을 통해 영향 범위에 들어간다. 같은 이름을 사용하는 다른 묶음의 칸은 고정 번호로 구별한다. 범위는 현재 열린 프로그램 안이다.

```powershell
$영향 = .\build\omnis.exe impact '.\examples\records\선수.omni' 1-2 | ConvertFrom-Json
$영향.directUses | Format-Table path,kind
$영향.affectedRoots | Format-Table path,name
```

아래는 기존 두 파일짜리 점수 예제의 획득 점수를 3에서 6으로 바꾸는 예다. 조회가 돌려준 판본과 고정 번호를 그대로 넘긴다. 원본의 결과는 5, 새 파일의 결과는 8이다.

```powershell
$원본 = '.\examples\package\점수.ons'
$선택 = .\build\omnis.exe impact $원본 2-2 | ConvertFrom-Json
.\build\omnis.exe patch $원본 $선택.revision '.\득점수정.ons' $선택.selected.id 값 '점수더하기(기존:2,획득:6)'
.\build\omnis.exe run '.\득점수정.ons'
```

`patch 원본.ons 기준판본 새파일.ons UUID 속성 새값 [UUID 속성 새값 ...]`는 이미 있는 속성을 바꾼다. 이름은 새 이름 자체를, 값·종류·대상·패턴·반복 방식·모음·횟수·조건값은 해당 자리에 쓸 옴니스 표기를 받는다. 묶음의 칸 선언도 그 문장의 이름이나 종류로 고친다. 모든 변경을 함께 적용해 전체 문법·자료형·참조와 저장 왕복을 검사한다. 출력 종류와 반환식처럼 둘 다 바꿔야 유효해지는 수정도 한 명령에 담을 수 있다.

입력의 판본이 다르면 `E_REVISION`, 같은 목적지에 다른 내용이 있으면 `E_CONFLICT`를 돌려준다. 같은 기준 판본과 같은 변경을 같은 경로로 재시도하면 이미 저장한 결과를 확인해 그 판본을 다시 돌려준다. Windows에서 다른 프로그램의 파일 잠금 때문에 내용을 비교할 수 없으면 1초를 기한으로 다시 열어 본다. 여전히 읽을 수 없으면 입출력 오류(`E_IO`)를 돌려준다. 서로 다른 새 경로를 쓰면 한 판본에서 여러 변경본을 만들 수 있다. 여러 편집본의 자동 병합은 후속 범위다.

## 2-2-1 · 6-2-3 번호 바꾸기와 문장 옮기기

같은 점수 규칙에서 순서를 바꿔 보자. 프로젝트 폴더의 PowerShell에서 실행한다. `$rev`에는 지금 보고 있는 판본의 지문이 들어간다.

```powershell
$o = './build/omnis.exe'
$p = './output/seed-0.10-2026-12-05/기본.ons'
$rev = (& $o impact $p 1 | ConvertFrom-Json).revision
& $o show $p --dense
& $o run $p
& $o edit $p $rev ./이동.ons move 1-4 before 1-3 --dense
& $o run ./이동.ons
& $o edit $p $rev ./반복.ons wrap 1-3 1-4 ./examples/edit/두번.fragment --dense
& $o run ./반복.ons
```

기본 점수는 10이다. ‘5 더하기 → 두 배’는 30, 순서를 바꾼 판본은 25, 원래 규칙을 두 번 반복한 판본은 70이다. 결과가 각각 다른 파일에 담긴다. 같은 편집과 목적지로 재시도하면 같은 판본 번호를 돌려준다.

- `show 파일 --dense`는 부모마다 1부터 순서대로 표시한다. `show 파일 1-3 --deps --dense`, `impact 파일 1-3 --dense`, `edit … --dense`는 그 화면의 번호를 쓴다. 옵션을 빼면 저장된 순서 번호를 쓴다. 고정 ID는 두 보기 모두에서 쓸 수 있다.
- `edit 입력.ons 판본 출력.ons` 뒤에 아래 변경을 하나 이상 쓴다. 한 번의 편집에서 모든 번호는 **입력 판본**에 있는 문장을 가리킨다. 지정한 순서대로 변경하고, 마지막 상태를 검사해 새 파일에 저장한다.

| 변경 | 동작 |
| --- | --- |
| `move 문장 위치 기준문장` | 문장과 그 자식을 함께 옮긴다. |
| `insert 조각파일 위치 기준문장` | 옴니스 문장들을 끼운다. 새 함수나 묶음은 `insert 조각파일 last roots`로 추가한다. |
| `remove 문장` | 새 판본에서 문장과 그 자식을 뺀다. |
| `wrap 첫문장 끝문장 반복머리파일` | 같은 부모에 속한 두 문장과 그 사이 전체를 반복 본문으로 묶는다. |

위치는 `before`(앞), `after`(뒤), `first`(첫 자식), `last`(마지막 자식)다. 최상위 선언은 고정 ID 순으로 표시한다. 새 조각에는 일반적인 구조번호를 쓰고 패키지 머리말을 생략한다. 새 문장의 ID는 자동 발급하며 직접 지정할 수도 있다. 반복 조각 안의 숫자 대상은 조각 내부의 반복을 가리킨다. 기존 바깥 반복을 지정할 때는 고정 ID를 쓰며, 대상을 생략한 새 중단·건너뜀은 가장 가까운 반복을 가리킨다.

기존 문장은 참조와 자료형을 유지해야 한다. 다른 분기에 이름이 같은 변수가 있어도 원래 변수의 범위를 벗어나면 저장이 거부된다. 문장 이동은 실행 순서나 값을 바꿀 수 있다. 여러 변경을 묶었을 때에도 편집 도중 제거한 문장과 새로 넣는 문장 모두 4,096개 한도에 포함된다. 검토 PDF 〔별도 보관 · `output/pdf/OMNIS_구조편집_검토_0.10.pdf`〕 · 시험 기록 〔별도 보관 · `output/seed-0.10-2026-12-05/manifest.json`〕

## 두 파일을 한 프로그램으로 실행하기

[시작 파일](examples/package/시작.omni)은 기존 점수 2점에 3점을 더해 달라고 요청한다. [계산 파일](examples/package/점수.omni)에 그 함수가 있다. 두 파일 모두 첫 줄의 구조번호로 `1`을 써도 된다. 패키지는 함수와 입력을 고정 번호로 연결한다.

아래 첫 명령은 이미 만들어 둔 [점수 패키지](examples/package/점수.ons)를 실행해 `5`를 출력한다. 다음 세 명령은 직접 묶고, 다시 텍스트로 펼치고, 사람이 읽는 형태로 표시한다.

```powershell
.\build\omnis.exe run '.\examples\package\점수.ons'
.\build\omnis.exe pack '.\내-점수.ons' '.\examples\package\시작.omni' '.\examples\package\점수.omni'
.\build\omnis.exe unpack '.\내-점수.ons' '.\내-점수.omni'
.\build\omnis.exe show '.\내-점수.omni'
```

기존 프로젝트를 이어 편집할 때는 `unpack`이 남긴 `@package` 머리말과 문장 고정 번호를 보존한다. 함수 전체를 다른 파일로 옮길 수 있고, 여러 입력 중 한 파일에만 머리말을 남겨도 된다. 머리말과 번호 없이 새로 묶으면 새 프로젝트와 새 번호가 생긴다.

같은 번호를 보존한 채 파일 순서, 들여쓰기, 한·영 키워드 표기를 바꾸면 같은 패키지를 얻는다. 함수 이름이나 계산식을 바꾸면 내용의 지문인 판본 값이 달라진다. `unpack`은 한 개의 편집용 문서로 복원한다. 원래의 파일 분할과 띄어쓰기는 저장 대상에서 제외한다. `rename`에 패키지를 넣으면 연결이 보존된 새 패키지가 생긴다.

## 예제

| 파일 | 확인하는 것 | 기대 출력 |
| --- | --- | --- |
| [01-혼용-더하기](examples/01-혼용-더하기.omni) | 한/영 혼용, 함수 호출 | `5` |
| [02-정확한-계산](examples/02-정확한-계산.omni) | 소수·분수의 정확 계산 | `참` |
| [03-함수와-분기](examples/03-함수와-분기.omni) | 조건 분기와 변수 변경 | `10` |
| [04-큰-정수](examples/04-큰-정수.omni) | 키워드 병기와 2의 100제곱 | `1267650600228229401496703205376` |
| [05-오류-위치](examples/05-오류-위치.omni) | 0 나눗셈을 오류로 처리 | `E_ZERO_DIVIDE`, 줄 3·번호 1-2 |

실행 없이 구조와 자료형만 확인하려면 `run` 대신 `check`를 쓴다. `check` 성공이 실행 중 모든 오류의 부재를 보장하지는 않는다. 기본 시작 함수는 `main` 또는 `주함수`다. 둘 다 있거나 다른 이름이면 파일 뒤에 시작 함수 이름을 지정한다.

## 아직 만들지 않은 부분

ONS1(프로그램의 구조와 판본을 담는 정규 파일)의 현재 범위는 패키지 하나다. 모듈을 쓰면 저장 판본 2에서 함수·묶음의 소속과 공개 범위를 기록한다. 칸의 이름은 묶음마다 따로 정한다. 자식 순서는 텍스트 구조번호의 양의 정수를 사용한다. 유리수 순서키를 이용한 동시 편집과 여러 단계의 패키지 의존 관리는 후속 범위다.

버퍼·사전·집합·사용자 정의 갈래·개체·데이터베이스 행 키, 파일 쓰기와 잠금의 수명 관리, 형제 구역 사이의 자원 인계와 실행 중인 작업의 감독 이전, 여러 코어의 병렬 실행과 송수신, 직접 메모리 관리, 기계어 지원 자료형과 대상 확장, 문자 이외의 표준 라이브러리 확장, 편집기, 게임 엔진, 데이터·AI·회로 도구, 운영체제도 후속 구현 범위다. 고정 배열의 생성·조회·편집 지원 범위는 [배열 구현 기록](docs/implementation/ARRAY-ORIGINS.md)에 있다.

목록에 계속 추가하면 여유 공간을 재사용한다. 목록의 예전 판본에서 다른 항목을 이어 붙이거나 공간을 확장할 때에는 해당 판본의 항목 칸을 새 공간으로 복사한다. 예전에 저장한 목록과 조회값은 그대로 읽을 수 있다.

명령 검사에 쓴 임시 메모리는 검사 직후 해제한다. 계산 중에는 지정된 시점에 더 이상 참조할 수 없는 값의 공간을 회수한다. 이때 계산이 잠시 멈춘다. 개별 텍스트와 펼친 문서는 1 MiB, 정규 패키지는 8 MiB까지다. 관리 메모리 128 MiB, 함수 호출 깊이 64, 수의 중간 크기 최대 4096자리 등 다른 예산에 먼저 도달할 수도 있다. 큰 목록의 예전 판본에서 여러 갈래로 나누는 작업, 장시간 서비스와 코드 격리는 별도 검증이 필요하다.

## 다시 제작하기

제작에는 임시 C 도구가 필요하다. 현재 프로젝트에는 Zig 0.17.0을 `.tools/zig-x86_64-windows-0.17.0/`에 준비해 두었다. 공식 출처와 파일 지문은 [재개 기록](docs/implementation/RESUME-2026-10-28.md)에 있다. 다른 컴퓨터에서는 그 기록의 공식 배포 파일과 SHA256을 대조하고 같은 위치에 풀어 놓는다. 도구의 `LICENSE`와 배포물 고지는 해당 폴더에 보존돼 있다.

```powershell
.\build.ps1
```

소스는 src/seed 〔별도 보관 · `src/seed`〕에 있다. `build.ps1 -Debug`는 별도 검사 빌드를 만든다. 제작 도구·실행 파일은 소스 관리 대상에서 제외한다. 최종 자체 컴파일러로 이어지는 경로는 설계 10-1-1의 제안이며 아직 달성하지 않았다.

검증 프로그램은 Python으로 실제 실행 파일을 호출한다. 수 계산은 독립적인 정수·분수 결과와 대조한다. 패키지 시험은 별도로 계산한 SHA-256(내용 지문), 파일 이동, 원본 없는 실행, 이름 변경, 잘못된 연결과 복원 실패 때의 기존 파일 보존을 확인한다. 0.3 검증 기록 〔별도 보관 · `output/seed-0.3-2026-12-03/manifest.json`〕 · 0.2 검증 기록 〔별도 보관 · `output/seed-0.2-2026-12-02/manifest.json`〕

```powershell
python tests/test_seed.py
python tests/test_identity.py
python tests/test_package.py
python tests/test_variants.py
python tests/test_collections.py
python tests/test_records.py
python tests/test_dependencies.py
python tests/test_structure_tools.py
python tests/test_core_ir.py
```

## 상태와 다음 순서

설계 검토 자료는 설계 안내 〔별도 보관 · `docs/design/README.md`〕, 이번 재개 시점은 [재개 기록](docs/implementation/RESUME-2026-10-28.md)에서 확인한다. v0.2의 새 제안을 사용자 확정으로 바꾸지 않았다.

0.9에서는 두 빌드 각각 244건을 바이트코드로 실행해 대조했고, 54건에서 원본 오류로 제작을 거부했다. 기존 시험에 이 대조를 켜려면 PowerShell에서 `$env:OMNIS_TEST_OBC = '1'`을 설정한다. 바이트코드 자체의 검사 시험은 `python tests/test_bytecode.py`로 실행한다. 0.9 검증 기록 〔별도 보관 · `output/seed-0.9-2026-12-05/manifest.json`〕

0.8.1의 97함수 시험에서 시작 함수가 사용하는 3개만 변환했다. 9개 판본의 결과를 매번 새로 변환한 대조군과 비교했다. 0.8.1 검증 기록 〔별도 보관 · `output/seed-0.8.1-2026-12-04/manifest.json`〕 · [표현·실행 검토](docs/implementation/REPRESENTATION-REVIEW.md) · 0.8 검증 기록 〔별도 보관 · `output/seed-0.8-2026-12-04/manifest.json`〕 · [전체 구현 계획](https://chatgpt.com/space/page_ecb2a43311508191954fc0e38ab9e90b)
