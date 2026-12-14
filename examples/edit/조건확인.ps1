#Requires -Version 7.0
[CmdletBinding(DefaultParameterSetName='포장')]
param(
    [Parameter(ParameterSetName='조건',Mandatory)] [switch]$조건,
    [Parameter(ParameterSetName='포장')] [ValidateSet("문장전체","특정회차","미정")] [string]$범위="미정",
    [Parameter(ParameterSetName='포장')] [ValidateSet("0","1","2","보류")] [string]$읽음,
    [Parameter(ParameterSetName='포장')] [string]$확인
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
if ($조건) {
    $tool=Join-Path $PSScriptRoot 'omnis-build.exe'
    $folder=Join-Path $PSScriptRoot ('조건-' + [guid]::NewGuid().ToString('N'))
    $null=New-Item -ItemType Directory -Path $folder
    $template=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '조건선택.omni')
    foreach ($op in '그리고','또는') {
        foreach ($r in '거짓','참') {
            $name=$op+$r
            $p=Join-Path $folder ($name+'.omni')
            $b=Join-Path $folder ($name+'.obc')
            $src=$template.Replace('확인 그리고 준비',"확인 $op 준비").Replace('준비 종류:논리 값:참',"준비 종류:논리 값:$r")
            Set-Content -LiteralPath $p -Encoding utf8NoBOM -NoNewline -Value $src
            $report=& $tool build $p $b --review-tasks
            if ($LASTEXITCODE -ne 0) { throw '조건 예제를 만들 수 없습니다.' }
            $flow=($report | ConvertFrom-Json).taskFlow
            if (!$flow.scanComplete -or $flow.artifactSha256 -ne (Get-FileHash -LiteralPath $b).Hash) { throw '판본 불일치' }
            $v=& $tool run $b
            if ($LASTEXITCODE -ne 0) { throw '실행 실패' }
            $wait=if ($flow.counts.wait -eq 1) {'기다림'} elseif ($flow.counts.drop -eq 1) {'건너뜀'} else {throw '판정 보류'}
            Write-Output "모름 $op $r  |  $v  |  $wait"
        }
    }
    return
}
if ($범위 -ne '문장전체' -or $읽음 -ceq '보류') {
    Write-Output '보류  |  원본을 유지합니다. 매번 바꾸려면 -범위 문장전체 를 지정하세요.'
    return
}
$src=Join-Path $PSScriptRoot 'send3.ons'
$log=Join-Path $PSScriptRoot 'send3.jsonl'
if ((Get-FileHash -LiteralPath $src).Hash -ne '77de187f2570191060ebf52eb178d0480da32b8533902d7f0b03aa4031edb279' -or
    (Get-FileHash -LiteralPath $log).Hash -ne '015171c2d5650fe68b119c72f8f27e6048319352a0d2e37358efe6338d4862c9') {
    throw '확인한 원본이나 실행 기록과 다릅니다.'
}
if (!$PSBoundParameters.ContainsKey("읽음")) {
    Write-Output '지난 실행에서 결과를 읽은 표는 몇 장인가요?'
    Write-Output '0장 / 1장 / 2장 / 보류    예시  ./조건확인.ps1 -범위 문장전체 -읽음 1'
    return
}
$events=@(Get-Content -LiteralPath $log | ForEach-Object { $_ | ConvertFrom-Json })
$admit=@($events | Where-Object { $_.event -ceq 'admit' })
$sites=@($admit | ForEach-Object { $_.site } | Select-Object -Unique)
$found=@()
for ($j=0;$j -lt $sites.Count;$j++) {
    $tickets=@($admit | Where-Object { $_.site -eq $sites[$j] } | ForEach-Object { $_.ticket })
    $read=@($events | Where-Object { $_.event -ceq 'read' -and $_.first -and $_.ticket -in $tickets }).Count
    $location=@($events | Where-Object { $_.event -ceq 'site' -and $_.site -eq $sites[$j] })
    if ($location.Count -ne 1) { throw '문장 위치가 불명확합니다.' }
    if ($read -eq [int]$읽음) {
        $found+=@{Number=$j+1; Path=$location[0].path; Issued=$tickets.Count}
    }
}
if ($found.Count -ne 1) { Write-Output '보류  |  한 문장을 고를 수 없습니다.';return }
$row=$found[0]
$expected="$($row.Path)/$읽음/$($row.Issued)"
Write-Output "미리 보기  |  $($row.Path) 문장 전체  |  $($row.Issued)장 중 $($읽음)장 읽음  |  매번 3개 → 4개"
if (!$확인) {
    Write-Output "맞으면  ./조건확인.ps1 -범위 문장전체 -읽음 $읽음 -확인 $expected"
    return
}
if ($확인 -cne $expected) { Write-Output '보류  |  확인값이 다릅니다.';return }
& (Join-Path $PSScriptRoot '작업선택.ps1') -범위 문장전체 -선택 $row.Number -확인 $확인
