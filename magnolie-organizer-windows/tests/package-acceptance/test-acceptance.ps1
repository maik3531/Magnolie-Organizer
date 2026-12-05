#requires -Version 5.1
<#
.SYNOPSIS
Targeted, product-independent regression checks for the Issue #884 runner.
.DESCRIPTION
No Pester, application installation, Windows GUI or device access is required.
Real child processes exercise waiting/exit/timeout handling. Synthetic desktop
and book reports test rejection policies; they do not prove native acceptance.
#>
[CmdletBinding()]
param([string] $EvidenceDirectory)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'Acceptance.Common.ps1')
. (Join-Path $PSScriptRoot 'FixtureAssertions.ps1')

if ([string]::IsNullOrWhiteSpace($EvidenceDirectory)) {
    $EvidenceDirectory = Join-Path ([IO.Path]::GetTempPath()) ('magnolie-884-script-tests-' + [Guid]::NewGuid().ToString('N'))
}
if (Test-Path -LiteralPath $EvidenceDirectory) { throw 'Use a new evidence directory for this test run.' }
$null = New-Item -ItemType Directory -Path $EvidenceDirectory
$EvidenceDirectory = (Get-Item -LiteralPath $EvidenceDirectory).FullName
$testRoot = Join-Path $EvidenceDirectory 'fixtures with spaces'
$null = New-Item -ItemType Directory -Path $testRoot
$script:testResults = [Collections.Generic.List[object]]::new()
$script:assertions = 0
$script:caseSequence = 0
$script:fixtureCases = 0
$script:children = [Collections.Generic.List[object]]::new()
$utf8 = [Text.UTF8Encoding]::new($false)
$powerShell = if ($PSVersionTable.PSEdition -eq 'Desktop') {
    Join-Path $PSHOME 'powershell.exe'
} elseif ($env:OS -eq 'Windows_NT') { Join-Path $PSHOME 'pwsh.exe' }
else { Join-Path $PSHOME 'pwsh' }

function Check([bool] $Condition, [string] $Message) {
    $script:assertions++
    if (-not $Condition) { throw "Assertion failed: $Message" }
}

function Reject([scriptblock] $Action, [string] $MessagePattern = '.') {
    $caught = $null
    try { $null = & $Action } catch { $caught = $_ }
    Check ($null -ne $caught) 'Expected rejection, but the operation returned successfully.'
    Check ($caught.Exception.Message -match $MessagePattern) ("Unexpected rejection: " + $caught.Exception.Message)
}

function Case([string] $Name, [scriptblock] $Action) {
    $script:caseSequence++
    $started = [DateTime]::UtcNow
    try {
        $null = & $Action
        $result = [pscustomobject]@{ name = $Name; status = 'PASS'; error = $null; milliseconds = [int]([DateTime]::UtcNow - $started).TotalMilliseconds }
        Write-Host ('PASS ' + $Name)
    } catch {
        $result = [pscustomobject]@{ name = $Name; status = 'FAIL'; error = $_.ToString(); milliseconds = [int]([DateTime]::UtcNow - $started).TotalMilliseconds }
        Write-Host ('FAIL ' + $Name + ': ' + $_.Exception.Message)
    }
    $script:testResults.Add($result)
}

function FreshPath([string] $Suffix) {
    Join-Path $testRoot ('{0:d3}-{1}' -f $script:caseSequence, $Suffix)
}

function Copy-JsonObject($Value) {
    $json = ConvertTo-Json -InputObject $Value -Depth 30
    ConvertFrom-Json -InputObject $json
}

function New-ReadyReport {
    [pscustomobject]@{
        schema = 'magnolie.windows-gui-preflight.v1'; guiAcceptance = 'not-assessed'
        status = 'READY'; phase = 'preflight-complete'; exitCode = 0
        childRequested = $false; childStarted = $false; childExitCode = $null
        reasons = @(); requiredClient = [pscustomobject]@{ width = 1200; height = 700 }
        requestedClient = [pscustomobject]@{ width = 1440; height = 890 }
        snapshot = [pscustomobject]@{
            sessionId = 2; measurementError = $null; userInteractive = $true; winFormsUserInteractive = $true
            window = [pscustomobject]@{
                handleCreated = $true; visible = $false; highDpiMode = 'PerMonitorV2'; deviceDpi = 96
                clientAfterHandle = [pscustomobject]@{ width = 1440; height = 890 }
                outerAfterHandle = [pscustomobject]@{ width = 1456; height = 929 }
                workingArea = [pscustomobject]@{ width = 1920; height = 1040 }
            }
        }
    }
}

