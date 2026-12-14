#requires -Version 7.3
param([string]$Root,[string]$HomeDir)
$ErrorActionPreference='Stop'
$tool=Join-Path $Root 'Review-OmnisUse.ps1'
$base=@{Source=(Join-Path $HomeDir '주문.omni');Lock=(Join-Path $HomeDir 'omnis.lock');
    Library=@((Join-Path $HomeDir '창고.ons'),(Join-Path $HomeDir '연습.ons'))}
$results=[Collections.Generic.List[string]]::new()
function Confirm-Refusal([string]$Reason,[scriptblock]$Command) {
    try {
        $unexpected=& $Command
    } catch {
        if ($_.Exception.Message -cnotmatch ([regex]::Escape($Reason)+'(\.|\s|$)')) { throw }
        $results.Add($Reason)
        return
    }
    throw "Unexpected approval $Reason $unexpected"
}
$a=& $tool @base -UsedBy 화면::주함수 | ConvertFrom-Json
$b=& $tool @base -UsedBy 화면::표시용 | ConvertFrom-Json
$c=& $tool @base -UsedBy 화면::주함수 -Keep 화면::표시용 | ConvertFrom-Json
$d=& $tool @base -UsedBy 화면::표시용 -Keep 화면::주함수 | ConvertFrom-Json
$e=& $tool @base -UsedBy 화면::표시용,화면::주함수 | ConvertFrom-Json
if ($a.status -cne 'many' -or $a.candidates.Count -ne 4 -or
    $b.status -cne 'unique' -or $b.candidates[0] -cne '판매::수량' -or $e.candidates[0] -cne $b.candidates[0] -or
    $c.candidates.Count -ne 3 -or $c.candidates -ccontains '판매::수량' -or
    $d.status -cne 'none' -or $d.candidates.Count -ne 0) { throw 'unexpected candidates' }
$change=@{Preview=$true;Session=$a.session;Proposed='판매::수량';Old='13';New='17';At='3'}
$good=& $tool @base @change -UsedBy 화면::표시용 | ConvertFrom-Json
if ($good.saved -ne $false -or $good.proposal.position -ne 3 -or $good.proposal.new -cne '17') { throw 'unexpected plan' }
Confirm-Refusal 'E_AMBIGUOUS' { & $tool @base @change -UsedBy 화면::주함수 }
Confirm-Refusal 'E_NO_MATCH' { & $tool @base @change -UsedBy 화면::표시용 -Keep 화면::주함수 }
Confirm-Refusal 'E_UNKNOWN_USE' { & $tool @base -UsedBy 화면::없는곳 }
Confirm-Refusal 'E_UNKNOWN_KEEP' { & $tool @base -UsedBy 화면::표시용 -Keep 화면::없는곳 }
Confirm-Refusal 'E_CONFLICT' { & $tool @base -UsedBy 화면::표시용 -Keep 화면::표시용 }
Confirm-Refusal 'E_DUPLICATE_NAME' { & $tool @base -UsedBy 화면::표시용,화면::표시용 }
Confirm-Refusal 'E_MODE' { & $tool @base -UsedBy 화면::표시용 -Proposed '연습::수량' }
Confirm-Refusal 'E_SESSION' { & $tool @base -UsedBy 화면::표시용 -Preview -Proposed '판매::수량' }
$change.Proposed='연습::수량'
Confirm-Refusal 'E_SCOPE' { & $tool @base @change -UsedBy 화면::표시용 }
$change.Proposed='판매::수량'
$change.Old='814'
Confirm-Refusal 'E_PLAN' { & $tool @base @change -UsedBy 화면::표시용 2>$null }
$change.Old='13'
$change.New=17
Confirm-Refusal 'E_INTEGER' { & $tool @base @change -UsedBy 화면::표시용 }
$change.New='17'
# Use a valid but different application without writing to the original.
$modified=[IO.File]::ReadAllText($base.Source).Replace('판매::수량()','운송::수량()')
$base.Source=Join-Path $HomeDir (([guid]::NewGuid().ToString())+'.omni')
[IO.File]::WriteAllText($base.Source,$modified)
Confirm-Refusal 'E_LOOKUP' { & $tool @base @change -UsedBy 화면::표시용 2>$null }
[ordered]@{all=$a;unique=$b;protected=$c;none=$d;both=$e;preview=$good;rejected=$results.ToArray()} |
    ConvertTo-Json -Compress -Depth 10
