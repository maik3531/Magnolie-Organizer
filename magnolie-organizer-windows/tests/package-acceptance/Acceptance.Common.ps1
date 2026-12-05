# Shared, product-independent helpers. Compatible with Windows PowerShell 5.1.
Set-StrictMode -Version Latest

function Assert-Acceptance([bool] $Condition, [string] $Message) {
    if (-not $Condition) { throw [IO.InvalidDataException]::new($Message) }
}

function Get-AcceptanceFingerprint([string] $Path) {
    $item = Get-Item -LiteralPath $Path -ErrorAction Stop
    Assert-Acceptance (-not $item.PSIsContainer) "Keine Datei: $Path"
    Assert-Acceptance (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) "Verknuepfung statt Datei: $Path"
    [pscustomobject]@{
        path = $item.FullName
        bytes = $item.Length
        sha256 = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}

function Assert-AcceptancePackage([string] $Path, $Expected) {
    Assert-Acceptance ($Expected.sha256 -cmatch '^[0-9a-f]{64}$' -and $Expected.bytes -gt 0) 'Ungueltige Paketvorgabe.'
    $actual = Get-AcceptanceFingerprint $Path
    Assert-Acceptance ($actual.bytes -eq $Expected.bytes -and $actual.sha256 -ceq $Expected.sha256) "Paketidentitaet stimmt nicht: $Path"
    return $actual
}

function ConvertTo-AcceptanceArgument([AllowEmptyString()][string] $Value) {
    # Inverse of Windows argv parsing, including empty args and trailing slashes.
    # Never use a shell, Invoke-Expression, or PowerShell source interpolation.
    Assert-Acceptance (-not $Value.Contains([char]0)) 'NUL in Prozessargument.'
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    '"' + [regex]::Replace([regex]::Replace($Value, '(\\*)"', '$1$1\"'), '(\\+)$', '$1$1') + '"'
}

function Write-AcceptanceJson([string] $Path, $Value) {
    $temporary = $Path + '.tmp-' + [Guid]::NewGuid().ToString('N')
    $json = ConvertTo-Json -InputObject $Value -Depth 30
    [IO.File]::WriteAllText($temporary, $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temporary, $Path, [System.Management.Automation.Language.NullString]::Value) }
    else { [IO.File]::Move($temporary, $Path) }
}

function Start-AcceptanceProcess {
    param([string] $FilePath, [string[]] $Arguments, [string] $WorkingDirectory, [string] $LogPrefix)
    foreach ($suffix in @('.stdout.log', '.stderr.log', '.process.json')) {
        Assert-Acceptance (-not (Test-Path -LiteralPath ($LogPrefix + $suffix))) "Vorhandener Prozessbeleg: $LogPrefix$suffix"
    }
    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $FilePath
    $startInfo.WorkingDirectory = $WorkingDirectory
    $startInfo.Arguments = (($Arguments | ForEach-Object { ConvertTo-AcceptanceArgument $_ }) -join ' ')
    $startInfo.UseShellExecute = $false
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    $outStream = $null
    $errStream = $null
    try {
        $outStream = [IO.FileStream]::new($LogPrefix + '.stdout.log', [IO.FileMode]::CreateNew,
            [IO.FileAccess]::Write, [IO.FileShare]::Read, 1, [IO.FileOptions]::Asynchronous)
        $errStream = [IO.FileStream]::new($LogPrefix + '.stderr.log', [IO.FileMode]::CreateNew,
            [IO.FileAccess]::Write, [IO.FileShare]::Read, 1, [IO.FileOptions]::Asynchronous)
        Assert-Acceptance ($process.Start()) 'Prozess konnte nicht gestartet werden.'
    } catch {
        if ($null -ne $outStream) { $outStream.Dispose() }
        if ($null -ne $errStream) { $errStream.Dispose() }
        $process.Dispose()
        throw
    }
    # Drain both pipes concurrently into files without PowerShell event handlers.
    # ReadToEnd/parameterless WaitForExit could hang on an inherited child pipe.
    $outTask = $process.StandardOutput.BaseStream.CopyToAsync($outStream)
    $errTask = $process.StandardError.BaseStream.CopyToAsync($errStream)
    $record = [ordered]@{
        executable = $FilePath; arguments = @($Arguments); pid = $process.Id
        startedAtUtc = [DateTime]::UtcNow.ToString('o'); completedAtUtc = $null
        exitCode = $null; timedOut = $false; outputComplete = $false; terminatedByScript = $false
    }
    Write-AcceptanceJson ($LogPrefix + '.process.json') $record
    [pscustomobject]@{ Process = $process; Record = $record; LogPrefix = $LogPrefix
        OutStream = $outStream; ErrStream = $errStream; OutTask = $outTask; ErrTask = $errTask }
}

