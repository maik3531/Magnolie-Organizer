#requires -Version 5.1
<#
.SYNOPSIS
Interaktive, paketexterne Windows-Bedienabnahme fuer Issue #884.
.DESCRIPTION
In einer sichtbaren Konsole eines frischen separaten Standard-Testkontos starten.
Kein Produktbau, Download, Kontowechsel, Displayumbau oder automatisches Aufraeumen.
Exit 0: definierter Bedienumfang bestanden; 1: Fehler; 2: blockiert/unvollstaendig;
3: vom Pruefer abgebrochen. Auch Exit 0 erteilt keine Releasefreigabe.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string] $InstallerPath,
    [Parameter(Mandatory = $true)][string] $PortableZipPath,
    [Parameter(Mandatory = $true)][string] $GuiPreflightPath,
    [string] $EvidenceRoot,
    [ValidateRange(180, 3600)][int] $SelfTestTimeoutSeconds = 600,
    [ValidateRange(60, 1800)][int] $CloseTimeoutSeconds = 180
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'Acceptance.Common.ps1')
. (Join-Path $PSScriptRoot 'FixtureAssertions.ps1')

$candidatePath = Join-Path $PSScriptRoot 'candidate-2.0.31.json'
$candidate = Get-Content -LiteralPath $candidatePath -Raw -Encoding UTF8 | ConvertFrom-Json
Assert-Acceptance ($candidate.schema -ceq 'magnolie.windows-acceptance-candidate.v1') 'Falsches Kandidatenschema.'
if ([string]::IsNullOrWhiteSpace($EvidenceRoot)) {
    $EvidenceRoot = Join-Path ([Environment]::GetFolderPath('Desktop')) ('Magnolie-Abnahme-884-' + [DateTime]::Now.ToString('yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
}
$EvidenceRoot = [IO.Path]::GetFullPath($EvidenceRoot)
Assert-Acceptance (-not (Test-Path -LiteralPath $EvidenceRoot)) 'Belegordner existiert bereits. Fuer jeden Lauf einen neuen Ordner verwenden.'
$null = New-Item -ItemType Directory -Path $EvidenceRoot
$logs = Join-Path $EvidenceRoot 'logs'
$null = New-Item -ItemType Directory -Path $logs
$stepIds = @('environment', 'package-identity', 'desktop', 'ready-exit17', 'portable-payload',
    'portable-packaging', 'portable-self-test', 'portable-ui-self-test', 'installation',
    'installed-payload', 'installed-packaging', 'installed-self-test', 'installed-ui-self-test',
    'manual-start', 'manual-views', 'manual-handbook', 'file-import-cancel', 'file-import-vcf',
    'file-import-ldif', 'regular-close', 'saved-fixtures', 'reopen', 'reopened-fixtures', 'final-integrity')
$script:report = [ordered]@{
    schema = 'magnolie.windows-package-acceptance.v1'
    startedAtUtc = [DateTime]::UtcNow.ToString('o'); updatedAtUtc = $null; completedAtUtc = $null
    status = 'INCOMPLETE'; functionalAcceptance = 'not-assessed'; releaseApproval = 'not-assessed'
    issue898ControlledRace = 'not-assessed'; authenticodeAcceptance = 'not-assessed'
    candidate = $candidate; candidateManifest = Get-AcceptanceFingerprint $candidatePath
    scriptFiles = @(); environment = $null; packages = $null; authenticodeObservations = @()
    activeStep = $null; error = $null
    steps = @($stepIds | ForEach-Object { [pscustomobject]@{ id = $_; status = 'NOT_RUN'; atUtc = $null; details = $null } })
}
$exitCode = 1
$script:sequence = 0

function Set-Step([string] $Id, [string] $Status, $Details = $null) {
    $step = @($script:report.steps | Where-Object { $_.id -ceq $Id })
    Assert-Acceptance ($step.Count -eq 1) "Unbekannter Pruefschritt: $Id"
    $step[0].status = $Status
    $step[0].atUtc = [DateTime]::UtcNow.ToString('o')
    $step[0].details = $Details
    $script:report.activeStep = if ($Status -ceq 'RUNNING') { $Id } else { $null }
    Save-AcceptanceReport $EvidenceRoot $script:report
}

function Stop-Blocked([string] $Id, [string] $Reason) {
    Set-Step $Id 'BLOCKED' $Reason
    throw [InvalidOperationException]::new('BLOCKED: ' + $Reason)
}

function New-LogPrefix([string] $Name) {
    $script:sequence++
    Join-Path $logs ('{0:d2}-{1}' -f $script:sequence, $Name)
}

function Start-PreflightChild([string] $Name, [string] $Executable, [string[]] $ChildArguments) {
    $prefix = New-LogPrefix $Name
    $arguments = @('--report', ($prefix + '.preflight.json'))
    if ($Executable) { $arguments += @('--run', $Executable) + $ChildArguments }
    $working = if ($Executable) { Split-Path -Parent $Executable } else { Split-Path -Parent $probe }
    $running = Start-AcceptanceProcess -FilePath $probe -Arguments $arguments -WorkingDirectory $working -LogPrefix $prefix
    [pscustomobject]@{ Running = $running; Path = $prefix + '.preflight.json'; ChildRequested = [bool]$Executable }
}

function Complete-PreflightChild($Invocation, [int] $TimeoutSeconds, [int] $ExpectedChildCode = 0) {
    $code = Wait-AcceptanceProcess $Invocation.Running $TimeoutSeconds
    $native = Get-Content -LiteralPath $Invocation.Path -Raw -Encoding UTF8 | ConvertFrom-Json
    $verdict = Get-AcceptancePreflightVerdict -Report $native -ProcessExitCode $code -SessionId $sessionId `
        -ChildRequested $Invocation.ChildRequested -ExpectedChildCode $ExpectedChildCode
    if ($verdict -ceq 'BLOCKED') { Stop-Blocked $script:report.activeStep ('Desktop ungeeignet; siehe ' + $Invocation.Path) }
    [pscustomobject]@{ preflight = $Invocation.Path; process = $Invocation.Running.LogPrefix + '.process.json'; exitCode = $code }
}

function Invoke-DesktopCheck([string] $Name) {
    $invocation = Start-PreflightChild $Name '' @()
    Complete-PreflightChild $invocation 60
}

function Wait-ManualChildStart($Invocation) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt 60) {
        if ($Invocation.Running.Process.HasExited) {
            $null = Complete-PreflightChild $Invocation 5
            throw [IO.InvalidDataException]::new('GUI-Prozess wurde vor der Bedienpruefung beendet; kein erfolgreicher Normalstart.')
        }
        if (Test-Path -LiteralPath $Invocation.Path -PathType Leaf) {
            # The native writer updates this file in place. Retry a partial JSON
            # snapshot; final report validation is still mandatory after exit.
            $snapshot = $null
            try { $snapshot = Get-Content -LiteralPath $Invocation.Path -Raw -Encoding UTF8 | ConvertFrom-Json }
            catch { $snapshot = $null }
            if ($null -ne $snapshot) {
                if ($snapshot.status -cin @('BLOCKED', 'ERROR')) {
                    $null = Complete-PreflightChild $Invocation 5
                }
                if ($snapshot.status -ceq 'READY' -and $snapshot.phase -ceq 'test-running' -and
                    $snapshot.childStarted -eq $true -and $snapshot.snapshot.sessionId -eq $sessionId) { return }
            }
        }
        Start-Sleep -Milliseconds 100
    }
    throw [TimeoutException]::new('Kein bestaetigter GUI-Kindstart innerhalb von 60 Sekunden; siehe Prozessbelege.')
}

function Invoke-ProductSelfTest([string] $Id, [string] $Executable, [string] $Argument, [string[]] $Markers) {
    Set-Step $Id 'RUNNING'
    $invocation = Start-PreflightChild $Id $Executable @($Argument)
    $proof = Complete-PreflightChild $invocation $SelfTestTimeoutSeconds
    $stdout = Get-Content -LiteralPath ($invocation.Running.LogPrefix + '.stdout.log') -Raw -Encoding UTF8
    foreach ($marker in $Markers) {
        Assert-Acceptance ($stdout -cmatch ('(?m)^' + [regex]::Escape($marker) + '\r?$')) "Erfolgsmarker fehlt: $marker"
    }
    Set-Step $Id 'PASS' $proof
}

function Record-Manual([string] $Id, [string] $Instructions) {
    Set-Step $Id 'RUNNING'
    Write-Host "`n$Instructions" -ForegroundColor Cyan
    $answer = Read-AcceptanceChoice 'Ergebnis dieses Schritts?'
    $note = Read-Host 'Kurzer Befund (bei Fehler/ungeprueft bitte Grund; sonst optional)'
    Set-Step $Id $answer ([ordered]@{ evidenceKind = 'operator-observation'; note = $note })
}

function Assert-NoProductProcess {
    $processes = @(Get-Process -Name 'Magnolie Organizer' -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -eq $sessionId })
    Assert-Acceptance ($processes.Count -eq 0) 'Magnolie laeuft bereits in dieser Sitzung; keine zweite Instanz als Neustart werten.'
}

try {
    Save-AcceptanceReport $EvidenceRoot $script:report
    $script:report.scriptFiles = @(Get-ChildItem -LiteralPath $PSScriptRoot -File -Recurse | ForEach-Object { Get-AcceptanceFingerprint $_.FullName })
    Set-Step 'environment' 'RUNNING'
    if ($env:OS -cne 'Windows_NT') { Stop-Blocked 'environment' 'Native Windows-Konsole erforderlich.' }
    $sessionId = [Diagnostics.Process]::GetCurrentProcess().SessionId
    if ($sessionId -le 0 -or -not [Environment]::UserInteractive -or [Console]::IsInputRedirected) {
        Stop-Blocked 'environment' 'Sichtbare interaktive Konsole in Session > 0 erforderlich; keine SSH-/Batch-/Pipe-Eingabe.'
    }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Stop-Blocked 'environment' 'Standard-Testkonto verwenden; Konsole nicht als Administrator starten.'
    }
    $localData = [Environment]::GetFolderPath('LocalApplicationData')
    $profileRoot = Join-Path $localData 'Magnolie Organizer'
    $installRoot = Join-Path $localData 'Programs\Magnolie Organizer'
    $dataPath = Join-Path $profileRoot 'daten.json'
    foreach ($existing in @($profileRoot, $installRoot, (Join-Path $localData 'mo-snapshots'),
        (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Magnolie Organizer'))) {
        if (Test-Path -LiteralPath $existing) { Stop-Blocked 'environment' "Vorhandene Magnolie-Daten/Installation: $existing. Frisches separates Testkonto verwenden." }
    }
    foreach ($key in @('HKCU:\Software\Magnolie Organizer', 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Magnolie Organizer')) {
        if (Test-Path -LiteralPath $key) { Stop-Blocked 'environment' 'Vorhandene Installationsregistrierung; frisches Testkonto erforderlich.' }
    }
    Assert-NoProductProcess
    $script:report.environment = [ordered]@{
        os = [Environment]::OSVersion.VersionString; is64BitOS = [Environment]::Is64BitOperatingSystem
        is64BitProcess = [Environment]::Is64BitProcess; powershell = $PSVersionTable.PSVersion.ToString()
        sessionId = $sessionId; userSid = $identity.User.Value; userInteractive = [Environment]::UserInteractive
        profileRoot = $profileRoot; installRoot = $installRoot
    }
    if (-not [Environment]::Is64BitProcess) { Stop-Blocked 'environment' '64-Bit-PowerShell erforderlich.' }
    Write-Host "`nWindows-Abnahme #884 / 2.0.31`nBelege: $EvidenceRoot`nProfil: $profileRoot`nInstallation: $installRoot" -ForegroundColor Cyan
    Write-Host 'Der Lauf installiert das vorgegebene Setup in diesem Testkonto und erzeugt ausschliesslich synthetische Testkontakte.'
    Write-Host 'Er setzt ein bereits eingerichtetes, frisches separates Standard-Testkonto oder eine entsprechend isolierte Test-VM voraus.'
    Write-Host 'Keine echten Kontakte importieren, keine Cloud-/Telefonkopplung oder Systemkomponenten einrichten. Testbuch unverschluesselt lassen.'
    if ((Read-Host 'Diesen Testkontext bestaetigen: TESTKONTO (sonst Abbruch)') -cne 'TESTKONTO') {
        throw [OperationCanceledException]::new('Testkontext nicht bestaetigt.')
    }
    Set-Step 'environment' 'PASS' 'Frischer Kontext geprueft und vom Pruefer bestaetigt.'

    Set-Step 'package-identity' 'RUNNING'
    $setup = Assert-AcceptancePackage $InstallerPath $candidate.installer
    $portable = Assert-AcceptancePackage $PortableZipPath $candidate.portable
    $probeFingerprint = Get-AcceptanceFingerprint $GuiPreflightPath
    $probe = $probeFingerprint.path
    Assert-Acceptance ([IO.Path]::GetExtension($probe) -ieq '.exe') 'Gebauten nativen GuiPreflight.exe angeben.'
    $script:report.packages = [ordered]@{ installer = $setup; portable = $portable; preflight = $probeFingerprint }
    Write-AcceptanceJson (Join-Path $EvidenceRoot 'preflight-tool-inventory.json') @(Get-AcceptanceInventory (Split-Path -Parent $probe))
    Set-Step 'package-identity' 'PASS' $script:report.packages

    Set-Step 'desktop' 'RUNNING'
    Set-Step 'desktop' 'PASS' (Invoke-DesktopCheck 'desktop')
    Set-Step 'ready-exit17' 'RUNNING'
    $cmd = Join-Path ([Environment]::SystemDirectory) 'cmd.exe'
    $sentinel = Start-PreflightChild 'ready-exit17' $cmd @('/d', '/c', 'exit 17')
    Set-Step 'ready-exit17' 'PASS' (Complete-PreflightChild $sentinel 60 17)

    Set-Step 'portable-payload' 'RUNNING'
    $portableRoot = Join-Path $EvidenceRoot 'portable'
    Expand-AcceptanceZip $portable.path $portableRoot
    $inventory = @(Get-AcceptanceInventory $portableRoot)
    Assert-Acceptance ($inventory.Count -eq $candidate.portable.fileCount) 'Unerwartete Anzahl portabler Nutzdateien.'
    foreach ($required in @('Magnolie Organizer.exe', 'Magnolie Organizer.dll', 'build-config.json', 'web/anwendung.js', 'handbuch/index.html')) {
        Assert-Acceptance (@($inventory | Where-Object { $_.path -ceq $required }).Count -eq 1) "Pflichtdatei fehlt: $required"
    }
    Write-AcceptanceJson (Join-Path $EvidenceRoot 'portable-inventory.json') $inventory
    $portableExe = Join-Path $portableRoot 'Magnolie Organizer.exe'
    Set-Step 'portable-payload' 'PASS' @{ files = $inventory.Count }
    $uiMarkers = @('WINDOWS-ORGANIZER-SETTINGS-ABOUT-QR-OK', 'WINDOWS-HANDBOOK-QR-OK',
        'WINDOWS-HANDBOOK-PORTRAIT-OK', 'WINDOWS-BUNDLED-FONT-OK', 'WINDOWS-HEALTH-LAYOUT-OK', 'WINDOWS-REMINDER-LIFETIME-OK')
    Invoke-ProductSelfTest 'portable-packaging' $portableExe '--packaging-self-test' @('PACKAGING-CONTRIBUTOR-HASH-OK')
    Invoke-ProductSelfTest 'portable-self-test' $portableExe '--self-test' @()
    Invoke-ProductSelfTest 'portable-ui-self-test' $portableExe '--ui-self-test' $uiMarkers

    Set-Step 'installation' 'RUNNING'
    $null = Invoke-DesktopCheck 'before-installation'
    Assert-NoProductProcess
    $null = Assert-AcceptancePackage $setup.path $candidate.installer
    Write-Host "`nSetup wird sichtbar gestartet. Folgende Auswahl verwenden:" -ForegroundColor Cyan
    Write-Host "  Ziel unveraendert: $installRoot"
    Write-Host '  Benutzerhandbuch: ausgewaehlt lassen.'
    Write-Host '  Telefon-Dateisystem ueber WLAN: ABWAEHLEN (sonst kann eine erhoehte Systemeinrichtung starten).'
    Write-Host '  Magnolie Organizer jetzt starten: auf der Fertigseite ABWAEHLEN.'
    Write-Host '  Bei einer unerwarteten Administrator-/Systemkomponentenabfrage abbrechen und als Fehler protokollieren.'
    if ((Read-Host 'Zum sichtbaren Setupstart INSTALLIEREN eingeben (sonst Abbruch)') -cne 'INSTALLIEREN') {
        throw [OperationCanceledException]::new('Setupstart abgebrochen.')
    }
    $installerRun = Start-AcceptanceProcess -FilePath $setup.path -Arguments @() -WorkingDirectory (Split-Path -Parent $setup.path) -LogPrefix (New-LogPrefix 'installer')
    $installerCode = Wait-AcceptanceProcess $installerRun 1800
    Assert-Acceptance ($installerCode -eq 0) "Setup meldet Exitcode $installerCode."
    Record-Manual 'installation' 'Ist das Setup mit obiger Auswahl erfolgreich beendet, ohne Telefon-/Systemkomponenten einzurichten?'
    Assert-Acceptance ((@($script:report.steps | Where-Object { $_.id -ceq 'installation' }))[0].status -ceq 'PASS') 'Installation nicht bestaetigt; kein Folgeprozess.'
    Assert-NoProductProcess
    $registeredRoot = (Get-ItemProperty -LiteralPath 'HKCU:\Software\Magnolie Organizer' -Name InstallLocation).InstallLocation
    Assert-Acceptance ([IO.Path]::GetFullPath($registeredRoot).TrimEnd('\') -ieq $installRoot.TrimEnd('\')) 'Installer verwendete unerwartetes Ziel.'

    Set-Step 'installed-payload' 'RUNNING'
    $installedInventory = @(Get-AcceptanceInventory $installRoot)
    $installerExtras = @('.magnolie-core.manifest', '.magnolie-handbook.manifest', '.magnolie-installer', 'Magnolie Organizer deinstallieren.exe')
    foreach ($required in $installerExtras) {
        Assert-Acceptance (@($installedInventory | Where-Object { $_.path -ceq $required -and $_.bytes -gt 0 }).Count -eq 1) "Installereigene Pflichtdatei fehlt: $required"
    }
    Assert-Acceptance ((Get-Content -LiteralPath (Join-Path $installRoot '.magnolie-installer') -Raw) -ceq 'MagnolieOrganizer.Windows.v1') 'Falsche Installerbesitzmarkierung.'
    $comparison = Assert-AcceptanceInventory $inventory $installedInventory $installerExtras
    Write-AcceptanceJson (Join-Path $EvidenceRoot 'installed-inventory.json') $installedInventory
    $installedExe = Join-Path $installRoot 'Magnolie Organizer.exe'
    Set-Step 'installed-payload' 'PASS' $comparison
    foreach ($path in @($setup.path, $portableExe, (Join-Path $portableRoot 'Magnolie Organizer.dll'), $installedExe, (Join-Path $installRoot 'Magnolie Organizer.dll'))) {
        $signature = Get-AuthenticodeSignature -LiteralPath $path
        $script:report.authenticodeObservations += [pscustomobject]@{ path = $path; status = [string]$signature.Status; scope = 'setup-and-entrypoints-only' }
    }
    Save-AcceptanceReport $EvidenceRoot $script:report
    Invoke-ProductSelfTest 'installed-packaging' $installedExe '--packaging-self-test' @('PACKAGING-CONTRIBUTOR-HASH-OK')
    Invoke-ProductSelfTest 'installed-self-test' $installedExe '--self-test' @()
    Invoke-ProductSelfTest 'installed-ui-self-test' $installedExe '--ui-self-test' $uiMarkers

    $fixtureRoot = Join-Path $EvidenceRoot 'fixtures'
    $null = New-Item -ItemType Directory -Path $fixtureRoot
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'fixtures\acceptance-884.vcf'), (Join-Path $PSScriptRoot 'fixtures\acceptance-884.ldif') -Destination $fixtureRoot
    Set-Step 'manual-start' 'RUNNING'
    Assert-NoProductProcess
    $null = Invoke-DesktopCheck 'before-manual-start'
    $manual = Start-PreflightChild 'manual-session' $installedExe @()
    Wait-ManualChildStart $manual
    Record-Manual 'manual-start' 'Ersteinrichtung: neues leeres Testbuch, keine Uebernahme/Kopplung, keine Verschluesselung. Ist die normale Organizer-Oberflaeche ohne Fehler sichtbar?'
    Record-Manual 'manual-views' 'Kalender, Aufgaben, Kontakte, Notizen und Vitalwerte oeffnen; Einstellungen/Schriftgroesse bedienen, Fenster verkleinern und wiederherstellen. Alles lesbar, erreichbar und ohne langen Haenger?'
    Record-Manual 'manual-handbook' 'Handbuch aus dem Organizer oeffnen: Text, Bilder, QR-Grafik und Navigation pruefen. Schliessen und erneut oeffnen: genau ein Handbuchfenster, Organizer bleibt bedienbar?'
    $vcfName = 'J' + [char]0x00f6 + 'rg Pr' + [char]0x00fc + 'fkontakt-884'
    $ldifName = [string][char]0x00c4 + 'nne Pr' + [char]0x00fc + 'f,fall-884'
    Record-Manual 'file-import-cancel' ("Einstellungen > Import: $fixtureRoot\acceptance-884.vcf im sichtbaren Dateidialog waehlen, Vorschau abbrechen. Bleiben Kontakte und Geburtstage leer?")
    Record-Manual 'file-import-vcf' ("Dieselbe VCF erneut waehlen und uebernehmen. Genau einmal $vcfName, vcf-884@example.test; Geburtstag 29. Februar OHNE Jahr? Keine Umdeutung zum Ganztagstermin.")
    Record-Manual 'file-import-ldif' ("$fixtureRoot\acceptance-884.ldif waehlen, Vorschau zunaechst abbrechen: weiterhin nur der VCF-Kontakt samt Geburtstag? Danach erneut oeffnen und uebernehmen: genau einmal $ldifName, ldif-884@example.test; Geburtstag 3. April 1984? Umlaut und Komma bleiben erhalten.")
    Set-Step 'regular-close' 'RUNNING'
    Write-Host "`nHandbuch schliessen und Organizer ueber Beenden (ggf. Traymenue) regulaer beenden. Nur das Fenster auszublenden genuegt nicht." -ForegroundColor Cyan
    $null = Read-Host 'Nach dem regulaeren Beenden Enter druecken; der Prozessnachweis wird automatisch geprueft'
    $closeProof = Complete-PreflightChild $manual $CloseTimeoutSeconds
    Assert-NoProductProcess
    Set-Step 'regular-close' 'PASS' $closeProof
    Set-Step 'saved-fixtures' 'RUNNING'
    $savedFixtures = Assert-AcceptanceFixtureData $dataPath
    Set-Step 'saved-fixtures' 'PASS' $savedFixtures

    Set-Step 'reopen' 'RUNNING'
    $null = Invoke-DesktopCheck 'before-reopen'
    Assert-NoProductProcess
    $reopened = Start-PreflightChild 'reopened-session' $installedExe @()
    Wait-ManualChildStart $reopened
    Record-Manual 'reopen' 'Nach erneutem normalen Start: beide Testkontakte genau einmal, Umlaute/Komma, beide Geburtstage mit korrekter Jahressemantik sichtbar? Danach Handbuch und Organizer erneut regulaer beenden.'
    # Keep a process failure attached to this step even after operator PASS.
    $reopenObservation = (@($script:report.steps | Where-Object { $_.id -ceq 'reopen' }))[0].details
    $reopenStatus = (@($script:report.steps | Where-Object { $_.id -ceq 'reopen' }))[0].status
    Set-Step 'reopen' 'RUNNING'
    $reopenProof = Complete-PreflightChild $reopened $CloseTimeoutSeconds
    Assert-NoProductProcess
    Set-Step 'reopen' $reopenStatus @{ observation = $reopenObservation; process = $reopenProof }
    Set-Step 'reopened-fixtures' 'RUNNING'
    $reopenedFixtures = Assert-AcceptanceFixtureData $dataPath
    Assert-AcceptanceFixtureContinuity $savedFixtures $reopenedFixtures
    Set-Step 'reopened-fixtures' 'PASS' $reopenedFixtures

    Set-Step 'final-integrity' 'RUNNING'
    $null = Assert-AcceptancePackage $setup.path $candidate.installer
    $null = Assert-AcceptancePackage $portable.path $candidate.portable
    $null = Assert-AcceptanceInventory $inventory @(Get-AcceptanceInventory $portableRoot)
    $null = Assert-AcceptanceInventory $installedInventory @(Get-AcceptanceInventory $installRoot)
    Set-Step 'final-integrity' 'PASS' 'Paketbytes und beide Nutzdateibaeume nach Abnahme unveraendert.'
    $script:report.status = Get-AcceptanceOutcome $script:report.steps
    $script:report.functionalAcceptance = if ($script:report.status -ceq 'FUNCTIONAL_PASS') { 'passed' } else { 'not-passed' }
    $exitCode = if ($script:report.status -ceq 'FUNCTIONAL_PASS') { 0 } elseif ($script:report.status -ceq 'FAIL') { 1 } else { 2 }
} catch [OperationCanceledException] {
    $script:report.status = 'ABORTED'
    $script:report.error = $_.Exception.Message
    if ($script:report.activeStep) { Set-Step $script:report.activeStep 'ABORTED' $_.Exception.Message }
    $exitCode = 3
} catch {
    $script:report.error = $_.Exception.Message
    if ($script:report.activeStep) { Set-Step $script:report.activeStep 'ERROR' $_.Exception.Message }
    if (@($script:report.steps | Where-Object { $_.status -ceq 'BLOCKED' }).Count -gt 0) {
        $script:report.status = 'BLOCKED'; $exitCode = 2
    } else { $script:report.status = 'FAIL'; $exitCode = 1 }
} finally {
    $script:report.completedAtUtc = [DateTime]::UtcNow.ToString('o')
    Save-AcceptanceReport $EvidenceRoot $script:report
}

Write-Host "`nAbnahme: $($script:report.status) | Belege: $EvidenceRoot" -ForegroundColor Cyan
if ($script:report.error) { Write-Host $script:report.error -ForegroundColor Yellow }
Write-Host 'Releasefreigabe, vollstaendige Authenticode-Abnahme und kontrollierter #898-Zeitkonflikt bleiben separat ungeprueft.'
Write-Host 'Testinstallation und Testdaten bleiben erhalten. Laufende Fenster ggf. regulaer beenden; keine automatische Deinstallation/Profilentfernung.'
exit $exitCode
