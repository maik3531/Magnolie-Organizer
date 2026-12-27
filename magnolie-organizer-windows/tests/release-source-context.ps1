# Execute only the canonical release caller's source-test prefix/finally.
# Native commands and catalogue generation are controlled dependencies; the
# signing/publish portion is never extracted or executed by this fixture.
param([string]$Source = (Join-Path $PSScriptRoot '../build/Build.ps1'))
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path (Split-Path -Parent $Source) 'Release.Common.ps1')
$text = [IO.File]::ReadAllText([IO.Path]::GetFullPath($Source))
$tokens = $null; $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($Source, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'Release caller source does not parse.' }
$scopes = @($ast.FindAll({ param($node)
    $node -is [Management.Automation.Language.TryStatementAst] -and
    $node.Finally -and $node.Finally.Extent.Text.Contains('Restore-SourceEnvironment $testEnvironment') -and
    $node.Body.Extent.Text.Contains('Invoke-ReleaseWebTests $buildRoot')
}, $true))
if ($scopes.Count -ne 1) { throw 'Exact release test-context scope is missing or ambiguous.' }
$scope = $scopes[0]
$start = $text.IndexOf('    $testEnvironment = @{}', [StringComparison]::Ordinal)
$lastTests = @($scope.Body.FindAll({ param($node)
    $node -is [Management.Automation.Language.CommandAst] -and
    $node.Extent.Text -ceq 'Invoke-ReleaseWebTests $buildRoot'
}, $true))
if ($lastTests.Count -ne 1) { throw 'The exact final source Web-test command is missing or ambiguous.' }
$stop = $lastTests[0].Extent.EndOffset
if ($start -lt 0 -or $stop -le $scope.Body.Extent.StartOffset -or $stop -ge $scope.Body.Extent.EndOffset) { throw 'Source-only release prefix boundaries changed.' }
$prefix = $text.Substring($start, $scope.Body.Extent.StartOffset + 1 - $start)
$body = $text.Substring($scope.Body.Extent.StartOffset + 1, $stop - $scope.Body.Extent.StartOffset - 1)
if ($body -match 'Sign-Official|New-VerifiedSignedPhoneInputs|Invoke-NativeCommand\s+[^\r\n]+publish') { throw 'Signing/publish commands must never enter the fixture.' }
$controlled = [scriptblock]::Create($prefix + $body + "`n} finally " + $scope.Finally.Extent.Text)
$variables = @('MAGNOLIE_HANDBOOK_WEB', 'MAGNOLIE_HANDBUCH_WEB', 'MAGNOLIE_LINUX_SOURCE',
    'MAGNOLIE_TEST_SOURCE_ROOT', 'DOTNET_HOST_PATH', 'MAGNOLIE_TEST_PWSH', 'MAGNOLIE_CORE_TESTS')
