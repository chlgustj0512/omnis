#requires -Version 7.3
[CmdletBinding(DefaultParameterSetName='문장')]
param(
    [Parameter(ParameterSetName='문장', Position=0)][AllowEmptyString()][string]$원문='한🇰🇷👨‍👩‍👧‍👦é',
    [Parameter(ParameterSetName='문장')][long]$시작=2,
    [Parameter(ParameterSetName='문장')][long]$개수=1,
    [Parameter(ParameterSetName='문장')][AllowEmptyString()][string]$새글='별',
    [Parameter(ParameterSetName='파일',Mandatory)][string]$파일,
    [Parameter(ParameterSetName='파일')][string]$결과
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
$PSNativeCommandArgumentPassing='Standard'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$exe=Join-Path $PSScriptRoot 'omnis.exe'
if ($PSCmdlet.ParameterSetName -eq '파일') {
    $source=(Get-Item -LiteralPath $파일).FullName
    if (!$결과) { $결과=Join-Path $PWD.Path ('글자수-'+[guid]::NewGuid().ToString('N')+'.json') }
    $dest=[IO.Path]::GetFullPath($결과,$PWD.Path)
    if (Test-Path -LiteralPath $dest) { throw '기존 파일을 덮어쓸 수 없습니다. 새 결과 파일을 지정하세요.' }
    $program=Join-Path $PSScriptRoot '문자파일.obc'
    $line=& $exe fold-files $program 문자::준비 문자::누적 문자::완료 --read-file $source --write-text $dest
    if ($LASTEXITCODE) { throw "입력 파일 검사를 마치지 못했습니다. $line" }
    $receipt=$line | ConvertFrom-Json
    if ((Get-FileHash -LiteralPath $dest).Hash -ne $receipt.sha256) { throw '결과 파일의 지문이 다릅니다.' }
    $count=Get-Content -Raw -LiteralPath $dest -Encoding utf8 | ConvertFrom-Json
    "글자 $($count.graphemes)개 · 부호 $($count.scalars)개 · $($count.bytes)바이트"
    "읽은 조각 $($receipt.chunks)개 · 결과 파일 $dest"
    exit 0
}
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
function Get-OmnisTextResult([string]$Operation, [string[]]$Parameters) {
    $parts=foreach ($paramValue in $Parameters) { '--arg'; $paramValue }
    $answer=& $exe run (Join-Path $PSScriptRoot '문자.obc') ('문자::'+$Operation) @parts
    if ($LASTEXITCODE) { throw "문자 연산을 마치지 못했습니다. 긴 글은 -파일 옵션으로 셀 수 있습니다." }
    return $answer
}
$value=ConvertTo-OmnisTextLiteral $원문
$addition=ConvertTo-OmnisTextLiteral $새글
$length=Get-OmnisTextResult 길이 @($value)
$scalars=Get-OmnisTextResult 부호수 @($value)
$offsets=(Get-OmnisTextResult 경계 @($value)) | ConvertFrom-Json -NoEnumerate
$groups=Get-OmnisTextResult 나누기 @($value)
$slice=Get-OmnisTextResult 자르기 @($value,"$시작","$개수")
$changed=Get-OmnisTextResult 교체 @($value,"$시작","$개수",$addition)
"글자 $($length)개 · 부호 $($scalars)개 · $($offsets[-1])바이트"
"원문   $value"
"나누기   $groups"
"$($시작)번째부터 $($개수)개   $slice"
"그 자리에 $addition 넣기   $changed"
"글자 경계의 바이트 위치   $($offsets -join ' · ')"
"‘성공(없음)’은 요청한 구간이 존재하지 않는다는 뜻입니다."
