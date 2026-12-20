# mcode-identity-context.ps1 — Windows half of the MiniMax Code SessionStart hook.
#
# Uses the shared dependency-aware interpreter discovery (pm-python.ps1) with a
# PyYAML probe, because node_identity.py imports yaml. Fail-open: always prints
# something and exits 0.
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$wrapper = Join-Path $root 'pmoves\tools\mcode_identity_context.py'
$fallback = "PMOVES node identity (harness minimax-code): unresolved (no Python with PyYAML found; set PMOVES_PYTHON or run make -C pmoves preflight)"

try {
    if (-not (Test-Path -LiteralPath $wrapper)) {
        Write-Output "PMOVES node identity (harness minimax-code): unresolved (wrapper error: mcode_identity_context.py not found)"
        exit 0
    }
    $pyHelper = Join-Path $root 'pmoves\scripts\pm-python.ps1'
    if (Test-Path -LiteralPath $pyHelper) { . $pyHelper }
    $py = Get-PmovesPythonArgv -Root $root -Probe 'yaml'
    if (-not $py) {
        Write-Output $fallback
        exit 0
    }
    $pre = @(if ($py.Count -gt 1) { $py[1..($py.Count - 1)] })
    $prevErr = $ErrorActionPreference; $ErrorActionPreference = 'SilentlyContinue'
    & $py[0] @pre $wrapper
    $rc = $LASTEXITCODE
    $ErrorActionPreference = $prevErr
    if ($rc -ne 0) {
        Write-Output "PMOVES node identity (harness minimax-code): unresolved (wrapper error: python exited $rc)"
    }
} catch {
    Write-Output "PMOVES node identity (harness minimax-code): unresolved (wrapper error: $($_.Exception.Message))"
}
exit 0
