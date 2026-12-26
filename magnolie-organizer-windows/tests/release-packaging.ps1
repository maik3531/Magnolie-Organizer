param([string] $Common = (Join-Path $PSScriptRoot '../build/Release.Common.ps1'))
$ErrorActionPreference = 'Stop'
. $Common
$oldHandbookOverride = [Environment]::GetEnvironmentVariable('MAGNOLIE_HANDBOOK_WEB')
[Environment]::SetEnvironmentVariable('MAGNOLIE_HANDBOOK_WEB', $null)
$temp = Join-Path ([IO.Path]::GetTempPath()) ('magnolie-packaging-fixtures-' + [Guid]::NewGuid().ToString('N'))
$root = Join-Path $temp 'standalone'
$output = Join-Path $temp 'artifacts'
$version = '9.8.7'
$top = "Magnolie-Organizer-Windows-$version"
$prefix = "$top-"
function Write-Fixture([string] $Path, [string] $Text = 'SYNTHETIC TEST DATA, NOT A PRODUCT OR CREDENTIAL') {
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Path))
    [IO.File]::WriteAllText($Path, $Text, [Text.UTF8Encoding]::new($false))
}
function Assert-Rejected([scriptblock] $Action) {
    $rejected = $false
    try { & $Action } catch { $rejected = $true }
    if (-not $rejected) { throw 'Unsafe synthetic fixture was accepted.' }
}
try {
    foreach ($relative in @(
        'LICENSE', 'app/magnolie-organizer.ico', 'app/web/kaffee-qr.mga',
        'app/symbole/48x48/magnolie-organizer.png', 'app/symbole/64x64/magnolie-organizer.png',
        'app/symbole/128x128/magnolie-organizer.png', 'app/symbole/256x256/magnolie-organizer.png',
        'tests/resources/personal-sync-contract.json', 'tests/resources/telefon-control-contract.json',
        'tests/resources/linux-parity-contract.json', 'tests/linux-parity-fixture.js',
        'tests/generate-linux-parity-fixture.js', 'tests/fixtures/new-schema.sql',
        'tests/mcp-notes-historical-source-fixture.js',
        'shared/magnolie-organizer/web/index.html', 'shared/magnolie-organizer/web/anwendung.js',
        'shared/magnolie-organizer/web/zeichenblatt.js', 'shared/magnolie-organizer/web/i18n.js',
        'shared/magnolie-organizer/web/country-flags.png', 'shared/magnolie-organizer/web/country-flags-LICENSE.txt',
        'shared/magnolie-handbuch/web/inhalt.js', 'shared/magnolie-handbuch/web/kaffee-qr.mga',
        'shared/magnolie-handbuch/web/maik-walter.mga')) {
        Write-Fixture (Join-Path $root $relative)
    }
    $manual = Join-Path $root 'shared/magnolie-handbuch/web'
    $catalogLanguages = 'en', 'ar', 'be', 'cs', 'da', 'de', 'es', 'fr', 'hi', 'hsb', 'it', 'ja',
        'nb', 'nl', 'pl', 'pt', 'ru', 'tr', 'uk', 'zh_CN'
    $catalogTemplate = 'window.MagnolieI18n.registerCatalog("{0}", {{"messages":{{"fixture":"Synthetic handbook text"}}}});'
    foreach ($language in $catalogLanguages) {
        Write-Fixture (Join-Path $manual "i18n/$language.js") ($catalogTemplate -f $language)
    }
    $catalogScripts = ($catalogLanguages | ForEach-Object { '<script src="i18n/{0}.js"></script>' -f $_ }) -join "`n"
    $manualIndex = Join-Path $manual 'index.html'
    Write-Fixture $manualIndex $catalogScripts
    Write-Fixture (Join-Path $root 'Directory.Build.props') "<Project><PropertyGroup><Version>$version</Version></PropertyGroup></Project>"
    Write-Fixture (Join-Path $root 'shared/magnolie-organizer/po/LINGUAS') "de`ntr`n"
    foreach ($language in 'de', 'tr') { Write-Fixture (Join-Path $root "shared/magnolie-organizer/po/$language.po") }
    Write-Fixture (Join-Path $root 'shared/magnolie-organizer/werkzeuge/po_zu_js.py') '# Synthetic recipe input; not executed by source-inventory tests.'
    Write-Fixture (Join-Path $root 'shared/magnolie-organizer/werkzeuge/zeitzonen_erzeugen.py') '# Synthetic timezone recipe; not executed by inventory tests.'
    Write-Fixture (Join-Path $root 'shared/magnolie-organizer/werkzeuge/magnolie_cycle.py') '# Synthetic Python forecast reference.'
    foreach ($name in 'resolver.js', 'port-runtime.js', 'bootstrap.template.js', 'provenance.json', 'tzdb-2026egtz.json', 'LICENSE-tzdb.txt') {
        Write-Fixture (Join-Path $root "shared/magnolie-organizer/werkzeuge/timezones/$name") 'Synthetic reviewed timezone input; inventory only.'
    }
    Write-Fixture (Join-Path $root 'shared/magnolie-organizer/web/i18n/stale-generated.js') '// Must not influence source inventory.'
    foreach ($relative in 'app/web/normative-timezones.js', 'app/web/timezones/provenance.json',
        'shared/magnolie-organizer/web/normative-timezones.js', 'shared/magnolie-organizer/web/timezones/provenance.json') {
        Write-Fixture (Join-Path $root $relative) 'Stale generated timezone output must not influence source inventory.'
    }
    foreach ($name in 'phone-personal-status-ui.cjs', 'appointment-occurrence-delete.cjs', 'appointment-replacement.cjs', 'appointment-legacy-occurrence.cjs',
        'waste-holiday-authority.cjs', 'media-trash-ui.cjs', 'task-context-sort-ui.cjs',
        'school-holiday-sources-ui.cjs', 'school-holiday-once-ui.cjs', 'fixtures/openholidays-schulferien-bw-2026.ics', 'fixtures/openholidays-schulferien-bw-2026.import.json') {
        Write-Fixture (Join-Path $root "shared/magnolie-organizer/pruefungen/$name") '// Synthetic shared regression'
    }
    foreach ($name in 'media_trash_locales.json', 'media_trash_retention_locales.json', 'school_holiday_once_locales.json') {
        Write-Fixture (Join-Path $root "shared/tools/$name") '{"synthetic":true}'
    }
    foreach ($name in 'ProfileLease.cs', 'SmsSubmissionJournal.cs', 'BaumReceipt.cs', 'CloudBackupWorker.cs',
        'FirstRunSetupPhoneServices.cs', 'FirstRunPhoneStartup.cs', 'TelefonInvitation.cs',
        'WindowsCallNotifications.cs', 'TelefonCallActions.cs') {
        Write-Fixture (Join-Path $root $name) '// Synthetic current feature source'
    }
    Write-Fixture (Join-Path $root 'tests/fixtures/recurrence-rfc-oracle.json') '{"synthetic":true}'
    foreach ($name in 'kontakt-sync-contract.json', 'kontakt-import-contract.json', 'phone-region-vectors.json', 'thunderbird-addressbook-fixture.json', 'cycle-forecast-vectors.json', 'recurrence-integration.json', 'recurrence-timezones.json', 'baum-1-receipt-v1-vectors.json', 'new-reviewed-contract.json') {
        Write-Fixture (Join-Path $root "contracts/$name") '{"synthetic":true}'
    }
    Write-Fixture (Join-Path $root 'contracts/holiday-official-catalog.json') '{"publicCoverage":{"":[2026]}}'
    foreach ($name in 'baum-1-receipt-v1.md', 'phone-bluetooth-first-pair.md', 'phone-setup-daemon-lifecycle.md', 'phone-wlan-invitation.md',
        'device-status-v4.md', 'native-call-audio.md', 'call-alert-actions-v2.md', 'sms-plan-review-v1.md', 'media-recovery-preview.md',
        'android-tablet-audit-2026-11-26.md') {
        Write-Fixture (Join-Path $root "contracts/$name") '# Synthetic public contract documentation'
    }
    $license = 'contracts/fixtures/holiday-groups-2026-11-28/OPENHOLIDAYS-DATA-LICENSE.txt'
    $licensePath = Join-Path $root $license
    Write-Fixture $licensePath 'OpenHolidays data attribution'
    $regionalLicense = 'contracts/fixtures/holiday-provider-regions-2026-11-30/OPENHOLIDAYS-DATA-LICENSE.txt'
    Write-Fixture (Join-Path $root $regionalLicense) 'OpenHolidays regional data attribution'
    $holidayInputs = @(
        'shared/magnolie-organizer/pruefungen/holiday-backend/magnolie-organizer',
        'shared/magnolie-organizer/pruefungen/holiday-backend/magnolie_holiday_catalog.py',
        'shared/magnolie-organizer/pruefungen/holiday-backend/magnolie_holiday_catalog_data.py',
        'shared/magnolie-organizer/pruefungen/test_holiday_official_catalog.py',
        'shared/magnolie-organizer/pruefungen/test_holiday_fetch_coverage.py'
    )
    foreach ($relative in $holidayInputs) {
        Write-Fixture (Join-Path $root $relative) '# Synthetic holiday input'
    }
    foreach ($relative in 'local.token', 'local.secret', 'local.pem', '.private-testing/personal.json',
        'an-claude.md', 'shared/magnolie-handbuch/web/.private-testing/personal.json',
        'shared/magnolie-handbuch/web/local.token', 'shared/magnolie-organizer/web/local.token',
        'shared/magnolie-organizer/web/.private-testing/personal.json') {
        Write-Fixture (Join-Path $root $relative)
    }
    # Refs #787: public handoff/recovery evidence is not a release dependency.
    # A linked exclusion boundary must still be rejected before it is skipped.
    $evidenceDirectory = Join-Path $root 'contracts/macos-issue-publication-2026-11-26'
    $outsideEvidence = Join-Path $temp 'outside-evidence'
    [void][IO.Directory]::CreateDirectory($outsideEvidence)
    $linkType = if ([Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) { 'Junction' } else { 'SymbolicLink' }
    New-Item -ItemType $linkType -Path $evidenceDirectory -Target $outsideEvidence | Out-Null
    try { Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null } }
    finally { [IO.Directory]::Delete($evidenceDirectory) }
    foreach ($directory in 'macos-issue-publication-2026-11-26', 'macos-verification-2026-11-26') {
        foreach ($name in 'archive.bundle', 'patches/change.patch.gz', 'host-final.log', 'SHA256SUMS', 'README.md', 'manifest.json') {
            Write-Fixture (Join-Path $root "contracts/$directory/$name") 'Synthetic handoff evidence, not a product contract'
        }
    }
    $files = @(Get-ReleaseArchiveSources $root)
    $names = @($files | ForEach-Object Relative)
    foreach ($language in $catalogLanguages) {
        if ($names -cnotcontains "shared/magnolie-handbuch/web/i18n/$language.js") { throw "Missing handbook catalog: $language" }
    }
    $catalog = Join-Path $manual 'i18n/hsb.js'
    $hsbScript = '<script src="i18n/hsb.js"></script>'
    try {
        Remove-Item -LiteralPath $catalog
        Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        Write-Fixture $manualIndex ($catalogScripts.Replace($hsbScript, ''))
        Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        Write-Fixture $manualIndex "$catalogScripts`n$hsbScript"
        Write-Fixture $catalog ($catalogTemplate -f 'hsb')
        Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        Write-Fixture $manualIndex $catalogScripts
        Write-Fixture $catalog ''
        Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        foreach ($invalid in @(
            ($catalogTemplate -f 'de'),
            'window.MagnolieI18n.registerCatalog("hsb", {"messages":{}});',
            'window.MagnolieI18n.registerCatalog("hsb", {"messages":["not a table"]});',
            'window.MagnolieI18n.registerCatalog("hsb", {"messages":);')) {
            Write-Fixture $catalog $invalid
            Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        }
    } finally {
        Write-Fixture $manualIndex $catalogScripts
        Write-Fixture $catalog ($catalogTemplate -f 'hsb')
    }
    foreach ($relative in $holidayInputs) {
        if ($names -cnotcontains $relative) { throw "Missing calendar adapter test input: $relative" }
    }
    if (@($names | Where-Object { $_ -cmatch '^contracts/(macos-issue-publication-2026-11-26|macos-verification-2026-11-26)/' }).Count) {
        throw 'Public handoff evidence entered release source enumeration.'
    }
    foreach ($relative in 'unexpected.sh', 'OPENHOLIDAYS-DATA-LICENSE.txt', 'macos-verification-2026-11-26-copy/unexpected.log',
        'macos-verification-2026-11-27/unexpected.log', 'nested/macos-verification-2026-11-26/unexpected.log') {
        $unexpected = Join-Path $root "contracts/$relative"
        Write-Fixture $unexpected 'Not an approved contract or evidence path'
        try { Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null } }
        finally { Remove-Item -LiteralPath $unexpected }
    }
    $licenseBytes = [IO.File]::ReadAllBytes($licensePath)
    foreach ($invalidLicense in @([byte[]]@(32), [byte[]]@(255))) {
        try {
            [IO.File]::WriteAllBytes($licensePath, $invalidLicense)
            Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        } finally { [IO.File]::WriteAllBytes($licensePath, $licenseBytes) }
    }
    foreach ($required in 'kontakt-sync-contract.json', 'cycle-forecast-vectors.json', 'baum-1-receipt-v1.md') {
        $contract = Join-Path $root "contracts/$required"
        $originalContract = [IO.File]::ReadAllText($contract)
        try {
            Remove-Item -LiteralPath $contract
            Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
            $invalidContract = if ($required.EndsWith('.json', [StringComparison]::Ordinal)) { 'not JSON' } else { '' }
            Write-Fixture $contract $invalidContract
            Assert-Rejected { Get-ReleaseArchiveSources $root | Out-Null }
        } finally { Write-Fixture $contract $originalContract }
    }
    foreach ($name in 'ProfileLease.cs', 'SmsSubmissionJournal.cs', 'BaumReceipt.cs', 'CloudBackupWorker.cs',
        'FirstRunSetupPhoneServices.cs', 'FirstRunPhoneStartup.cs', 'TelefonInvitation.cs',
        'WindowsCallNotifications.cs', 'TelefonCallActions.cs',
         $license, $regionalLicense, 'contracts/holiday-official-catalog.json', 'contracts/device-status-v4.md',
         'contracts/native-call-audio.md', 'contracts/call-alert-actions-v2.md',
        'contracts/sms-plan-review-v1.md', 'contracts/media-recovery-preview.md',
        'contracts/baum-1-receipt-v1-vectors.json', 'contracts/phone-setup-daemon-lifecycle.md', 'contracts/cycle-forecast-vectors.json',
        'shared/magnolie-handbuch/web/i18n/en.js',
        'tests/mcp-notes-historical-source-fixture.js',
        'shared/magnolie-organizer/web/index.html', 'shared/magnolie-organizer/web/anwendung.js',
        'shared/magnolie-organizer/web/zeichenblatt.js', 'shared/magnolie-organizer/web/i18n.js',
        'shared/magnolie-organizer/web/country-flags.png', 'shared/magnolie-organizer/web/country-flags-LICENSE.txt',
        'shared/magnolie-organizer/po/LINGUAS', 'shared/magnolie-organizer/po/de.po',
        'shared/magnolie-organizer/po/tr.po', 'shared/magnolie-organizer/werkzeuge/po_zu_js.py',
        'shared/magnolie-organizer/werkzeuge/zeitzonen_erzeugen.py', 'shared/magnolie-organizer/werkzeuge/magnolie_cycle.py',
        'shared/magnolie-organizer/pruefungen/appointment-legacy-occurrence.cjs',
        'shared/magnolie-organizer/pruefungen/school-holiday-sources-ui.cjs',
        'shared/magnolie-organizer/pruefungen/school-holiday-once-ui.cjs',
        'shared/tools/school_holiday_once_locales.json',
        'shared/magnolie-organizer/pruefungen/fixtures/openholidays-schulferien-bw-2026.ics',
        'shared/magnolie-organizer/pruefungen/fixtures/openholidays-schulferien-bw-2026.import.json',
        'shared/magnolie-organizer/werkzeuge/timezones/resolver.js',
        'shared/magnolie-organizer/werkzeuge/timezones/port-runtime.js',
        'shared/magnolie-organizer/werkzeuge/timezones/bootstrap.template.js',
        'shared/magnolie-organizer/werkzeuge/timezones/provenance.json',
        'shared/magnolie-organizer/werkzeuge/timezones/tzdb-2026egtz.json',
        'shared/magnolie-organizer/werkzeuge/timezones/LICENSE-tzdb.txt') {
        if ($names -notcontains $name) { throw "Current feature source missing from standalone archive: $name" }
    }
    if ($names -notcontains 'contracts/thunderbird-addressbook-fixture.json' -or
        $names -notcontains 'contracts/recurrence-integration.json' -or
        $names -notcontains 'contracts/recurrence-timezones.json' -or
        $names -notcontains 'tests/fixtures/recurrence-rfc-oracle.json' -or
        $names -notcontains 'contracts/new-reviewed-contract.json' -or
        $names -notcontains 'tests/fixtures/new-schema.sql') { throw 'Standalone source dependencies were dropped.' }
    if (@($names | Where-Object { Test-PrivateReleasePath $_ }).Count) { throw 'Private file entered source enumeration.' }
    if ($names -contains 'contracts/android-tablet-audit-2026-11-26.md') { throw 'Tablet audit entered source enumeration.' }
    if (@($names | Where-Object { $_.StartsWith('shared/magnolie-organizer/web/i18n/', [StringComparison]::Ordinal) }).Count) { throw 'Locally generated Linux catalogues entered source enumeration.' }
    if (@($names | Where-Object { $_ -match '^(?:app|shared/magnolie-organizer)/web/(?:normative-timezones\.js$|timezones/)' }).Count) { throw 'Locally generated timezone assets entered source enumeration.' }
    $tree = Join-Path $temp 'archive-tree'
    foreach ($file in $files) {
        $target = Join-Path $tree $file.Relative
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
        Copy-Item -LiteralPath $file.Source -Destination $target
    }
    [void][IO.Directory]::CreateDirectory($output)
    $archive = Join-Path $output ($prefix + 'Source.zip')
    New-DeterministicZip $tree $archive $top
    Assert-SourceArchive $archive $root $version
    # Public evidence must also be rejected when injected into a finished ZIP.
    # Only the exact public review/preview paths are allowed, never similar or nested names.
    foreach ($relative in 'contracts/internal-review.md', 'contracts/nested/media-recovery-preview.md', 'contracts/media-recovery-preview-copy.md',
        'contracts/macos-issue-publication-2026-11-26/injected.md', 'contracts/macos-verification-2026-11-26/injected.md') {
        $internalReview = Join-Path $root $relative
        Write-Fixture $internalReview '# Synthetic internal review, not a public protocol'
        $zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Update)
        try {
            $entry = $zip.CreateEntry("$top/$relative")
            $writer = [IO.StreamWriter]::new($entry.Open())
            try { $writer.Write([IO.File]::ReadAllText($internalReview)) } finally { $writer.Dispose() }
        } finally { $zip.Dispose() }
        Assert-Rejected { Assert-SourceArchive $archive $root $version }
        $zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Update)
        try { $zip.GetEntry("$top/$relative").Delete() } finally { $zip.Dispose() }
        Remove-Item -LiteralPath $internalReview
        Assert-SourceArchive $archive $root $version
    }
    foreach ($suffix in 'x64.zip', 'Setup-x64.exe', 'Setup-x64.exe.build.json') {
        Write-Fixture (Join-Path $output ($prefix + $suffix))
    }
    Write-WindowsCandidateRecord $root $output $version
    Assert-WindowsCandidate $root $output $version
    $licensePath = Join-Path $root 'LICENSE'
    $originalLicense = [IO.File]::ReadAllText($licensePath)
    Write-Fixture $licensePath 'changed canonical source while all candidate hashes remain valid'
    Assert-Rejected { Assert-WindowsCandidate $root $output $version }
    Write-Fixture $licensePath $originalLicense
    Assert-WindowsCandidate $root $output $version
    $artifacts = @(Get-ChildItem -LiteralPath $output -File | ForEach-Object {
        [pscustomobject]@{ Source = $_.FullName; DisplayPath = $_.Name }
    })
    $checksums = Join-Path $output 'synthetic.sha256'
    Write-ReleaseChecksums $root $version $checksums $artifacts
    Assert-Rejected { Write-ReleaseChecksums $root $version $checksums @([pscustomobject]@{ Source = $archive; DisplayPath = '../Source.zip' }) }
    Write-Fixture (Join-Path $output ($prefix + 'Setup-x64.exe')) 'changed installer'
    Assert-Rejected { Assert-WindowsCandidate $root $output $version }

    $zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Update)
    try {
        $entry = $zip.CreateEntry("$top/leak.token")
        $writer = [IO.StreamWriter]::new($entry.Open())
        try { $writer.Write('SYNTHETIC NON-CREDENTIAL') } finally { $writer.Dispose() }
    } finally { $zip.Dispose() }
    Assert-Rejected { Assert-SourceArchive $archive $root $version }
    $publish = Join-Path $temp 'publish'
    Write-Fixture (Join-Path $publish 'web/anwendung.js')
    Assert-BinaryPayloadFiles $publish
    Write-Fixture (Join-Path $publish 'tests/fixtures/new-schema.sql')
    Assert-Rejected { Assert-BinaryPayloadFiles $publish }
    $vm = Join-Path (Split-Path -Parent (Split-Path -Parent $Common)) 'vm/TestInstallerUpdate.ps1'
    $installerName = $prefix + 'Setup-x64.exe'
    $candidatePath = Join-Path $output 'candidate.json'
    $candidateData = @{
        schema = 'magnolie-desktop-candidate-v2'; version = $version; sourceSha256 = ('0' * 64)
        artifacts = @{ $installerName = @{ sha256 = (Get-FileHash (Join-Path $output $installerName)).Hash.ToLowerInvariant() } }
    }
    Write-Fixture $candidatePath ($candidateData | ConvertTo-Json -Depth 5)
    $pwsh = (Get-Process -Id $PID).Path
    Invoke-NativeCommand $pwsh @('-NoProfile', '-File', $vm, '-CandidateRecord', $candidatePath, '-ValidateOnly')
    Write-Fixture (Join-Path $output $installerName) 'tampered native media fixture'
    $vmRejected = $false
    try { Invoke-NativeCommand $pwsh @('-NoProfile', '-File', $vm, '-CandidateRecord', $candidatePath, '-ValidateOnly') 2>$null }
    catch { $vmRejected = $true }
    if (-not $vmRejected) { throw 'VM validation accepted a changed installer.' }
    # The actual publication helper, with ordinary text files and no build/signing.
    foreach ($failurePhase in 'validation', 'cleanup') {
        $transaction = Join-Path $temp $failurePhase
        $changes = @()
        foreach ($name in 'first', 'second') {
            $live = Join-Path $transaction "$name.live"
            $staged = Join-Path $transaction "$name.stage"
            Write-Fixture $live "OLD $name"
            Write-Fixture $staged "NEW $name"
            $changes += ,@($staged, $live)
        }
        if ($failurePhase -eq 'validation') {
            Assert-Rejected { Install-StagedPaths $changes { throw 'Synthetic validation fault' } }
            foreach ($name in 'first', 'second') {
                if ([IO.File]::ReadAllText((Join-Path $transaction "$name.live")) -cne "OLD $name") { throw 'Validation rollback failed.' }
            }
        } else {
            $script:recoveryDeletes = 0
            function Remove-Item {
                param([Parameter(Position=0)][Alias('LiteralPath')][string] $Path, [switch] $Recurse, [switch] $Force)
                if ($Path -like '*.rollback-recovery-*') {
                    $script:recoveryDeletes++
                    if ($script:recoveryDeletes -eq 2) { throw 'Synthetic recovery cleanup fault' }
                }
                Microsoft.PowerShell.Management\Remove-Item -LiteralPath $Path -Recurse:$Recurse -Force:$Force
            }
            try {
                $message = ''
                try { Install-StagedPaths $changes } catch { $message = $_.Exception.Message }
                if ($message -notlike 'Publication committed; cleanup failed.*') { throw 'Cleanup failure status was lost.' }
                foreach ($name in 'first', 'second') {
                    if ([IO.File]::ReadAllText((Join-Path $transaction "$name.live")) -cne "NEW $name") { throw 'Cleanup destroyed committed output.' }
                }
                if (@(Get-ChildItem $transaction -Filter '*.rollback-recovery-*').Count -ne 1) { throw 'Remaining recovery copy was not preserved.' }
            } finally {
                Microsoft.PowerShell.Management\Remove-Item Function:Remove-Item
            }
        }
    }
    Write-Output 'Windows source, private-path, new-fixture, provenance and flat-checksum fixtures passed.'
} finally {
    [Environment]::SetEnvironmentVariable('MAGNOLIE_HANDBOOK_WEB', $oldHandbookOverride)
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Recurse -Force }
}