function Wait-AcceptanceProcess($Running, [int] $TimeoutSeconds) {
    Assert-Acceptance ($TimeoutSeconds -gt 0 -and $TimeoutSeconds -le 86400) 'Ungueltige Prozessfrist.'
    $timer = [Diagnostics.Stopwatch]::StartNew()
    if (-not $Running.Process.WaitForExit($TimeoutSeconds * 1000)) {
        $Running.Record.timedOut = $true
        Write-AcceptanceJson ($Running.LogPrefix + '.process.json') $Running.Record
        throw [TimeoutException]::new("Zeitlimit; Prozess $($Running.Process.Id) bleibt zur Diagnose erhalten. Kein weiterer Test wird gestartet.")
    }
    $code = $Running.Process.ExitCode
    Assert-Acceptance ($null -ne $code) 'Kein eigener Prozess-Exitcode; LASTEXITCODE ist kein Ersatz.'
    $Running.Record.exitCode = $code
    $remaining = [Math]::Max(0, [int]($TimeoutSeconds * 1000 - $timer.ElapsedMilliseconds))
    if (-not [Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($Running.OutTask, $Running.ErrTask), $remaining)) {
        $Running.Record.timedOut = $true
        Write-AcceptanceJson ($Running.LogPrefix + '.process.json') $Running.Record
        throw [TimeoutException]::new('Prozess beendet, aber Ausgabe noch offen; moeglicher nachlaufender Hilfsprozess. Kein Erfolgsbeleg.')
    }
    $Running.OutStream.Flush($true)
    $Running.ErrStream.Flush($true)
    $Running.OutStream.Dispose()
    $Running.ErrStream.Dispose()
    $Running.Record.outputComplete = $true
    $Running.Record.completedAtUtc = [DateTime]::UtcNow.ToString('o')
    Write-AcceptanceJson ($Running.LogPrefix + '.process.json') $Running.Record
    $Running.Process.Dispose()
    return [int]$code
}