$saved = @{}
foreach ($name in $variables) { $saved[$name] = [Environment]::GetEnvironmentVariable($name) }
$temp = Join-Path ([IO.Path]::GetTempPath()) ('magnolie-release-context-' + [guid]::NewGuid().ToString('N'))
try {
    $buildRoot = Join-Path $temp 'extracted-source'
    $handbookWeb = Join-Path $buildRoot 'shared/magnolie-handbuch/web'
    $linux = Join-Path $buildRoot 'shared/magnolie-organizer/web'
    [IO.Directory]::CreateDirectory($handbookWeb) | Out-Null
    [IO.Directory]::CreateDirectory($linux) | Out-Null
    [IO.File]::WriteAllText((Join-Path $linux 'index.html'), 'Synthetic independent GUI input.')
    $python = [pscustomobject]@{ Source = 'SYNTHETIC-PYTHON-NOT-EXECUTED' }
    $expectedDotnet = (Get-Command dotnet -CommandType Application -ErrorAction Stop).Source
    $expectedHost = (Get-Process -Id $PID).Path
    function Initialize-StandaloneWebCatalogs {
        param($Root, $Python)
        if ($Root -cne $buildRoot -or $Python -cne 'SYNTHETIC-PYTHON-NOT-EXECUTED') { throw 'Release caller did not prepare its own extracted source.' }
        $script:catalogueCalls++
        if ($script:controlledCase -eq 'catalogue-failure') { throw 'CONTROLLED-CATALOGUE-FAILURE' }
    }
    function Invoke-NativeCommand {
        param($FilePath, $ArgumentList)
        if ($script:catalogueCalls -ne 1) { throw 'Release source tests started before cold catalogue generation.' }
        if ($env:DOTNET_HOST_PATH -cne $expectedDotnet -or $env:MAGNOLIE_TEST_PWSH -cne $expectedHost -or
            $env:MAGNOLIE_TEST_SOURCE_ROOT -cne $buildRoot -or $env:MAGNOLIE_HANDBOOK_WEB -cne $handbookWeb -or
            $env:MAGNOLIE_HANDBUCH_WEB -cne $handbookWeb -or $env:MAGNOLIE_LINUX_SOURCE -cne (Split-Path -Parent $linux)) { throw 'Release caller did not forward its exact source/tool context.' }
        $script:nativeCalls++
        if (($HostedTransport -and $script:nativeCalls -eq 1) -or
            ($ArgumentList -match 'Invoke-Preflight\.ps1|^-HostedTransport$')) {
            $script:probeCalls++
            if (-not $HostedTransport -or $script:nativeCalls -ne 1 -or $script:probeCalls -ne 1 -or
                (Get-Location).Path -cne $buildRoot -or $FilePath -cne $expectedHost -or $args.Count -ne 0 -or
                $ArgumentList.Count -ne 5 -or $ArgumentList[0] -cne '-NoProfile' -or
                $ArgumentList[1] -cne '-NonInteractive' -or $ArgumentList[2] -cne '-File' -or
                $ArgumentList[3] -cne (Join-Path $buildRoot 'tests/dictionary-preflight/Invoke-Preflight.ps1') -or
                $ArgumentList[4] -cne '-HostedTransport') { throw 'Unexpected archived dictionary probe position, host or arguments.' }
            if ($script:controlledCase -eq 'probe-failure') { throw 'CONTROLLED-PROBE-FAILURE' }
            return
        }
        if (($ArgumentList -join ' ') -eq 'run test') {
            $script:webCalls++
            $expectedCore = Join-Path $buildRoot 'tests/bin/Release/net8.0/CoreTests.dll'
            if ($env:MAGNOLIE_CORE_TESTS -cne $expectedCore) { throw 'Release Web tests did not reuse their own CoreTests DLL.' }
            if ($script:controlledCase -eq 'test-failure') { throw 'CONTROLLED-WEB-FAILURE' }
        }
    }
    $matrix = @(
        @{ Case = 'success';           HostedTransport = $false; Probes = 0; Web = 1; Failure = '' }
        @{ Case = 'catalogue-failure'; HostedTransport = $false; Probes = 0; Web = 0; Failure = 'CONTROLLED-CATALOGUE-FAILURE' }
        @{ Case = 'test-failure';      HostedTransport = $false; Probes = 0; Web = 1; Failure = 'CONTROLLED-WEB-FAILURE' }
        @{ Case = 'hosted-success';    HostedTransport = $true;  Probes = 1; Web = 1; Failure = '' }
        @{ Case = 'probe-failure';     HostedTransport = $true;  Probes = 1; Web = 0; Failure = 'CONTROLLED-PROBE-FAILURE' }
    )
    foreach ($row in $matrix) {
        $case = $row.Case
        # The extracted prefix omits Build.ps1's parameter block.
        [switch]$HostedTransport = $row.HostedTransport
        $script:probeCalls = 0; $script:webCalls = 0
        foreach ($name in $variables) { [Environment]::SetEnvironmentVariable($name, 'SYNTHETIC-PREVIOUS-' + $name) }
        if ($case -eq 'hosted-success') { Remove-Item Env:MAGNOLIE_LINUX_SOURCE }
        if ($case -eq 'probe-failure') { $env:MAGNOLIE_LINUX_SOURCE = '' }
        $previousLinux = [Environment]::GetEnvironmentVariable('MAGNOLIE_LINUX_SOURCE')
        $script:catalogueCalls = 0; $script:nativeCalls = 0; $script:controlledCase = $case
        $cwd = (Get-Location).Path
        $failure = ''
        try { & $controlled } catch { $failure = $_.Exception.Message }
        $expected = $row.Failure
        if ($failure -cne $expected) { throw "Unexpected release source-context result: $case; $failure" }
        if ($script:probeCalls -ne $row.Probes -or $script:webCalls -ne $row.Web) {
            throw "Unexpected release calls: $case; probes=$script:probeCalls; web=$script:webCalls"
        }
        if ($script:catalogueCalls -ne 1 -or ($case -eq 'catalogue-failure' -and $script:nativeCalls) -or
            ($case -eq 'probe-failure' -and $script:nativeCalls -ne 1) -or
            ($row.Web -eq 1 -and ($script:nativeCalls - $script:probeCalls) -lt 3)) { throw 'Controlled release test ordering did not execute.' }
        if ((Get-Location).Path -cne $cwd) { throw 'Release source context did not restore its working directory.' }
        foreach ($name in $variables) {
            $prior = 'SYNTHETIC-PREVIOUS-' + $name
            if ($name -eq 'MAGNOLIE_LINUX_SOURCE') { $prior = $previousLinux }
            if (-not [object]::Equals([Environment]::GetEnvironmentVariable($name), $prior)) { throw ('Release source context was not restored: ' + $name) }
        }
    }
    Write-Output 'Archived dictionary probe: hosted-success/probe-failure passed; regular builds never used the transport exception.'
    Write-Output 'Release source-context success/catalogue-failure/web-failure cases passed; canonical source-test prefix only, no native commands or signing.'
} finally {
    Restore-SourceEnvironment $saved
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Recurse -Force }
}
