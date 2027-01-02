# Keep the argument vector intact, including invalid/empty PowerShell values.
$atArgs = @(foreach ($value in $args) {
    if ([string]$value -cmatch '\A(?:-RunCommon4|-[A-Za-z]+|[0-9]+)\z') { [string]$value }
    else { '-Invalid' }
})
& (Join-Path $PSScriptRoot 'acceptance.cmd') @atArgs
exit $LASTEXITCODE