function Get-AcceptancePreflightVerdict {
    param($Report, [int] $ProcessExitCode, [int] $SessionId,
        [bool] $ChildRequested = $false, [int] $ExpectedChildCode = 0)
    Assert-Acceptance ($Report.schema -ceq 'magnolie.windows-gui-preflight.v1') 'Falsches Vorpruefungsschema.'
    Assert-Acceptance ($Report.guiAcceptance -ceq 'not-assessed') 'Vorpruefer behauptet eine GUI-Abnahme.'
    Assert-Acceptance ($null -ne $Report.exitCode -and $Report.exitCode -eq $ProcessExitCode) 'JSON-/Prozess-Exitcode widersprechen sich.'
    Assert-Acceptance ($Report.childRequested -is [bool] -and $Report.childRequested -eq $ChildRequested) 'Kindanforderung stimmt nicht.'
    if ($Report.status -ceq 'ERROR') { throw [IO.InvalidDataException]::new('Vorpruefer meldet ERROR; siehe Originalbericht.') }
    Assert-Acceptance ($Report.snapshot.sessionId -eq $SessionId) 'Vorpruefer hat einen anderen Sitzungskontext.'
    Assert-Acceptance ($null -eq $Report.snapshot.measurementError) 'Unvollstaendige Desktopmessung.'
    Assert-Acceptance ($Report.requiredClient.width -eq 1200 -and $Report.requiredClient.height -eq 700 -and
        $Report.requestedClient.width -eq 1440 -and $Report.requestedClient.height -eq 890) 'Geometrievertrag wurde veraendert.'
    if ($Report.status -ceq 'BLOCKED') {
        Assert-Acceptance ($Report.phase -ceq 'preflight-complete' -and $Report.childStarted -eq $false -and
            $null -eq $Report.childExitCode -and $ProcessExitCode -eq 2 -and @($Report.reasons).Count -gt 0) 'Ungueltiger BLOCKED-Beleg.'
        return 'BLOCKED'
    }
    Assert-Acceptance ($Report.status -ceq 'READY' -and @($Report.reasons).Count -eq 0) 'Keine eindeutige READY-Entscheidung.'
    $window = $Report.snapshot.window
    Assert-Acceptance ($SessionId -gt 0 -and $Report.snapshot.userInteractive -eq $true -and
        $Report.snapshot.winFormsUserInteractive -eq $true) 'READY ohne interaktiven Desktop.'
    Assert-Acceptance ($window.handleCreated -eq $true -and $window.visible -eq $false -and
        $window.highDpiMode -ceq 'PerMonitorV2' -and $window.deviceDpi -gt 0) 'Kein gueltiges natives Messfenster.'
    $client = $window.clientAfterHandle
    $outer = $window.outerAfterHandle
    Assert-Acceptance ($client.width -ge 1200 -and $client.height -ge 700 -and
        $outer.width -ge $client.width -and $outer.height -ge $client.height -and
        $window.workingArea.width -ge (1200 + $outer.width - $client.width) -and
        $window.workingArea.height -ge (700 + $outer.height - $client.height)) 'READY mit zu kleiner Arbeitsflaeche.'
    if ($ChildRequested) {
        Assert-Acceptance ($Report.phase -ceq 'test-completed' -and $Report.childStarted -eq $true -and
            $null -ne $Report.childExitCode -and $Report.childExitCode -eq $ExpectedChildCode -and
            $ProcessExitCode -eq $ExpectedChildCode) 'Kindprozess nicht erfolgreich abgeschlossen (auch Kindcode 2 ist kein Desktop-BLOCKED).'
    } else {
        Assert-Acceptance ($Report.phase -ceq 'preflight-complete' -and $Report.childStarted -eq $false -and
            $null -eq $Report.childExitCode -and $ProcessExitCode -eq 0) 'Ungueltiger eigenstaendiger READY-Beleg.'
    }
    return 'READY'
}

