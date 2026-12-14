#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false)]
param(
    [Alias('Study')][ValidateSet('선택복구','값수정','원문','이전전송','현재전송')][string]$시험='선택복구',
    [Alias('Encoding')][ValidateSet('o200k_base','cl100k_base','qwen')][string]$규칙='o200k_base',
    [Alias('Json')][switch]$원문출력
)
$ErrorActionPreference='Stop'
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$규칙=$규칙.ToLowerInvariant()
$tool=Join-Path $PSScriptRoot 'omnis-build.exe'
$image=Join-Path $PSScriptRoot '과제비용.obc'
$source=Join-Path $PSScriptRoot '과제비용.csv'
if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -cne '974E4B74EF404E63E20DA2659319B2F0E0F2F13DDBE017E2E6F53DE44D07586F') {
    throw '검사한 시험표와 파일 내용이 다릅니다. 집계를 보류합니다.'
}
$arms=switch ($시험) {
    '선택복구' { 'named','shared' }
    '값수정' { 'python-full','python-full-typed','python-ast','python-diff','omnis-explicit','omnis-compact','omnis-minimal','omnis-deps' }
    default { 'digits','filter','catalog' }
}
function Format-OmnisRatio($value) {
    if ($value.tag -ceq 'none') { return '계산 불가' }
    if ($value.tag -cne 'some') { throw '확인할 수 없는 결과입니다.' }
    return $value.payload.value
}
$results=foreach ($arm in $arms) {
    $filters='[일치(열:"시험",내용:"'+$시험+'"),일치(열:"방식",내용:"'+$arm+'")]'
    $unit='"'+$규칙+'"'
    $raw=& $tool fold-rows $image 비용시작 비용누적 비용완료 --read-file $source --arg $unit --arg $filters --require-ok
    if ($LASTEXITCODE -ne 0 -or @($raw).Count -ne 1) { throw '과제 비용을 확인할 수 없습니다.' }
    $r=$raw | ConvertFrom-Json -DateKind String
    if ($r.format -cne 'omnis-fold-rows/1' -or $r.phase -cne 'finish' -or $r.root.tag -cne 'ok' -or
        $r.root.type -cne 'result<과제통계,표문제>' -or $r.rows -ne 576) { throw '응답을 확인할 수 없습니다.' }
    $f=$r.root.payload.fields
    $expected=if ($시험 -ceq '값수정') {'6'} else {'48'}
    if ($f.과제수.value -cne $expected) { throw '시험별 과제 수를 확인하세요.' }
    [ordered]@{방식=$arm; 과제수=$f.과제수.value; 수정성공=$f.성공수.value; 보류정답=$f.보류정답.value;
        재시도=$f.재시도.value; 전체기록=$f.총비용.value; 수정당=(Format-OmnisRatio $f.수정당); 정답당=(Format-OmnisRatio $f.정답당)}
}
if ($원문출력) {
    ConvertTo-Json -InputObject ([ordered]@{시험=$시험; 규칙=$규칙; 집계=@($results)}) -Depth 4 -Compress
    return
}
Write-Output "옴니스   $시험   /   $규칙   /   기록 단위는 토큰"
foreach ($item in $results) {
    $name=switch ($item.방식) {
        'named' { '매 행에 조건 표시' }
        'shared' { '한 번만 조건 표시' }
        'digits' { '번호 선택' }
        'filter' { '조건 작성' }
        'catalog' { '입력표로 조건 작성' }
        default { $item.방식 }
    }
    Write-Output ''
    Write-Output "$name   ·   과제 $($item.과제수)건"
    Write-Output "수정 성공 $($item.수정성공)   보류 정답 $($item.보류정답)   재시도 $($item.재시도)"
    Write-Output "전체 $($item.전체기록)   수정당 $($item.수정당)   정답당 $($item.정답당)"
}
Write-Output ''
Write-Output '건당 값은 정확한 분수입니다. 소수로 보려면 OMNIS_과제당비용.html을 여세요.'