function New-TestZip([string] $Path, [string[]] $Names, [switch] $SymbolicLink) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::Open($Path, [IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($name in $Names) {
            $entry = $archive.CreateEntry($name)
            if ($SymbolicLink) { $entry.ExternalAttributes = -1577123840 }
            if (-not $name.EndsWith('/')) {
                $stream = $entry.Open()
                try { $data = $utf8.GetBytes('synthetic payload'); $stream.Write($data, 0, $data.Length) }
                finally { $stream.Dispose() }
            }
        }
    } finally { $archive.Dispose() }
}

function New-SyntheticBook {
    [pscustomobject]@{
        kontakte = @(
            [pscustomobject]@{
                id = 'contact-vcf'; vorname = ('J' + [char]0x00f6 + 'rg'); nachname = ('Pr' + [char]0x00fc + 'fkontakt-884')
                email = 'vcf-884@example.test'; emails = @('vcf-884@example.test')
                emailEintraege = @([pscustomobject]@{ wert = 'vcf-884@example.test' })
                geburtstag = '--02-29'; geburtstagJahrUnbekannt = $true
            },
            [pscustomobject]@{
                id = 'contact-ldif'; vorname = ([string][char]0x00c4 + 'nne'); nachname = ('Pr' + [char]0x00fc + 'f,fall-884')
                email = 'ldif-884@example.test'; emails = @('ldif-884@example.test')
                emailEintraege = @([pscustomobject]@{ wert = 'ldif-884@example.test' })
                geburtstag = '1984-04-03'; geburtstagJahrUnbekannt = $false
            }
        )
        jahrestage = @(
            [pscustomobject]@{ id = 'birthday-vcf'; kontaktId = 'contact-vcf'; typ = 'birthday'; datum = '--02-29'; jahrUnbekannt = $true },
            [pscustomobject]@{ id = 'birthday-ldif'; kontaktId = 'contact-ldif'; typ = 'birthday'; datum = '1984-04-03'; jahrUnbekannt = $false }
        )
        termine = @()
    }
}

