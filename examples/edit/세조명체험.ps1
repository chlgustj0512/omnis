#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$source = Join-Path $PSScriptRoot '세조명.ons'
$rev = 'd69e8947bb465e50a03c3a09b263641475dbeea61acc5c3187d36983fc6c342c'
$site = 'fc9beec0-04bf-46f1-b207-b2f313c21ff8'
$old = 'a9ae4e62-a40c-46e9-97ee-b570626caaa2'
$new = '385dde93-7907-4382-9993-cc0a43de8ad5'

function Invoke-LightExample([string[]]$Command) {
    $lines = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "명령 실패 $($Command[0])" }
    return ($lines -join [Environment]::NewLine)
}
function Show-LightValues([string]$Package, [string]$Label, [int]$Middle) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-LightExample @('build',$Package,$image)
    $null = Invoke-LightExample @('check',$image)
    $values = Invoke-LightExample @('run',$image)
    if ($values -cne "[[80, $Middle, 80], [40, 40, 40]]") { throw "$Label 밝기가 예상과 다릅니다." }
    Write-Output "$Label  $values"
}
$original = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
$check = Invoke-LightExample @('impact',$source,$rev,$site,'--read','1','--summary') | ConvertFrom-Json
if ($check.read.declaration.selected.id -cne $old -or $check.read.readsHere -ne 3) { throw '낮의 조명을 확인하세요.' }
$folder = Join-Path $PSScriptRoot ('조명결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
Write-Output '왼쪽은 낮, 오른쪽은 밤입니다. 낮의 가운데 조명만 바꿉니다.'
Show-LightValues $source '처음' 80
foreach ($label in '연결','고정') {
    $candidate = Join-Path $folder "$label.ons"
    if ($label -eq '연결') {
        $command = 'replace-ref'
        $kind = 'ref'
        $target = $new
    } else {
        $command = 'replace-read-int'
        $kind = 'int'
        $target = '60'
    }
    $next = Invoke-LightExample @($command,$source,$rev,$candidate,$site,'1',$old,$target)
    $proof = Invoke-LightExample @('verify-read',$source,$rev,$candidate,$site,'1',$old,$kind,$target) | ConvertFrom-Json
    if ($proof.revision -cne $next -or $proof.verified -cne $kind) { throw '요청한 한 자리 변경을 확인하지 못했습니다.' }
    Show-LightValues $candidate $label 60
    $later = Join-Path $folder "$label-이후.ons"
    $null = Invoke-LightExample @('patch',$candidate,$next,$later,$new,'value','55')
    $expected = if ($label -eq '연결') { 55 } else { 60 }
    Show-LightValues $later "$label-권장값을55로변경" $expected
}
if ($original -cne (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash) { throw '원본이 변경됐습니다.' }
Write-Output '밤은 모두 40을 유지했습니다. 두 후보의 변경 내용도 확인했습니다.'
Write-Output "결과 폴더  $folder"
