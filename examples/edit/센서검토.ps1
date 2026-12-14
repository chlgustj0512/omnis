param(
    [string]$Tool = (Join-Path $PSScriptRoot 'omnis-build.exe'),
    [string]$Package = (Join-Path $PSScriptRoot '센서눈금.ons'),
    [string]$OutputDirectory = (Join-Path $PWD '센서검토결과'),
    [string]$Referrer = '연료눈금',
    [string]$NewName = '연료변환'
)
$ErrorActionPreference = 'Stop'
$originalEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $view = & $Tool operators $Package
    if ($LASTEXITCODE -ne 0) { throw '연산을 확인하지 못했습니다.' }
    $view = $view | ConvertFrom-Json
    $ids = @($view.operators | Where-Object {
        $_.op -eq 'wrap' -and $_.type -eq 'unsigned<4>' -and
        $_.operands.Count -eq 1 -and $_.operands[0].type -eq 'integer'
    } | ForEach-Object { $_.function.id } | Sort-Object -Unique)
    if (!$ids.Count) { throw '네 칸으로 순환시키는 함수가 없습니다.' }
    $facts = & $Tool referrers $Package $view.revision @ids
    if ($LASTEXITCODE -ne 0) { throw '직접 참조를 확인하지 못했습니다.' }
    $facts = $facts | ConvertFrom-Json
    $matchesByUse = @($facts.targets | Where-Object {
        $users = @($_.referrers | Where-Object { !$_.module -and $_.name -ceq $Referrer })
        $users.Count -eq 1
    })
    if ($matchesByUse.Count -ne 1) {
        Write-Output "‘$Referrer’의 조건에 맞는 함수 $($matchesByUse.Count)개. 변경을 보류했습니다."
        return
    }
    $null = New-Item -ItemType Directory -Path $OutputDirectory -Force
    $candidate = Join-Path $OutputDirectory '수정후보.ons'
    $image = Join-Path $OutputDirectory '센서.obc'
    if ((Test-Path -LiteralPath $candidate) -or (Test-Path -LiteralPath $image)) {
        throw '이름이 겹치는 결과 파일이 있습니다. 새 출력 폴더를 지정하세요.'
    }
    $revision = & $Tool patch $Package $view.revision $candidate $matchesByUse[0].id name $NewName
    if ($LASTEXITCODE -ne 0) { throw '새 후보를 저장하지 못했습니다. 출력 위치와 원본 판본을 확인하세요.' }
    & $Tool build $candidate $image
    if ($LASTEXITCODE -ne 0) { throw '후보 빌드에 실패했습니다.' }
    & $Tool run $image
    if ($LASTEXITCODE -ne 0) { throw '후보 실행에 실패했습니다.' }
    Write-Output "새 판본 $revision"
    Write-Output "후보 파일 $candidate"
} finally {
    [Console]::OutputEncoding = $originalEncoding
}
