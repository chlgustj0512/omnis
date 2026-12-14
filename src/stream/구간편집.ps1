#requires -Version 7.3
[CmdletBinding(DefaultParameterSetName='미리보기')]
param(
    [Parameter(ParameterSetName='미리보기',Mandatory)]
    [Parameter(ParameterSetName='저장',Mandatory)][string]$파일,
    [Parameter(ParameterSetName='미리보기',Mandatory)]
    [Parameter(ParameterSetName='저장',Mandatory)][long]$시작,
    [Parameter(ParameterSetName='미리보기',Mandatory)]
    [Parameter(ParameterSetName='저장',Mandatory)][long]$개수,
    [Parameter(ParameterSetName='미리보기',Mandatory)]
    [Parameter(ParameterSetName='저장',Mandatory)][AllowEmptyString()][string]$새글,
    [Parameter(ParameterSetName='저장',Mandatory)][string]$결과,
    [Parameter(ParameterSetName='저장',Mandatory)][ValidatePattern('^[a-f0-9]{64}$')][string]$확인,
    [Parameter(ParameterSetName='저장')][switch]$대조만,
    [Parameter(ParameterSetName='실습',Mandatory)][switch]$실습
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function ConvertTo-OmnisTextLiteral([string]$Value) {
    $part=[Text.StringBuilder]::new()
    $null=$part.Append('"')
    foreach ($u in $Value.ToCharArray()) {
        if ([int]$u -lt 32) { $null=$part.Append(('\u{0:x4}' -f [int]$u)) }
        elseif ($u -eq '"' -or $u -eq '\') { $null=$part.Append('\').Append($u) }
        else { $null=$part.Append($u) }
    }
    return $part.Append('"').ToString()
}
$exe=Join-Path $PSScriptRoot 'omnis.exe'
$image=Join-Path $PSScriptRoot '구간편집.obc'
if ($실습) {
    $파일=Join-Path $PSScriptRoot '예시.txt'
    if ([IO.File]::ReadAllText($파일) -cne '봄👩🏽‍💻날') { throw '예시.txt를 원래 예시로 복원해 주세요.' }
    $시작=2
    $개수=1
    $새글='꽃'
    $결과=Join-Path $PSScriptRoot ('바꾼글-'+[guid]::NewGuid().ToString('N')+'.txt')
}
$source=[IO.Path]::GetFullPath($파일,$PWD.Path)
$callArgs=@($image,'문자::편집준비','문자::편집중','문자::편집완료','--read-file',$source)
$fields=@('--arg',"$시작",'--arg',"$개수",'--arg',(ConvertTo-OmnisTextLiteral $새글))
function Invoke-OmnisStream([string]$Action,[string[]]$Extra=@()) {
    $answer=& $exe $Action @callArgs @Extra @fields
    if ($LASTEXITCODE) { throw "처리를 마치지 못했습니다. $Action 명령의 오류와 파일을 확인하세요." }
    return ($answer | ConvertFrom-Json)
}
if ($PSCmdlet.ParameterSetName -ne '저장') {
    $plan=Invoke-OmnisStream plan-stream
    $summary=$plan.plan.summary | ConvertFrom-Json
    if (!$실습) {
        return [pscustomobject]@{
            원본=$source
            원본글자수=$summary.source.graphemes
            시작=$시작
            개수=$개수
            새글=(ConvertTo-OmnisTextLiteral $새글)
            시작바이트=$summary.startByte
            끝바이트제외=$summary.endByte
            원본크기=$plan.plan.inputBytes
            사본크기=$plan.plan.outputBytes
            원본지문=$plan.plan.inputSha256
            사본지문=$plan.plan.outputSha256
            확인표=$plan.ticket
        }
    }
    $확인=$plan.ticket
    "봄👩🏽‍💻날  ·  $($summary.source.graphemes)글자"
    '두 번째 글자인 👩🏽‍💻를 꽃으로 바꿉니다.'
}
$dest=[IO.Path]::GetFullPath($결과,$PWD.Path)
$opts=@('--out',$dest,'--expect',$확인)
if (!$대조만) {
    $saved=Invoke-OmnisStream save-stream $opts
    if ($saved.ticket -cne $확인) { throw '저장한 사본의 확인표가 다릅니다.' }
}
$receipt=Invoke-OmnisStream verify-stream $opts
if ($receipt.ticket -cne $확인 -or $receipt.action -cne 'verify') { throw '사본을 대조하지 못했습니다.' }
if ($실습) {
    $actual=[IO.File]::ReadAllText($dest)
    if ($actual -cne '봄꽃날') {throw '실습 결과가 예상과 다릅니다.'}
    "사본   $actual"
    '원본은 그대로 있습니다. 사본의 모든 바이트를 대조했습니다.'
    "저장 위치   $dest"
} else {
    [pscustomobject]@{사본=$dest;대조완료=$true;사본지문=$receipt.plan.outputSha256;확인표=$receipt.ticket}
}