function Expand-AcceptanceZip([string] $Archive, [string] $Destination) {
    Assert-Acceptance (-not (Test-Path -LiteralPath $Destination)) 'Entpackziel muss neu sein.'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
    try {
        $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($entry in $zip.Entries) {
            $name = $entry.FullName.Replace('\', '/')
            $parts = $name.TrimEnd('/').Split('/')
            Assert-Acceptance (-not [string]::IsNullOrWhiteSpace($name) -and -not $name.StartsWith('/') -and
                $name -notmatch '[:\x00-\x1f]' -and $parts -notcontains '..' -and $parts -notcontains '.' -and
                $parts -notcontains '' -and $name -notmatch '[. ](/|$)' -and $names.Add($name.TrimEnd('/'))) "Unsicherer/doppelter ZIP-Pfad: $name"
            Assert-Acceptance ((($entry.ExternalAttributes -shr 16) -band 0xF000) -ne 0xA000) 'ZIP enthaelt symbolische Verknuepfung.'
        }
    } finally { $zip.Dispose() }
    [IO.Compression.ZipFile]::ExtractToDirectory($Archive, $Destination)
}

function Get-AcceptanceInventory([string] $Root) {
    $base = (Get-Item -LiteralPath $Root -ErrorAction Stop).FullName.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $items = @(Get-ChildItem -LiteralPath $Root -Force -Recurse -ErrorAction Stop)
    foreach ($item in $items) {
        Assert-Acceptance (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) "Verknuepfung im Nutzdateibaum: $($item.FullName)"
        if (-not $item.PSIsContainer) {
            $fingerprint = Get-AcceptanceFingerprint $item.FullName
            [pscustomobject]@{ path = $item.FullName.Substring($base.Length).Replace('\', '/'); bytes = $fingerprint.bytes; sha256 = $fingerprint.sha256 }
        }
    }
}

function Assert-AcceptanceInventory($Expected, $Actual, [string[]] $AllowedExtra = @()) {
    $actualByPath = @{}
    foreach ($entry in $Actual) {
        Assert-Acceptance (-not $actualByPath.ContainsKey($entry.path)) "Doppelter Nutzdateipfad: $($entry.path)"
        $actualByPath[$entry.path] = $entry
    }
    foreach ($entry in $Expected) {
        Assert-Acceptance ($actualByPath.ContainsKey($entry.path)) "Nutzdatei fehlt: $($entry.path)"
        $found = $actualByPath[$entry.path]
        Assert-Acceptance ($found.bytes -eq $entry.bytes -and $found.sha256 -ceq $entry.sha256) "Nutzdatei veraendert: $($entry.path)"
        $actualByPath.Remove($entry.path)
    }
    foreach ($path in $actualByPath.Keys) {
        Assert-Acceptance ($AllowedExtra -contains $path) "Unerwartete zusaetzliche Nutzdatei: $path"
    }
    [pscustomobject]@{ matchedFiles = @($Expected).Count; extraFiles = @($actualByPath.Keys | Sort-Object) }
}

function Read-AcceptanceChoice([string] $Prompt) {
    while ($true) {
        $answer = Read-Host ($Prompt + ' [B] bestanden / [F] Fehler / [U] ungeprueft / [A] abbrechen')
        if ($null -eq $answer) { throw [OperationCanceledException]::new('Eingabekanal beendet.') }
        switch ($answer.Trim().ToUpperInvariant()) {
            'B' { return 'PASS' }
            'F' { return 'FAIL' }
            'U' { return 'NOT_TESTED' }
            'A' { throw [OperationCanceledException]::new('Vom Pruefer abgebrochen.') }
            default { Write-Host 'Bitte B, F, U oder A eingeben. Eine leere Antwort bestaetigt nichts.' }
        }
    }
}

function Get-AcceptanceOutcome($Steps) {
    $states = @($Steps | ForEach-Object { $_.status })
    if ($states -contains 'FAIL' -or $states -contains 'ERROR') { return 'FAIL' }
    if ($states.Count -eq 0 -or @($states | Where-Object { $_ -cne 'PASS' }).Count -gt 0) { return 'INCOMPLETE' }
    return 'FUNCTIONAL_PASS'
}

function Assert-AcceptanceFixtureContinuity($Before, $After) {
    foreach ($field in @('contacts', 'birthdays')) {
        $left = ConvertTo-Json -InputObject $Before.$field -Depth 10 -Compress
        $right = ConvertTo-Json -InputObject $After.$field -Depth 10 -Compress
        Assert-Acceptance ($left -ceq $right) "Testdaten oder lokale IDs nach Neustart veraendert: $field"
    }
    # Other book fields (e.g. the update-check time) may legitimately change.
}

function Save-AcceptanceReport([string] $Root, $Report) {
    $Report.updatedAtUtc = [DateTime]::UtcNow.ToString('o')
    Write-AcceptanceJson (Join-Path $Root 'report.json') $Report
    $lines = @('# Windows-Paketabnahme #884', '', ('Status: **' + $Report.status + '**'), '',
        ('Kandidat: ' + $Report.candidate.version + '; Quellpin: `' + $Report.candidate.sourceCommit + '`.'), '',
        '| Pruefschritt | Ergebnis |', '| --- | --- |')
    foreach ($step in $Report.steps) { $lines += '| ' + $step.id + ' | ' + $step.status + ' |' }
    $lines += @('', 'Die Einzelheiten und Zeitstempel stehen in report.json; Prozess- und Vorpruefungsbelege in logs/.', '',
        'Releasefreigabe: **not-assessed**. Vollstaendige Authenticode-Abnahme: **not-assessed**.',
        '#898: kontrollierter Update-Rueckruf waehrend Vorschau/Pflicht-Snapshot: **not-assessed**.',
        'FUNCTIONAL_PASS bezeichnet nur den hier definierten Bedienumfang, keine vollstaendige Paketfreigabe.',
        'Ein Laufabbruch hinterlaesst laufende Anwendungen zur manuellen Diagnose; kein erzwungenes Beenden.',
        'Dieser Bericht kann lokale Pfade enthalten und bleibt beim Pruefer.')
    [IO.File]::WriteAllLines((Join-Path $Root 'bericht.md'), [string[]]$lines, [Text.UTF8Encoding]::new($false))
}
