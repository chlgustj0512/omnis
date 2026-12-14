#Requires -Version 7.3
[CmdletBinding(PositionalBinding=$false)]
param(
    [Alias('File')][string]$파일=(Join-Path $PSScriptRoot '주문현황.csv'),
    [Alias('Column')][string[]]$열,
    [Alias('Value')][AllowEmptyString()][string[]]$값,
    [Alias('Count')][string]$개수,
    [Alias('Tsv')][switch]$탭,
    [Alias('RowBytes')][ValidateRange(1,1048576)][int]$행바이트=1048576
)
$ErrorActionPreference='Stop'
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$tool=Join-Path $PSScriptRoot 'omnis-build.exe'
$program=Join-Path $PSScriptRoot '표처리.obc'
if (!$PSBoundParameters.ContainsKey('열') -and !$PSBoundParameters.ContainsKey('값') -and !$PSBoundParameters.ContainsKey('파일')) {
    $열=@('상품')
    $값=@('차')
}
if (!$열 -or $null -eq $값 -or $열.Count -ne $값.Count) {
    throw '열과 값을 같은 수만큼 넣으세요. 예제는 -열 상품,주문 -값 차,추가 입니다.'
}
$terms=for ($i=0;$i -lt $열.Count;$i++) {
    if (!$열[$i] -or $null -eq $값[$i] -or $열[$i].Contains([char]0) -or $값[$i].Contains([char]0)) {
        throw '열 이름이나 값을 확인하세요.'
    }
    $key=ConvertTo-Json -InputObject $열[$i] -Compress
    $text=ConvertTo-Json -InputObject $값[$i] -Compress
    '일치(열:'+$key+',내용:'+$text+')'
}
$criteria='['+($terms -join ',')+']'
$select=$PSBoundParameters.ContainsKey('개수')
if ($select) {
    if ($개수 -cnotmatch '\A[1-9][0-9]{0,18}\z') { throw '원하는 개수를 1 이상의 정수로 지정하세요.' }
    $mode='검색'
    $query='[정확히(개수:'+$개수+',조건들:'+$criteria+')]'
} else {
    $mode='집계'
    $query=$criteria
}
$source=(Get-Item -LiteralPath $파일).FullName
$options=@('fold-rows',$program,($mode+'시작'),($mode+'누적'),($mode+'완료'),
    '--read-file',$source,'--arg',$query,'--row-bytes',[string]$행바이트,'--require-ok')
if ($탭) { $options+='--tsv' }
$wire=$options -join ' '
if ($wire.Length+$tool.Length+([regex]::Matches($wire,'["\\]')).Count -gt 32000) {
    throw '조건이 명령 길이 한도를 넘었습니다. 표 파일의 크기는 이 길이에 포함되지 않습니다.'
}
$reply=& $tool @options
$code=$LASTEXITCODE
if ($code -notin 0,1 -or @($reply).Count -ne 1) { throw '표를 끝까지 처리하지 못했습니다. 결과를 폐기했습니다.' }
$doc=$reply | ConvertFrom-Json
if ($doc.format -cne 'omnis-fold-rows/1') { throw '실행기 응답 형식이 다릅니다.' }
if ($code -eq 1 -and $doc.root.tag -ceq 'err') {
    $why=switch ($doc.root.payload.value) {
        'E_QUERY_HEADER' {'첫 줄의 열 이름이 비어 있거나 겹칩니다.'}
        'E_QUERY_COLUMN' {'첫 줄에 해당 이름의 열이 없습니다.'}
        'E_QUERY_REPEAT' {'같은 열을 두 번 지정했습니다.'}
        'E_QUERY_MANY' {'요청한 개수보다 더 많이 발견했습니다.'}
        'E_QUERY_FEW' {'요청한 개수보다 적게 발견했습니다.'}
        default {'조건을 처리할 수 없습니다.'}
    }
    throw "보류   $why   $($doc.root.payload.value)"
}
if ($code -ne 0 -or $doc.root.tag -cne 'ok' -or $doc.phase -cne 'finish') { throw '완료된 결과가 없습니다.' }
Write-Output ("검사 완료   {0}개 행 · {1}개 열 · {2}바이트" -f $doc.rows,$doc.columns,$doc.bytesConsumed)
if ($select) {
    $ids=@($doc.root.payload.list | ForEach-Object { $_.value })
    if ($ids.Count -ne [long]$개수) { throw '결과 개수가 다릅니다.' }
    Write-Output ("일치한 행   {0}   (첫 줄의 열 이름 제외)" -f ($ids -join ', '))
} else {
    Write-Output ("일치한 행   {0}개" -f $doc.root.payload.value)
}
