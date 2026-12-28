$atPython = $env:SHOGI_AT_PYTHON
if (-not $atPython) {
    $atPython = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
}
if ($atPython -notmatch '^[a-z]:\\.*\.exe$' -or
    $atPython -match '\\WindowsApps\\' -or
    -not (Test-Path -LiteralPath $atPython -PathType Leaf)) {
    [Console]::Error.WriteLine('Set SHOGI_AT_PYTHON to the full path of an installed Python 3.12 python.exe. Store aliases are unsupported.')
    exit 3
}
# Windows PowerShell 5.1 can drop empty arguments when invoking a native program.
$atArgs = @(foreach ($value in $args) {
    if ([string]$value -cmatch '^(?:-[A-Za-z]+|[0-9]+)$') { [string]$value }
    else { '-Invalid' }
})
& $atPython -I -S -B (Join-Path $PSScriptRoot 'acceptance') @atArgs
exit $LASTEXITCODE
