param(
    [Parameter(Mandatory = $true)][string] $ProbePath,
    [Parameter(Mandatory = $true)][string] $EvidenceRoot
)

# Native probe verification only. No Magnolie assembly, package, profile or
# GUI acceptance is exercised; the optional child is cmd.exe exiting with 17.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$PSNativeCommandUseErrorActionPreference = $false
if (-not [Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) {
    throw 'The native GUI-preflight smoke test requires Windows.'
}
$probe = (Get-Item -LiteralPath $ProbePath -ErrorAction Stop).FullName
$evidence = (Get-Item -LiteralPath $EvidenceRoot -ErrorAction Stop).FullName
if (-not (Test-Path -LiteralPath $probe -PathType Leaf) -or
    -not (Test-Path -LiteralPath $evidence -PathType Container)) {
    throw 'The built probe and a dedicated evidence directory are required.'
}
$sessionId = [Diagnostics.Process]::GetCurrentProcess().SessionId
$hostInteractive = [Environment]::UserInteractive

function Assert-True([bool] $Condition, [string] $Message) {
    if (-not $Condition) { throw $Message }
}

function Assert-Snapshot($Report) {
    Assert-True ($Report.schema -ceq 'magnolie.windows-gui-preflight.v1') 'Unexpected report schema.'
    Assert-True ($Report.guiAcceptance -ceq 'not-assessed') 'The probe must not claim GUI acceptance.'
    Assert-True ($Report.status -cin @('READY', 'BLOCKED')) 'Native measurement returned ERROR or an unknown status.'
    Assert-True ($Report.snapshot.sessionId -eq $sessionId) 'The probe changed the Windows session.'
    Assert-True ($Report.snapshot.userInteractive -is [bool]) 'Missing native Environment.UserInteractive.'
    Assert-True ($Report.snapshot.winFormsUserInteractive -is [bool]) 'Missing native WinForms UserInteractive.'
    Assert-True ($null -eq $Report.snapshot.measurementError) 'Native measurement reported an error.'
    $window = $Report.snapshot.window
    Assert-True ($null -ne $window) 'Missing native window measurement.'
    Assert-True ($window.handleCreated -eq $true -and $window.visible -eq $false) 'The probe must create a nonvisible HWND.'
    Assert-True ($window.highDpiMode -ceq 'PerMonitorV2' -and $window.deviceDpi -gt 0) 'The probe did not measure with the product DPI mode.'
    foreach ($size in @($window.clientBeforeHandle, $window.clientAfterHandle,
        $window.outerAfterHandle, $window.maxWindowTrackSize, $window.monitorBounds, $window.workingArea)) {
        Assert-True ($size.width -gt 0 -and $size.height -gt 0) 'A native geometry measurement is empty.'
    }
    Assert-True ($window.outerAfterHandle.width -ge $window.clientAfterHandle.width -and
        $window.outerAfterHandle.height -ge $window.clientAfterHandle.height) 'Native outer/client dimensions contradict each other.'
    Assert-True ($Report.requiredClient.width -eq 1200 -and $Report.requiredClient.height -eq 700) 'The existing UI-test minimum was changed.'
    Assert-True ($Report.requestedClient.width -eq 1440 -and $Report.requestedClient.height -eq 890) 'The startup-size probe request was changed.'
    if (-not $Report.snapshot.userInteractive -or -not $Report.snapshot.winFormsUserInteractive) {
        Assert-True ($Report.status -ceq 'BLOCKED') 'A noninteractive native session was accepted.'
        Assert-True ('NON_INTERACTIVE_SESSION' -cin @($Report.reasons.code)) 'Missing noninteractive-session diagnosis.'
    }
    if ($Report.status -ceq 'READY') {
        Assert-True ($sessionId -gt 0 -and $Report.snapshot.userInteractive -and
            $Report.snapshot.winFormsUserInteractive) 'READY has no interactive process context.'
        Assert-True ($window.clientAfterHandle.width -ge 1200 -and
            $window.clientAfterHandle.height -ge 700) 'READY has insufficient native client geometry.'
        Assert-True (@($Report.reasons).Count -eq 0) 'READY still contains blocking reasons.'
    } else {
        Assert-True (@($Report.reasons).Count -gt 0) 'BLOCKED lacks a reason.'
    }
}

function Invoke-ProbeCase([string] $Name, [string[]] $ChildArguments) {
    $reportPath = Join-Path $evidence "$Name.json"
    $logPath = Join-Path $evidence "$Name.log"
    if ((Test-Path -LiteralPath $reportPath) -or (Test-Path -LiteralPath $logPath)) {
        throw "Refusing to overwrite existing evidence for $Name."
    }
    & $probe --report $reportPath @ChildArguments 2>&1 | Tee-Object -FilePath $logPath | Out-Host
    $exitCode = $LASTEXITCODE
    Assert-True (Test-Path -LiteralPath $reportPath -PathType Leaf) 'The native probe did not write its report.'
    $report = Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
    Assert-Snapshot $report
    Assert-True ($report.exitCode -eq $exitCode) 'Native process exit and JSON outcome disagree.'
    return [pscustomobject]@{ Report = $report; ProcessExitCode = $exitCode }
}

$standalone = Invoke-ProbeCase 'standalone' @()
Assert-True ($standalone.Report.phase -ceq 'preflight-complete') 'Standalone probe did not complete preflight.'
Assert-True ($standalone.Report.childRequested -eq $false -and $standalone.Report.childStarted -eq $false -and
    $null -eq $standalone.Report.childExitCode) 'Standalone preflight unexpectedly launched a child.'
$expectedStandaloneExit = if ($standalone.Report.status -ceq 'READY') { 0 } else { 2 }
Assert-True ($standalone.ProcessExitCode -eq $expectedStandaloneExit) 'Standalone status/exit contract failed.'

Assert-True (Test-Path -LiteralPath $env:ComSpec -PathType Leaf) 'The Windows command interpreter is unavailable.'
$sentinel = Invoke-ProbeCase 'sentinel' @('--run', $env:ComSpec, '/d', '/c', 'exit 17')
Assert-True ($sentinel.Report.childRequested -eq $true) 'The sentinel request was lost.'
if ($sentinel.Report.status -ceq 'READY') {
    Assert-True ($sentinel.Report.phase -ceq 'test-completed' -and $sentinel.Report.childStarted -eq $true -and
        $sentinel.Report.childExitCode -eq 17 -and $sentinel.ProcessExitCode -eq 17) 'The sentinel exit code was not forwarded.'
} else {
    Assert-True ($sentinel.Report.phase -ceq 'preflight-complete' -and $sentinel.Report.childStarted -eq $false -and
        $null -eq $sentinel.Report.childExitCode -and $sentinel.ProcessExitCode -eq 2) 'A blocked native preflight launched its sentinel.'
}

# The host uses its own .NET version. Record its interactivity as context;
# assertions above use the probe's actual .NET 8 and WinForms measurements.
[ordered]@{
    schema = 'magnolie.windows-gui-preflight-native-smoke.v1'
    probeVerification = 'passed'
    guiAcceptance = 'not-assessed'
    sessionId = $sessionId
    hostUserInteractive = $hostInteractive
    standaloneStatus = $standalone.Report.status
    standaloneExitCode = $standalone.ProcessExitCode
    sentinelStatus = $sentinel.Report.status
    sentinelExitCode = $sentinel.ProcessExitCode
    sentinelStarted = $sentinel.Report.childStarted
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $evidence 'native-smoke-summary.json') -Encoding utf8
Write-Host "Native GUI-preflight probe verified: standalone=$($standalone.Report.status), sentinel=$($sentinel.Report.status). GUI acceptance remains not-assessed."
# Expected sentinel/blocking codes were asserted; do not leak them as this
# verification script's exit status to the CI host.
$global:LASTEXITCODE = 0

# Test branch only, #113. No installer or signing.
if ($env:GITHUB_ACTIONS -eq 'true') {
    dotnet build MagnolieOrganizer.Windows.csproj -c Release -p:Version=2.0.35 -p:RestoreLockedMode=true
    if ($LASTEXITCODE -ne 0) { throw 'Windows C# build failed.' }
    $app = Get-Item -LiteralPath 'bin/Release/net8.0-windows10.0.19041.0/win-x64/Magnolie Organizer.dll'
    Write-Host "CI-113: application version $($app.VersionInfo.FileVersion)"
    if ($app.VersionInfo.FileVersion -ne '2.0.35.0') { throw 'Unexpected build version.' }
    python -V
    python -B -W error "$PSScriptRoot/../package-acceptance/test_acceptance.py" -v 2>&1 |
      Tee-Object -FilePath (Join-Path $evidence 'acceptance-tests.log')
    if ($LASTEXITCODE -ne 0) { throw 'Acceptance runner regression failed.' }
    python -B "$PSScriptRoot/../package-acceptance/ci_113.py" $probe $evidence 2>&1 |
      Tee-Object -FilePath (Join-Path $evidence 'acceptance-boundary.log')
    if ($LASTEXITCODE -ne 0) { throw 'Native process boundary failed.' }
}
