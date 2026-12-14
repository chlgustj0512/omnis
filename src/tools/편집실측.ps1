#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false)]
param(
    [Alias('Group')][ValidateSet('미지정','지정','질문')][string]$집단='미지정',
    [Alias('Json')][switch]$원문출력
)
$ErrorActionPreference='Stop'
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$hashes=Get-Content -LiteralPath (Join-Path $PSScriptRoot '검사표.json') -Raw -Encoding UTF8 | ConvertFrom-Json -DateKind String
foreach ($name in @('omnis.exe','편집실측.obc','시도기록.csv','과제표.json')) {
    $path=Join-Path $PSScriptRoot $name
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $hashes.$name) {
        throw "E_EVIDENCE 자료가 달라졌습니다. 집계를 보류합니다. $name"
    }
}
$tool=Join-Path $PSScriptRoot 'omnis.exe'
$image=Join-Path $PSScriptRoot '편집실측.obc'
$source=Join-Path $PSScriptRoot '시도기록.csv'
$manifest=Get-Content -LiteralPath (Join-Path $PSScriptRoot '과제표.json') -Raw -Encoding UTF8 | ConvertFrom-Json -DateKind String
$keys=ConvertTo-Json -InputObject $manifest.$집단 -Compress
function Format-OmnisMeasuredRatio($value) {
    if ($value.tag -ceq 'none') { return '산출 불가' }
    if ($value.tag -cne 'some') { throw '건당 비용 형식을 확인할 수 없습니다.' }
    return $value.payload.value
}
$results=foreach ($arm in @('기존','후보')) {
    $g=ConvertTo-Json -InputObject $집단 -Compress
    $a=ConvertTo-Json -InputObject $arm -Compress
    $raw=& $tool fold-rows $image 실측시작 실측누적 실측완료 --read-file $source --arg $g --arg $a --arg $keys --require-ok
    if ($LASTEXITCODE -ne 0 -or @($raw).Count -ne 1) { throw '집계하지 못했습니다.' }
    $doc=$raw | ConvertFrom-Json -DateKind String
    if ($doc.format -cne 'omnis-fold-rows/1' -or $doc.phase -cne 'finish' -or $doc.root.tag -cne 'ok' -or
        $doc.rows -ne 128 -or $doc.root.type -cne 'result<실측표,표문제>') { throw '집계 결과를 확인할 수 없습니다.' }
    $f=$doc.root.payload.fields
    if ($f.시도수.value -ne [string]$manifest.$집단.Count -or $f.집단명.value -cne $집단 -or $f.방식명.value -cne $arm) {
        throw '과제표와 집단이 다릅니다.'
    }
    [ordered]@{방식=$arm; 집단=$집단; 통과수=$f.통과수.value; 시도수=$f.시도수.value; 오저장=$f.오저장.value;
        전체시간=$f.전체비용.fields.마이크로초.value; 실패시간=$f.실패비용.fields.마이크로초.value;
        건당입력=(Format-OmnisMeasuredRatio $f.건당입력); 건당출력=(Format-OmnisMeasuredRatio $f.건당출력);
        건당도구=(Format-OmnisMeasuredRatio $f.건당도구); 건당초=(Format-OmnisMeasuredRatio $f.건당초)}
}
if ($원문출력) {
    ConvertTo-Json -InputObject @($results) -Depth 4 -Compress
    return
}
Write-Output "옴니스 131  /  $집단  /  기록된 수를 반올림하지 않은 분수로 표시합니다."
if ($집단 -ceq '질문') { Write-Output '질문으로 올바르게 멈춘 수입니다. 변경 완료 수에 포함하지 않습니다.' }
foreach ($r in $results) {
    Write-Output ""
    Write-Output "$($r.방식)  통과 $($r.통과수) / $($r.시도수)회  잘못 저장 $($r.오저장)회"
    Write-Output "시간 $($r.전체시간)마이크로초  그중 실패 $($r.실패시간)마이크로초"
    Write-Output "통과 한 번당  입력 $($r.건당입력)토큰  출력 $($r.건당출력)토큰  도구 $($r.건당도구)회  $($r.건당초)초"
}
