#Requires -Version 7.5
[CmdletBinding(PositionalBinding=$false)]
param(
    [Alias('File')][string]$파일,
    [Alias('Amount')][string]$숫자열,
    [Alias('Quantity')][string]$곱할열,
    [Alias('Group')][string]$묶을열,
    [Alias('Column')][string[]]$조건열,
    [Alias('Value')][AllowEmptyString()][string[]]$조건값,
    [Alias('MaxGroups')][ValidateRange(1,256)][int]$항목한도=256,
    [Alias('Tsv')][switch]$탭,
    [Alias('Json')][switch]$원문
)
$ErrorActionPreference='Stop'
$PSNativeCommandArgumentPassing='Standard'
$PSNativeCommandUseErrorActionPreference=$false
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
function ConvertTo-OmnisDataString([AllowEmptyString()][string]$표기) {
    if ($표기.Contains([char]0)) { throw '글자에 0바이트를 쓸 수 없습니다.' }
    ConvertTo-Json -InputObject $표기 -Compress
}
if (!$PSBoundParameters.ContainsKey('파일')) {
    $파일=Join-Path $PSScriptRoot '주문금액.csv'
    if (!$PSBoundParameters.ContainsKey('숫자열')) {
        $숫자열='단가'
        if (!$PSBoundParameters.ContainsKey('곱할열')) { $곱할열='수량' }
        if (!$PSBoundParameters.ContainsKey('묶을열')) { $묶을열='상품' }
        if (!$PSBoundParameters.ContainsKey('조건열') -and !$PSBoundParameters.ContainsKey('조건값')) {
            $조건열=@('상태')
            $조건값=@('확정')
        }
    }
}
if (!$숫자열) { throw '합계를 낼 열을 -숫자열로 지정하세요.' }
if (($PSBoundParameters.ContainsKey('곱할열') -and !$곱할열) -or ($PSBoundParameters.ContainsKey('묶을열') -and !$묶을열)) {
    throw '열 이름을 비워 둘 수 없습니다.'
}
if ($조건열.Count -ne $조건값.Count -or ($PSBoundParameters.ContainsKey('조건열') -and !$조건열.Count)) {
    throw '조건의 열과 값을 같은 수만큼 넣으세요.'
}
$filters=for ($i=0;$i -lt $조건열.Count;$i++) {
    if (!$조건열[$i] -or $null -eq $조건값[$i]) { throw '조건의 열 이름과 값을 확인하세요.' }
    $key=ConvertTo-OmnisDataString $조건열[$i]
    $v=ConvertTo-OmnisDataString $조건값[$i]
    '일치(열:'+$key+',내용:'+$v+')'
}
$qty=if ($곱할열) { '있음('+(ConvertTo-OmnisDataString $곱할열)+')' } else { '없음' }
$group=if ($묶을열) { '있음('+(ConvertTo-OmnisDataString $묶을열)+')' } else { '없음' }
$tool=Join-Path $PSScriptRoot 'omnis-build.exe'
$image=Join-Path $PSScriptRoot '합산.obc'
$source=(Get-Item -LiteralPath $파일).FullName
$criteria='['+($filters -join ',')+']'
$options=@('fold-rows',$image,'합산시작','합산누적','합산완료','--read-file',$source,
           '--arg',(ConvertTo-OmnisDataString $숫자열),'--arg',$qty,'--arg',$group,
           '--arg',$criteria,'--arg',[string]$항목한도,'--require-ok')
if ($탭) { $options+='--tsv' }
$wire=$options -join ' '
if ($wire.Length+$tool.Length+([regex]::Matches($wire,'["\\]')).Count -gt 32000) { throw '조건과 경로를 합친 길이가 명령 길이 한도를 넘었습니다.' }
$raw=& $tool @options
$code=$LASTEXITCODE
if ($code -notin 0,1 -or @($raw).Count -ne 1) { throw '읽기나 계산이 중단되어 합계를 표시하지 않습니다.' }
$receipt=$raw | ConvertFrom-Json -DateKind String
if ($receipt.format -cne 'omnis-fold-rows/1' -or $receipt.root.type -cne 'result<합산표,표문제>') { throw '실행기 응답 형식이 다릅니다.' }
$data=$receipt.root.payload.fields
if ($code -eq 1 -and $receipt.root.tag -ceq 'err') {
    $cause=$data.코드.value
    $line=if ($data.행번호.value -ceq '0') {'열과 설정'} else {$data.행번호.value+'행'}
    $col=if ($data.열이름.value) {' · '+(ConvertTo-OmnisDataString $data.열이름.value)+' 열'} else {''}
    $why=switch ($cause) {
        'E_NUM_EMPTY' {'숫자를 적을 칸이 비었습니다.'}
        'E_NUM_SYNTAX' {'숫자 표기를 확인하세요. 곱할 열에는 정수만 쓸 수 있습니다.'}
        'E_NUM_LIMIT' {'숫자를 읽을 수 있는 자릿수 범위를 넘었습니다.'}
        'E_ZERO_DIVIDE' {'분모가 0입니다.'}
        'E_SUM_GROUPS' {'항목 개수 한도를 넘었습니다.'}
        'E_SUM_KEYS' {'항목 이름의 전체 크기가 1 MiB를 넘었습니다.'}
        'E_QUERY_COLUMN' {'지정한 열이 없습니다.'}
        'E_QUERY_HEADER' {'첫 줄의 열 이름이 비었거나 겹칩니다.'}
        'E_QUERY_REPEAT' {'같은 조건 열을 두 번 지정했습니다.'}
        default {'데이터와 계산 조건을 확인하세요.'}
    }
    throw "합산 보류   $line$col   $why   $cause"
}
if ($code -ne 0 -or $receipt.root.tag -cne 'ok' -or $receipt.phase -cne 'finish' -or
    $data.총합.tag -cnotin 'some','none' -or (($data.총합.tag -ceq 'none') -ne ($data.선택행.value -ceq '0'))) {
    throw '합계가 확정되지 않았습니다.'
}
if ($원문) { Write-Output $raw; return }
$sum=if ($data.총합.tag -ceq 'some') { $data.총합.payload.value } else { '없음' }
Write-Output ("검사한 행   {0}     선택한 행   {1}" -f $data.읽은행.value,$data.선택행.value)
foreach ($item in $data.항목들.list) {
    $label=ConvertTo-OmnisDataString $item.fields.이름.value
    Write-Output ("{0}   {1}건   {2}" -f $label,$item.fields.행수.value,$item.fields.합계.value)
}
Write-Output ("총합   {0}" -f $sum)
