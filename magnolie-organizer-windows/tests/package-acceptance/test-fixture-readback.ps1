#requires -Version 5.1
# Synthetic, read-only book evidence checks; no native import or GUI claim.
param([string] $EvidenceDirectory)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'FixtureAssertions.ps1')
if ([string]::IsNullOrWhiteSpace($EvidenceDirectory)) {
    $EvidenceDirectory = Join-Path ([IO.Path]::GetTempPath()) ('fixture-readback-' + [guid]::NewGuid().ToString('N'))
}
if (Test-Path -LiteralPath $EvidenceDirectory) { throw 'Use a new fixture-evidence directory.' }
$testRoot = [IO.Path]::GetFullPath($EvidenceDirectory)
[void] [IO.Directory]::CreateDirectory($testRoot)
$dataPath = Join-Path $testRoot 'daten.json'
$utf8 = New-Object Text.UTF8Encoding($false, $true)
function New-TestBook {
    return [pscustomobject]@{
        version = 6
        kontakte = @(
            [pscustomobject]@{ id = 'synthetic-vcf'; vorname = ('J' + [char]0x00f6 + 'rg');
                nachname = ('Pr' + [char]0x00fc + 'fkontakt-884');
                email = 'vcf-884@example.test'; emails = @('vcf-884@example.test')
                emailEintraege = @([pscustomobject]@{ wert = 'vcf-884@example.test' })
                geburtstag = '--02-29'; geburtstagJahrUnbekannt = $true
                notiz = 'SYNTHETIC-CONTENT-MUST-NOT-BE-LOGGED' },
            [pscustomobject]@{ id = 'synthetic-ldif'; vorname = ([string][char]0x00c4 + 'nne');
                nachname = ('Pr' + [char]0x00fc + 'f,fall-884');
                email = 'ldif-884@example.test'; emails = @('ldif-884@example.test')
                emailEintraege = @([pscustomobject]@{ wert = 'ldif-884@example.test' })
                geburtstag = '1984-04-03'; geburtstagJahrUnbekannt = $false }
        )
        jahrestage = @(
            [pscustomobject]@{ id = 'birthday-vcf'; kontaktId = 'synthetic-vcf'; typ = 'birthday'; datum = '--02-29'; jahrUnbekannt = $true },
            [pscustomobject]@{ id = 'birthday-ldif'; kontaktId = 'synthetic-ldif'; typ = 'birthday'; datum = '1984-04-03'; jahrUnbekannt = $false }
        )
        termine = @()
    }
}
function Write-TestBook($Book) {
    [IO.File]::WriteAllText($dataPath, ($Book | ConvertTo-Json -Depth 15), $utf8)
}
$cases = 0
try {
    Write-TestBook (New-TestBook)
    $before = [IO.File]::ReadAllBytes($dataPath)
    $report = Assert-AcceptanceFixtureData $dataPath
    $reportJson = $report | ConvertTo-Json -Depth 10
    if ($report.status -cne 'passed' -or $report.contacts.Count -ne 2 -or
        $report.saveAckCorrelation -cne 'not-assessed' -or $reportJson.Contains('MUST-NOT-BE-LOGGED')) {
        throw 'Valid result or minimal-evidence assertion failed.'
    }
    if ([Convert]::ToBase64String($before) -cne [Convert]::ToBase64String([IO.File]::ReadAllBytes($dataPath))) {
        throw 'Read-only data check changed the file.'
    }
    $cases++
    $changes = [ordered]@{
        missingContact = { param($b) $b.kontakte = @($b.kontakte[0]) }
        duplicateContact = { param($b) $b.kontakte[1] = $b.kontakte[0] }
        wrongEmail = { param($b) $b.kontakte[0].email = 'wrong@example.test' }
        wrongUmlaut = { param($b) $b.kontakte[0].vorname = 'Jorg' }
        wrongSurname = { param($b) $b.kontakte[1].nachname = 'Pruf,fall-884' }
        wrongBirthday = { param($b) $b.kontakte[0].geburtstag = '2000-02-29' }
        lostYearlessFlag = { param($b) $b.kontakte[0].geburtstagJahrUnbekannt = $false }
        stringBoolean = { param($b) $b.kontakte[0].geburtstagJahrUnbekannt = 'true' }
        lostKnownYear = { param($b) $b.kontakte[1].geburtstag = '--04-03' }
        missingBirthdays = { param($b) $b.jahrestage = @() }
        duplicateBirthdayLink = { param($b) $b.jahrestage[1].kontaktId = 'synthetic-vcf' }
        wrongBirthdayType = { param($b) $b.jahrestage[0].typ = 'appointment' }
        wrongBirthdayYearFlag = { param($b) $b.jahrestage[0].jahrUnbekannt = $false }
        duplicateLocalId = { param($b) $b.kontakte[1].id = $b.kontakte[0].id }
        duplicateBirthdayId = { param($b) $b.jahrestage[1].id = $b.jahrestage[0].id }
        appointmentInstead = { param($b) $b.termine = @([pscustomobject]@{title='birthday'}) }
        lostNormalizedEmail = { param($b) $b.kontakte[0].emails = @() }
        encryptedEnvelope = { param($b) $b | Add-Member -NotePropertyName magnolie -NotePropertyValue 'magnolie-verschluesselt' }
        nullContacts = { param($b) $b.kontakte = $null }
        missingField = { param($b) $b.kontakte[0].PSObject.Properties.Remove('geburtstag') }
    }
    foreach ($case in $changes.GetEnumerator()) {
        $book = New-TestBook
        & $case.Value $book
        Write-TestBook $book
        $rejected = $false
        try { $null = Assert-AcceptanceFixtureData $dataPath } catch { $rejected = $true }
        if (-not $rejected) { throw "Invalid case was accepted: $($case.Key)" }
        $cases++
    }
    [IO.File]::WriteAllBytes($dataPath, [byte[]]@(0xc3, 0x28))
    $rejected = $false
    try { $null = Assert-AcceptanceFixtureData $dataPath } catch { $rejected = $true }
    if (-not $rejected) { throw 'Malformed UTF-8 was accepted.' }; $cases++
    [IO.File]::WriteAllText($dataPath, '[]', $utf8)
    $rejected = $false
    try { $null = Assert-AcceptanceFixtureData $dataPath } catch { $rejected = $true }
    if (-not $rejected) { throw 'Root array was accepted.' }; $cases++
    Write-TestBook (New-TestBook)
    $link = Join-Path $testRoot 'linked.json'
    $symlinkCreated = $false
    try { [void] (New-Item -ItemType SymbolicLink -Path $link -Target $dataPath); $symlinkCreated = $true }
    catch {
        if ($env:OS -cne 'Windows_NT') { throw }
        Write-Host 'Symlink case NOT_TESTED: this Windows account cannot create a test symlink.'
    }
    if ($symlinkCreated) {
    $rejected = $false
    try { $null = Assert-AcceptanceFixtureData $link } catch { $rejected = $true }
    if (-not $rejected) { throw 'Linked data file was accepted.' }; $cases++
    }
    "Fixture readback: $cases synthetic cases passed; read-only and minimal-output properties checked."
} finally {
    $result = [ordered]@{ syntheticCasesPassed = $cases; nativeGuiAcceptance = 'not-assessed';
        note = 'A thrown error still fails the process; this count is not an aggregate acceptance verdict.' }
    [IO.File]::WriteAllText((Join-Path $testRoot 'fixture-test-results.json'), ($result | ConvertTo-Json), $utf8)
}
