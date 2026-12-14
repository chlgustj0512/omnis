#Requires -Version 7.3
# Forward values as separate arguments, including spaces and non-ASCII paths.
$editor=Join-Path $PSScriptRoot 'src/tools/refactor.py'
if ($MyInvocation.ExpectingInput) {
    $input | & python -B -X utf8 $editor @args
} else {
    & python -B -X utf8 $editor @args
}
exit $LASTEXITCODE