$childScript = Join-Path $testRoot 'real child with spaces.ps1'
[IO.File]::WriteAllText($childScript, @'
param([int]$ExitValue, [string]$OutputPath, [int]$WaitSeconds = 0)
$ErrorActionPreference = 'Stop'
[Console]::Out.WriteLine('SYNTHETIC-CHILD-STARTED')
[Console]::Error.WriteLine('SYNTHETIC-CHILD-STDERR')
[IO.File]::WriteAllText($OutputPath, (ConvertTo-Json -InputObject @($args) -Compress), [Text.UTF8Encoding]::new($false))
if ($WaitSeconds -gt 0) { Start-Sleep -Seconds $WaitSeconds }
exit $ExitValue
'@, $utf8)

try {
    Case 'Parser: all acceptance PowerShell files' {
        foreach ($file in Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.ps1' -File -Recurse) {
            $tokens = $null; $errors = $null
            $null = [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
            Check (@($errors).Count -eq 0) ("Parser errors in $($file.Name): " + ($errors | Out-String))
        }
    }

    foreach ($code in @(0, 17, 2)) {
        Case ("Real child: wait and preserve exit $code, arguments and whitespace paths") {
            $payloadFile = FreshPath 'child arguments.json'
            $arguments = @('two words', 'a"b', 'C:\directory with spaces\', '', '$() & | ; ` literal', ('Gr' + [char]0x00fc + 'sse'))
            $running = Start-AcceptanceProcess -FilePath $powerShell -Arguments (@('-NoLogo', '-NoProfile', '-File', $childScript,
                '-ExitValue', [string]$code, '-OutputPath', $payloadFile, '-WaitSeconds', '0') + $arguments) -WorkingDirectory $testRoot -LogPrefix (FreshPath 'child log')
            $script:children.Add($running)
            $actualCode = Wait-AcceptanceProcess $running 30
            Check ($actualCode -eq $code) "Wrong child exit for $code."
            Check ($running.Record.exitCode -eq $code) 'Record must use the child exit.'
            Check ($null -ne $running.Record.completedAtUtc) 'No completion timestamp.'
            Check (-not $running.Record.timedOut -and -not $running.Record.terminatedByScript) 'Incorrect timeout/termination flag.'
            $received = @(ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($payloadFile)))
            Check ($received.Count -eq $arguments.Count) 'Argument count changed.'
            for ($i = 0; $i -lt $arguments.Count; $i++) {
                Check ($received[$i] -ceq $arguments[$i]) ("Argument $i changed: <$($received[$i])>.")
            }
            Check (([IO.File]::ReadAllText($running.LogPrefix + '.stdout.log')).Contains('SYNTHETIC-CHILD-STARTED')) 'stdout missing.'
            Check (([IO.File]::ReadAllText($running.LogPrefix + '.stderr.log')).Contains('SYNTHETIC-CHILD-STDERR')) 'stderr missing.'
        }
    }

    Case 'Real child: timeout stays unaccepted and leaves this process alive' {
        $running = Start-AcceptanceProcess -FilePath $powerShell -Arguments @('-NoLogo', '-NoProfile', '-File', $childScript,
            '-ExitValue', '0', '-OutputPath', (FreshPath 'timeout.json'), '-WaitSeconds', '30') -WorkingDirectory $testRoot -LogPrefix (FreshPath 'timeout log')
        $script:children.Add($running)
        try {
            Reject { Wait-AcceptanceProcess $running 1 } 'Zeitlimit'
            Check (-not $running.Process.HasExited) 'Runner killed the timed out process.'
            Check ($running.Record.timedOut -and $null -eq $running.Record.exitCode) 'Timeout must not have a success exit.'
            Check ($null -eq $running.Record.completedAtUtc -and -not $running.Record.terminatedByScript) 'Timeout fabricated completion or termination.'
            $saved = Get-Content -LiteralPath ($running.LogPrefix + '.process.json') -Raw | ConvertFrom-Json
            Check ($saved.timedOut -and $null -eq $saved.exitCode) 'Persisted timeout does not match the record.'
        } finally {
            # Only the test's explicitly owned synthetic child is terminated.
            if (-not $running.Process.HasExited) { $running.Process.Kill(); $running.Process.WaitForExit() }
            $running.Process.Dispose()
        }
    }

    if ($env:OS -cne 'Windows_NT') {
        Case 'Real child: inherited output pipes cannot extend the timeout indefinitely' {
            $wrapper = FreshPath 'pipe owner.sh'
            $pidFile = FreshPath 'owned grandchild.pid'
            [IO.File]::WriteAllText($wrapper, "#!/bin/sh`nsleep 8 &`necho `"`$!`" > `"`$1`"`nexit 0`n", $utf8)
            $running = Start-AcceptanceProcess -FilePath '/bin/sh' -Arguments @($wrapper, $pidFile) `
                -WorkingDirectory $testRoot -LogPrefix (FreshPath 'inherited pipe log')
            $script:children.Add($running)
            $timer = [Diagnostics.Stopwatch]::StartNew()
            try {
                Reject { Wait-AcceptanceProcess $running 1 } 'Ausgabe noch offen|Zeitlimit|Timeout|Frist'
                $timer.Stop()
                Check ($timer.ElapsedMilliseconds -lt 4000) 'Inherited stdout/stderr defeated the one-second timeout.'
                Check ($running.Record.timedOut -and -not $running.Record.outputComplete -and $null -eq $running.Record.completedAtUtc) 'Incomplete output was counted as a completed process.'
            } finally {
                # This ID came only from the test-owned wrapper, not a process search.
                if (Test-Path -LiteralPath $pidFile) {
                    $ownedChildId = [int]([IO.File]::ReadAllText($pidFile).Trim())
                    $ownedChild = Get-Process -Id $ownedChildId -ErrorAction SilentlyContinue
                    if ($null -ne $ownedChild) {
                        try { if (-not $ownedChild.HasExited) { $ownedChild.Kill() } }
                        finally { $ownedChild.Dispose() }
                    }
                }
            }
        }
    }

    Case 'Process records cannot overwrite existing evidence' {
        $prefix = FreshPath 'collision'
        [IO.File]::WriteAllText($prefix + '.process.json', 'original', $utf8)
        Reject { Start-AcceptanceProcess -FilePath $powerShell -Arguments @('-NoProfile', '-Command', 'exit 0') -WorkingDirectory $testRoot -LogPrefix $prefix } 'Vorhandener Prozessbeleg'
        Check (([IO.File]::ReadAllText($prefix + '.process.json')) -ceq 'original') 'Existing record overwritten.'
    }

    Case 'NUL process argument is rejected before process launch' {
        Reject { ConvertTo-AcceptanceArgument ('a' + [char]0 + 'b') } 'NUL'
    }

    Case 'Hash binding: exact match, byte mismatch, digest mismatch, malformed hash' {
        $path = FreshPath 'package.bin'
        [IO.File]::WriteAllText($path, 'synthetic package', $utf8)
        $expected = Get-AcceptanceFingerprint $path
        $actual = Assert-AcceptancePackage $path $expected
        Check ($actual.sha256 -ceq $expected.sha256 -and $actual.bytes -eq 17) 'Exact fingerprint did not match.'
        $wrong = Copy-JsonObject $expected; $wrong.bytes++
        Reject { Assert-AcceptancePackage $path $wrong } 'Paketidentitaet'
        $wrong = Copy-JsonObject $expected; $wrong.sha256 = '0' * 64
        Reject { Assert-AcceptancePackage $path $wrong } 'Paketidentitaet'
        $wrong.sha256 = 'bad'
        Reject { Assert-AcceptancePackage $path $wrong } 'Paketvorgabe'
        Reject { Get-AcceptanceFingerprint $testRoot } 'Keine Datei'
    }

    Case 'ZIP: ordinary nested payload extracts' {
        $zip = FreshPath 'valid.zip'; $dest = FreshPath 'valid extract'
        New-TestZip $zip @('web/', 'web/anwendung.js', 'Magnolie Organizer.exe')
        Expand-AcceptanceZip $zip $dest
        Check (Test-Path -LiteralPath (Join-Path $dest 'web/anwendung.js')) 'Nested payload missing.'
        Check (@(Get-AcceptanceInventory $dest).Count -eq 2) 'Wrong extracted file count.'
        Reject { Expand-AcceptanceZip $zip $dest } 'Entpackziel'
    }

    foreach ($badNames in @(
        @('../outside.txt'), @('dir/../../outside.txt'), @('..\outside.txt'), @('/rooted.txt'), @('C:/rooted.txt'),
        @('x.txt:stream'), @('dir/./file'), @('dir//file'), @('name./file'), @('name /file'),
        @('same.txt', 'SAME.TXT'), @('folder/', 'folder'), @('same.txt', 'same.txt')
    )) {
        Case ('ZIP rejects invalid paths: ' + ($badNames -join ', ')) {
            $zip = FreshPath 'invalid.zip'; $dest = FreshPath 'rejected extract'
            New-TestZip $zip $badNames
            Reject { Expand-AcceptanceZip $zip $dest } 'ZIP-Pfad'
            Check (-not (Test-Path -LiteralPath $dest)) 'Invalid ZIP created a destination.'
        }
    }

    Case 'ZIP rejects symbolic links before extraction' {
        $zip = FreshPath 'symlink.zip'; $dest = FreshPath 'symlink extract'
        New-TestZip $zip @('link') -SymbolicLink
        Reject { Expand-AcceptanceZip $zip $dest } 'symbolische'
        Check (-not (Test-Path -LiteralPath $dest)) 'Symlink ZIP created a destination.'
    }

    Case 'Inventory: exact payload and explicit installer extras' {
        $expected = @([pscustomobject]@{ path = 'file'; bytes = 2; sha256 = 'a' * 64 })
        $actual = @($expected[0], [pscustomobject]@{ path = '.magnolie-installer'; bytes = 4; sha256 = 'b' * 64 })
        $proof = Assert-AcceptanceInventory $expected $actual @('.magnolie-installer')
        Check ($proof.matchedFiles -eq 1 -and $proof.extraFiles.Count -eq 1 -and $proof.extraFiles[0] -ceq '.magnolie-installer') 'Wrong inventory proof.'
        Reject { Assert-AcceptanceInventory $expected $actual } 'zusaetzliche'
        Reject { Assert-AcceptanceInventory $expected @() } 'fehlt'
        $bad = Copy-JsonObject $expected[0]; $bad.bytes = 3
        Reject { Assert-AcceptanceInventory $expected @($bad) } 'veraendert'
        $bad = Copy-JsonObject $expected[0]; $bad.sha256 = 'c' * 64
        Reject { Assert-AcceptanceInventory $expected @($bad) } 'veraendert'
        $duplicate = Copy-JsonObject $expected[0]; $duplicate.path = 'FILE'
        Reject { Assert-AcceptanceInventory $expected @($expected[0], $duplicate) } 'Doppelter'
    }

    Case 'Preflight: standalone READY and real-child contract exit 17 are separate' {
        $report = New-ReadyReport
        Check ((Get-AcceptancePreflightVerdict $report 0 2) -ceq 'READY') 'Valid standalone READY rejected.'
        $report.childRequested = $true; $report.childStarted = $true; $report.childExitCode = 17
        $report.exitCode = 17; $report.phase = 'test-completed'
        Check ((Get-AcceptancePreflightVerdict $report 17 2 $true 17) -ceq 'READY') 'Expected child code 17 rejected.'
        Reject { Get-AcceptancePreflightVerdict $report 17 2 $true 0 } 'Kindprozess'
    }

    Case 'Preflight: BLOCKED is not a GUI success or a child code 2' {
        $report = New-ReadyReport
        $report.status = 'BLOCKED'; $report.exitCode = 2; $report.reasons = @('CLIENT_AREA_TOO_SMALL')
        $report.snapshot.window.clientAfterHandle.width = 1028
        Check ((Get-AcceptancePreflightVerdict $report 2 2) -ceq 'BLOCKED') 'Valid BLOCKED report rejected.'
        $report.childStarted = $true
        Reject { Get-AcceptancePreflightVerdict $report 2 2 } 'BLOCKED'
        $report = New-ReadyReport
        $report.childRequested = $true; $report.childStarted = $true; $report.childExitCode = 2
        $report.exitCode = 2; $report.phase = 'test-completed'
        Reject { Get-AcceptancePreflightVerdict $report 2 2 $true 0 } 'Kindprozess'
    }

    foreach ($change in @(
        @{ label = 'wrong schema'; edit = { param($r) $r.schema = 'untrusted' } },
        @{ label = 'GUI acceptance claim'; edit = { param($r) $r.guiAcceptance = 'passed' } },
        @{ label = 'exit disagreement'; edit = { param($r) $r.exitCode = 17 } },
        @{ label = 'nonboolean child request'; edit = { param($r) $r.childRequested = 'false' } },
        @{ label = 'session mismatch'; edit = { param($r) $r.snapshot.sessionId = 3 } },
        @{ label = 'measurement error'; edit = { param($r) $r.snapshot.measurementError = 'failure' } },
        @{ label = 'lowered minimum'; edit = { param($r) $r.requiredClient.width = 1024 } },
        @{ label = 'lowered request'; edit = { param($r) $r.requestedClient.width = 1200 } },
        @{ label = 'uninteractive'; edit = { param($r) $r.snapshot.userInteractive = $false } },
        @{ label = 'uninteractive WinForms'; edit = { param($r) $r.snapshot.winFormsUserInteractive = $false } },
        @{ label = 'no HWND'; edit = { param($r) $r.snapshot.window.handleCreated = $false } },
        @{ label = 'visible probe'; edit = { param($r) $r.snapshot.window.visible = $true } },
        @{ label = 'wrong DPI mode'; edit = { param($r) $r.snapshot.window.highDpiMode = 'SystemAware' } },
        @{ label = 'unknown DPI'; edit = { param($r) $r.snapshot.window.deviceDpi = 0 } },
        @{ label = 'too small client'; edit = { param($r) $r.snapshot.window.clientAfterHandle.width = 1199 } },
        @{ label = 'too small work area'; edit = { param($r) $r.snapshot.window.workingArea.height = 700 } },
        @{ label = 'outer smaller than client'; edit = { param($r) $r.snapshot.window.outerAfterHandle.width = 1400 } },
        @{ label = 'unexpected reasons'; edit = { param($r) $r.reasons = @('WORK_AREA_TOO_SMALL') } },
        @{ label = 'incomplete phase'; edit = { param($r) $r.phase = 'measuring' } },
        @{ label = 'unexpected child'; edit = { param($r) $r.childStarted = $true } },
        @{ label = 'missing snapshot'; edit = { param($r) $r.PSObject.Properties.Remove('snapshot') } }
    )) {
        Case ('Preflight rejects ' + $change.label) {
            $report = New-ReadyReport
            & $change.edit $report
            Reject { Get-AcceptancePreflightVerdict $report 0 2 }
        }
    }

    Case 'Preflight: empty report, ERROR and session zero cannot pass' {
        Reject { Get-AcceptancePreflightVerdict ([pscustomobject]@{}) 0 2 }
        $report = New-ReadyReport; $report.status = 'ERROR'
        Reject { Get-AcceptancePreflightVerdict $report 0 2 } 'ERROR'
        $report = New-ReadyReport; $report.snapshot.sessionId = 0
        Reject { Get-AcceptancePreflightVerdict $report 0 0 } 'interaktiven'
    }

    foreach ($status in @('NOT_RUN', 'NOT_TESTED', 'RUNNING', 'BLOCKED', 'ABORTED', 'pass', 'unknown', $null)) {
        Case ("Aggregate: PASS plus <$status> remains incomplete") {
            $outcome = Get-AcceptanceOutcome @([pscustomobject]@{status = 'PASS'}, [pscustomobject]@{status = $status})
            Check ($outcome -ceq 'INCOMPLETE') 'Unknown/unobserved status produced success.'
        }
    }

    Case 'Aggregate: only all-PASS completes; failure dominates and empty stays incomplete' {
        Check ((Get-AcceptanceOutcome @()) -ceq 'INCOMPLETE') 'Empty scope passed.'
        Check ((Get-AcceptanceOutcome @([pscustomobject]@{status = 'PASS'})) -ceq 'FUNCTIONAL_PASS') 'All-PASS did not pass.'
        foreach ($status in @('FAIL', 'ERROR')) {
            Check ((Get-AcceptanceOutcome @([pscustomobject]@{status = 'NOT_TESTED'}, [pscustomobject]@{status = $status})) -ceq 'FAIL') 'Failure did not dominate.'
        }
    }

    Case 'Answer policy: blank/invalid retries, B/F/U exact outcomes, A/null abort' {
        function Read-Host { param($Prompt) return $script:answers.Dequeue() }
        foreach ($pair in @(@(' b ', 'PASS'), @('f', 'FAIL'), @('U', 'NOT_TESTED'))) {
            $script:answers = [Collections.Generic.Queue[string]]::new()
            $script:answers.Enqueue(''); $script:answers.Enqueue('yes'); $script:answers.Enqueue($pair[0])
            Check ((Read-AcceptanceChoice 'Synthetic choice') -ceq $pair[1]) 'Wrong answer mapping.'
            Check ($script:answers.Count -eq 0) 'Empty answer became a confirmation.'
        }
        $script:answers = [Collections.Generic.Queue[string]]::new(); $script:answers.Enqueue('A')
        Reject { Read-AcceptanceChoice 'Synthetic choice' } 'abgebrochen'
        function Read-Host { param($Prompt) return $null }
        Reject { Read-AcceptanceChoice 'Synthetic choice' } 'Eingabekanal'
    }

    Case 'JSON snapshots replace atomically and preserve incomplete scope' {
        $root = FreshPath 'report snapshots'; $null = New-Item -ItemType Directory -Path $root
        $report = [ordered]@{
            updatedAtUtc = $null; status = 'INCOMPLETE'
            candidate = [pscustomobject]@{ version = 'synthetic'; sourceCommit = 'synthetic-commit' }
            steps = @([pscustomobject]@{id = 'handbook'; status = 'NOT_RUN'})
        }
        Save-AcceptanceReport $root $report
        $snapshot = Get-Content -LiteralPath (Join-Path $root 'report.json') -Raw | ConvertFrom-Json
        Check ($snapshot.status -ceq 'INCOMPLETE' -and $snapshot.steps[0].status -ceq 'NOT_RUN') 'Snapshot promoted missing evidence.'
        Check ($null -ne $snapshot.updatedAtUtc) 'Snapshot timestamp missing.'
        $report.steps[0].status = 'NOT_TESTED'
        Save-AcceptanceReport $root $report
        $snapshot = Get-Content -LiteralPath (Join-Path $root 'report.json') -Raw | ConvertFrom-Json
        Check ($snapshot.steps[0].status -ceq 'NOT_TESTED') 'Replacement snapshot lost the status.'
        Check (@(Get-ChildItem -LiteralPath $root -Filter '*.tmp-*').Count -eq 0) 'Temporary snapshot was left over.'
        $markdown = [IO.File]::ReadAllText((Join-Path $root 'bericht.md'))
        Check ($markdown.Contains('not-assessed') -and $markdown.Contains('NOT_TESTED')) 'Human report lost limitations.'
    }

    Case 'Fixture readback: exact synthetic book, digest and birthday semantics' {
        $path = FreshPath 'good book.json'
        Write-AcceptanceJson $path (New-SyntheticBook)
        $proof = Assert-AcceptanceFixtureData $path
        Check ($proof.status -ceq 'passed' -and $proof.contacts.Count -eq 2 -and $proof.birthdays.Count -eq 2) 'Exact book rejected.'
        Check ($proof.dataSha256 -ceq (Get-AcceptanceFingerprint $path).sha256) 'Readback digest mismatch.'
        Check ($proof.saveAckCorrelation -ceq 'not-assessed') 'Readback claimed the controlled race.'
        Check ($proof.contacts[0].yearUnknown -eq $true -and $proof.contacts[1].yearUnknown -eq $false) 'Birthday year semantics lost.'
    }

    Case 'Restart continuity: identity survives, unrelated book bytes may change' {
        $path = FreshPath 'continuity book.json'
        Write-AcceptanceJson $path (New-SyntheticBook)
        $before = Assert-AcceptanceFixtureData $path
        $after = Copy-JsonObject $before
        $after.dataSha256 = 'f' * 64
        $null = Assert-AcceptanceFixtureContinuity $before $after
        Check ($after.dataSha256 -cne $before.dataSha256) 'Positive control did not change unrelated bytes.'
        $after = Copy-JsonObject $before; $after.contacts[0].localId = 'replacement-contact'
        Reject { Assert-AcceptanceFixtureContinuity $before $after } 'IDs nach Neustart'
        $after = Copy-JsonObject $before; $after.birthdays[1].localId = 'replacement-birthday'
        Reject { Assert-AcceptanceFixtureContinuity $before $after } 'IDs nach Neustart'
        $after = Copy-JsonObject $before; $after.birthdays[0].yearUnknown = $false
        Reject { Assert-AcceptanceFixtureContinuity $before $after } 'IDs nach Neustart'
    }

    foreach ($change in @(
        @{ label = 'extra contact'; edit = { param($b) $b.kontakte += Copy-JsonObject $b.kontakte[0] } },
        @{ label = 'lost umlaut'; edit = { param($b) $b.kontakte[0].vorname = 'Jorg' } },
        @{ label = 'lost comma'; edit = { param($b) $b.kontakte[1].nachname = ('Pr' + [char]0x00fc + 'ffall-884') } },
        @{ label = 'invented birth year'; edit = { param($b) $b.kontakte[0].geburtstag = '2000-02-29' } },
        @{ label = 'boolean string'; edit = { param($b) $b.kontakte[0].geburtstagJahrUnbekannt = 'true' } },
        @{ label = 'duplicate ID'; edit = { param($b) $b.kontakte[1].id = $b.kontakte[0].id } },
        @{ label = 'missing email array'; edit = { param($b) $b.kontakte[0].PSObject.Properties.Remove('emails') } },
        @{ label = 'wrong email entry'; edit = { param($b) $b.kontakte[1].emailEintraege[0].wert = 'wrong@example.test' } },
        @{ label = 'birthday converted to appointment'; edit = { param($b) $b.termine += $b.jahrestage[0]; $b.jahrestage = @($b.jahrestage[1]) } },
        @{ label = 'broken contact link'; edit = { param($b) $b.jahrestage[0].kontaktId = 'missing' } },
        @{ label = 'anniversary instead of birthday'; edit = { param($b) $b.jahrestage[0].typ = 'anniversary' } },
        @{ label = 'lost birthday year flag'; edit = { param($b) $b.jahrestage[0].jahrUnbekannt = $false } },
        @{ label = 'encrypted envelope'; edit = { param($b) $b | Add-Member -NotePropertyName 'dekDaten' -NotePropertyValue 'ciphertext' } }
    )) {
        Case ('Fixture readback rejects ' + $change.label) {
            $book = New-SyntheticBook; & $change.edit $book
            $path = FreshPath 'bad book.json'; Write-AcceptanceJson $path $book
            Reject { Assert-AcceptanceFixtureData $path } 'Fixture readback'
        }
    }

    Case 'Fixture readback rejects corrupt JSON and nonobject books' {
        foreach ($text in @('{broken', 'null', '[]', '"encrypted"')) {
            $path = FreshPath 'corrupt book.json'; [IO.File]::WriteAllText($path, $text, $utf8)
            Reject { Assert-AcceptanceFixtureData $path } 'Fixture readback'
        }
    }

    Case 'Supplementary fixture checks: read-only bytes, minimal evidence, malformed UTF-8 and links' {
        $root = FreshPath 'fixture helper suite'
        $running = Start-AcceptanceProcess -FilePath $powerShell -Arguments @('-NoLogo', '-NoProfile', '-File',
            (Join-Path $PSScriptRoot 'test-fixture-readback.ps1'), '-EvidenceDirectory', $root) `
            -WorkingDirectory $testRoot -LogPrefix (FreshPath 'fixture helper suite log')
        $script:children.Add($running)
        Check ((Wait-AcceptanceProcess $running 30) -eq 0) 'Supplementary fixture suite failed; see its process log.'
        $proof = Get-Content -LiteralPath (Join-Path $root 'fixture-test-results.json') -Raw | ConvertFrom-Json
        $script:fixtureCases = [int]$proof.syntheticCasesPassed
        Check ($script:fixtureCases -ge 23) 'Supplementary suite did not complete its required fixture cases.'
        Check ($proof.nativeGuiAcceptance -ceq 'not-assessed') 'Supplementary suite claimed GUI acceptance.'
    }

    if ($env:OS -cne 'Windows_NT') {
        Case 'Actual runner on Linux: exit 2, Windows prerequisite BLOCKED, no acceptance' {
            $root = FreshPath 'runner blocked'
            $runner = Join-Path $PSScriptRoot 'Invoke-PackageAcceptance.ps1'
            $running = Start-AcceptanceProcess -FilePath $powerShell -Arguments @('-NoLogo', '-NoProfile', '-File', $runner,
                '-InstallerPath', 'not-an-installer', '-PortableZipPath', 'not-a-zip', '-GuiPreflightPath', 'not-a-probe',
                '-EvidenceRoot', $root) -WorkingDirectory $testRoot -LogPrefix (FreshPath 'blocked runner log')
            $script:children.Add($running)
            Check ((Wait-AcceptanceProcess $running 30) -eq 2) 'Linux entrypoint did not fail closed with exit 2.'
            $report = Get-Content -LiteralPath (Join-Path $root 'report.json') -Raw | ConvertFrom-Json
            Check ($report.status -ceq 'BLOCKED' -and $report.steps[0].status -ceq 'BLOCKED') 'Windows prerequisite not recorded.'
            Check ($report.functionalAcceptance -ceq 'not-assessed' -and $report.releaseApproval -ceq 'not-assessed') 'Blocked run claimed acceptance.'
            Check (@($report.steps | Where-Object { $_.status -ceq 'PASS' }).Count -eq 0) 'Blocked run contained a PASS step.'
            Check (@(Get-ChildItem -LiteralPath (Join-Path $root 'logs')).Count -eq 0) 'Blocked run launched downstream processes.'
        }
    }
} finally {
    foreach ($child in $script:children) {
        try {
            if (-not $child.Process.HasExited) { $child.Process.Kill(); $child.Process.WaitForExit() }
        } catch { } finally { $child.Process.Dispose() }
    }
}

$failed = @($script:testResults | Where-Object { $_.status -ceq 'FAIL' }).Count
$summary = [ordered]@{
    schema = 'magnolie.windows-package-acceptance-tests.v1'
    scope = 'Product-independent helper regression checks; no native Windows GUI or package acceptance.'
    hostOS = [Environment]::OSVersion.VersionString; powerShell = $PSVersionTable.PSVersion.ToString()
    cases = $script:testResults.Count; assertions = $script:assertions; failed = $failed
    supplementaryFixtureCases = $script:fixtureCases
    nativeWindowsGuiAcceptance = 'not-assessed'; results = @($script:testResults.ToArray())
}
Write-AcceptanceJson (Join-Path $EvidenceDirectory 'test-results.json') $summary
Write-Host ("Cases: {0}; assertions: {1}; failures: {2}" -f $summary.cases, $summary.assertions, $summary.failed)
if ($failed -gt 0) { exit 1 }
exit 0
