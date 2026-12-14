#Requires -Version 7.0
# Run in the extracted Windows demo. Only new candidate files are written.
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$source = Join-Path $PSScriptRoot '입장권.ons'

function Invoke-TicketExample([string[]]$Command) {
    $lines = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($lines -join [Environment]::NewLine)
}

function Get-TicketPrices([string]$Package, [string]$Name, [string]$Expected) {
    $image = Join-Path $folder "$Name.obc"
    $null = Invoke-TicketExample @('build', $Package, $image)
    $null = Invoke-TicketExample @('check', $image)
    $values = Invoke-TicketExample @('run', $image)
    if ($values -cne $Expected) { throw "$Name 입장권 가격 불일치" }
    if ((Invoke-TicketExample @('run', $image, '주차권')) -cne '10000') { throw '주차권 변경 감지' }
    Write-Output "$($Name.Replace('_',' '))  $values"
}

$original = (Get-FileHash -Algorithm SHA256 -LiteralPath $source).Hash.ToLowerInvariant()
$locations = Invoke-TicketExample @('locate',$source,'3-5','3-3','1','--expect-sha256',$original) | ConvertFrom-Json
$site, $discount, $main = $locations.statements.id
$rev = $locations.revision
$view = Invoke-TicketExample @('impact',$source,$rev,$site,'--summary','--read','1') | ConvertFrom-Json
$target = $view.read.declaration.selected
if ($view.read.readsHere -ne 2 -or $view.read.readsTotal -ne 3 -or $target.name -cne '정가' -or
    $view.read.declaration.directCount -ne 2 -or $view.read.declaration.rootCount -ne 3) {
    throw '동봉된 입장권과 다른 가격 구조입니다.'
}
$why = Invoke-TicketExample @('impact',$source,$rev,$target.id,'--why',$main) | ConvertFrom-Json
if ($why.status -cne 'reached') { throw '주함수까지 연결되지 않았습니다.' }
$names = $why.steps.node | Where-Object { $_.name } | ForEach-Object { $_.name }
Write-Output "정가를 쓰는 문장은 2개이고 값을 읽는 곳은 3곳입니다."
Write-Output "연결 순서    $($names -join ' → ')"
$folder = Join-Path $PSScriptRoot ("입장권결과-" + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
Get-TicketPrices $source '처음' '[10000, 10000, 10000]'
$linked = Join-Path $folder '한장할인.ons'
$fixed = Join-Path $folder '한장고정.ons'
$whole = Join-Path $folder '정가변경.ons'
$linkedRev = Invoke-TicketExample @('replace-ref',$source,$rev,$linked,$site,'1',$target.id,$discount)
$fixedRev = Invoke-TicketExample @('replace-read-int',$source,$rev,$fixed,$site,'1',$target.id,'8000')
$wholeRev = Invoke-TicketExample @('patch',$source,$rev,$whole,$target.id,'value','8000')
Get-TicketPrices $linked '둘째만_할인가에_연결' '[10000, 8000, 10000]'
Get-TicketPrices $fixed '둘째만_숫자로_고정' '[10000, 8000, 10000]'
Get-TicketPrices $whole '정가_자체를_변경' '[8000, 8000, 8000]'
Write-Output '이제 할인 가격을 7,000원으로 내립니다.'
$linkedNext = Join-Path $folder '연결후.ons'
$fixedNext = Join-Path $folder '고정후.ons'
$baseNext = Join-Path $folder '원래가격후.ons'
$wholeNext = Join-Path $folder '정가변경후.ons'
$null = Invoke-TicketExample @('patch',$source,$rev,$baseNext,$discount,'value','7000')
$null = Invoke-TicketExample @('patch',$whole,$wholeRev,$wholeNext,$discount,'value','7000')
$null = Invoke-TicketExample @('patch',$linked,$linkedRev,$linkedNext,$discount,'value','7000')
$null = Invoke-TicketExample @('patch',$fixed,$fixedRev,$fixedNext,$discount,'value','7000')
Get-TicketPrices $baseNext '처음_상태에서' '[10000, 10000, 10000]'
Get-TicketPrices $linkedNext '연결한_표' '[10000, 7000, 10000]'
Get-TicketPrices $fixedNext '고정한_표' '[10000, 8000, 10000]'
Get-TicketPrices $wholeNext '정가를_바꾼_표' '[8000, 8000, 8000]'
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $source).Hash.ToLowerInvariant() -cne $original) {
    throw '원본 파일 변경 감지'
}
Write-Output "주차권은 계속 10,000원이고 원본을 보존했습니다."
Write-Output "결과 폴더  $folder"
