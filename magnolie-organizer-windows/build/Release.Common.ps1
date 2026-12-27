$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Get-ReleaseVersion([string] $Root) {
    [xml]$props = Get-Content -LiteralPath (Join-Path $Root "Directory.Build.props") -Raw
    $value = [string]$props.Project.PropertyGroup.Version
    if ($value -notmatch '^\d+\.\d+\.\d+$') { throw "Directory.Build.props enthält keine gültige Version." }
    return $value
}

function Read-HandbookUtf8([IO.FileInfo] $File) {
    Assert-SourceFileSafe $File
    # PortHandbook reads UTF-8. Do not silently substitute U+FFFD or switch
    # to UTF-16 for a file the Windows port would subsequently misread.
    $bytes = [IO.File]::ReadAllBytes($File.FullName)
    try {
        $text = [Text.UTF8Encoding]::new($false, $true).GetString($bytes)
    } catch [Text.DecoderFallbackException] {
        throw "Windows handbook file is not valid UTF-8: $($File.Name)"
    }
    if ($text.Length -and $text[0] -eq [char]0xFEFF) { return $text.Substring(1) }
    return $text
}

function Get-SharedHandbookWeb([string] $Root) {
    $canonical = Join-Path (Split-Path -Parent $Root) 'magnolie-handbuch/web'
    if (-not (Test-Path -LiteralPath $canonical -PathType Container)) {
        $canonical = Join-Path $Root 'shared/magnolie-handbuch/web'
    }
    $configured = [Environment]::GetEnvironmentVariable('MAGNOLIE_HANDBOOK_WEB')
    $comparison = if ([Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    if ($configured -and -not [string]::Equals([IO.Path]::GetFullPath($configured), [IO.Path]::GetFullPath($canonical), $comparison)) {
        throw 'Handbook build override must refer to the canonical source, not another projection.'
    }
    $candidates = @($canonical)
    foreach ($candidate in $candidates) {
        $full = [IO.Path]::GetFullPath($candidate)
        if ((Test-Path -LiteralPath (Join-Path $full "index.html") -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $full "inhalt.js") -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $full "i18n/de.js") -PathType Leaf)) {
            $index = Get-Item -LiteralPath (Join-Path $full 'index.html')
            $references = @([regex]::Matches((Read-HandbookUtf8 $index), '<script src="i18n/([^"]*)"></script>') |
                ForEach-Object { $_.Groups[1].Value })
            $catalogs = @(Get-ChildItem -LiteralPath (Join-Path $full 'i18n') -Force)
            if ($references.Count -ne 20 -or @($references | Sort-Object -CaseSensitive -Unique).Count -ne 20 -or
                @($references | Where-Object { $_ -cnotmatch '^[A-Za-z_]+\.js$' }).Count -or
                $catalogs.Count -ne 20 -or @($catalogs | Where-Object { $_.PSIsContainer -or $_.Length -eq 0 }).Count -or
                (Compare-Object $references @($catalogs | ForEach-Object Name) -CaseSensitive)) {
                throw 'Windows handbook must contain all 20 distinct, non-empty referenced catalogs.'
            }
            foreach ($catalog in $catalogs) {
                $script = (Read-HandbookUtf8 $catalog).TrimEnd()
                $registration = 'window.MagnolieI18n.registerCatalog("{0}", ' -f $catalog.BaseName
                if (-not $script.StartsWith($registration, [StringComparison]::Ordinal) -or
                    -not $script.EndsWith(');', [StringComparison]::Ordinal)) {
                    throw "Windows handbook catalog does not register its own language: $($catalog.Name)"
                }
                $json = $script.Substring($registration.Length, $script.Length - $registration.Length - 2)
                # ConvertFrom-Json also accepts comments and trailing commas.
                # Only the generator's JSON payload is data; never execute the wrapper.
                $document = $null
                try {
                    $document = [System.Text.Json.JsonDocument]::Parse($json)
                    $messages = $document.RootElement.GetProperty('messages')
                    $hasMessages = $messages.ValueKind -eq [System.Text.Json.JsonValueKind]::Object -and
                        $messages.EnumerateObject().MoveNext()
                } catch {
                    throw "Windows handbook catalog contains invalid JSON or lacks messages: $($catalog.Name)"
                } finally {
                    if ($null -ne $document) { $document.Dispose() }
                }
                if (-not $hasMessages) { throw "Windows handbook catalog has no translated messages: $($catalog.Name)" }
            }
            return $full
        }
    }
    throw "Gemeinsame Handbuchquelle magnolie-handbuch/web fehlt."
}

function Test-PrivateReleasePath([string] $Relative) {
    $parts = $Relative.Replace('\', '/') -split '/'
    return [bool]($parts | Where-Object {
        $_ -match '^(?i)(?:\.private(?:-.*)?|\.claude|\.idea|\.vscode|\.ssh|\.aws|\.azure|\.config|\.local|\.cache|\.pytest_cache|an-claude\.md|\.env(?:\..*)?|settings\.local\.json|local\.properties|schluessel\.properties)$' -or
        $_ -match '(?i)\.(?:pem|key|pfx|p12|jks|keystore|secret|token)$'
    })
}

function Assert-SourceFileSafe([IO.FileInfo] $File) {
    if (($File.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Source symlinks are not permitted.' }
    for ($directory = $File.Directory; $null -ne $directory; $directory = $directory.Parent) {
        if (($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Source directory links are not permitted.' }
    }
    $text = [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($File.FullName))
    if ($text -match '-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----\r?\n') { throw 'Private key material in source input.' }
    $branding = [Environment]::GetEnvironmentVariable('MAGNOLIE_CONTRIBUTOR_HASH')
    if ($branding -match '^[0-9a-fA-F]{64}$' -and $branding -ne ('0' * 64) -and
        $text.IndexOf($branding, [StringComparison]::OrdinalIgnoreCase) -ge 0) { throw 'Private branding in source input.' }
}

function Get-ReleaseSourceFiles([string] $Root) {
    $excludedDirectories = @(".git", ".private-testing", ".claude", ".idea", ".vscode", "__pycache__", "Ausgabe", "bin", "handbook-windows-i18n", "handbuch", "node_modules", "obj", "shared", "contracts")
    $internalNotePattern = '(?i)(REVIEW|ENTWURF|OFFENE[-_ ]?PUNKTE|ANALYSE|PLAN|AUDIT).*\.md$'
    $generatedReleasePattern = '(?i)^(?:Magnolie-Organizer-Windows-.*-Setup-.*\.exe(?:\.build\.json)?|.*-x64\.zip|.*-Source\.zip|.*-PRUEFSUMMEN\.sha256)$'
    Get-ChildItem -LiteralPath $Root -Recurse -File -Force | Where-Object {
        $relative = [IO.Path]::GetRelativePath($Root, $_.FullName)
        $parts = $relative -split '[\\/]'
        -not ($parts | Where-Object { $excludedDirectories -contains $_ }) -and
            -not ($parts | Where-Object { $_ -match '\.rollback(?:-recovery-.*)?$' }) -and
            -not ($parts | Where-Object { $_ -like '.release-staging-*' }) -and
            $_.Name -notmatch $internalNotePattern -and
            $_.Name -notlike "*~" -and
            -not (Test-PrivateReleasePath $relative) -and
            -not ($relative.Replace('\', '/') -match '^app/web/(?:normative-timezones\.js$|timezones/)') -and
            $_.Extension -ine ".pyc" -and
            $_.Extension -notin @(".iso", ".qcow2", ".vdi", ".vhd", ".vhdx", ".img", ".raw", ".ppm", ".pdb") -and
            $_.Extension -notin @(".pfx", ".p12", ".pem", ".key") -and
            $_.Name -notmatch '(?i)^(?:\.env(?:\..*)?|settings\.local\.json)$' -and
            -not ($parts[0] -ieq "vm" -and $_.Extension -ieq ".png") -and
            $_.Name -notmatch $generatedReleasePattern -and
            $_.Name -ine ".magnolie-windows-release.lock" -and
            $_.Name -notlike '*-provenance.json'
    } | Sort-Object { [IO.Path]::GetRelativePath($Root, $_.FullName).Replace('\', '/') }
}

function Get-ReleaseCatalogLanguages([string] $PoDirectory) {
    $linguas = Get-Item -LiteralPath (Join-Path $PoDirectory 'LINGUAS') -ErrorAction Stop
    Assert-SourceFileSafe $linguas
    $languages = @([IO.File]::ReadAllText($linguas.FullName) -split '\s+' | Where-Object { $_ })
    if (-not $languages.Count -or @($languages | Sort-Object -Unique).Count -ne $languages.Count -or
        @($languages | Where-Object { $_ -cnotmatch '^[A-Za-z][A-Za-z0-9_@-]*$' }).Count) { throw 'Invalid or repeated source catalogue language.' }
    foreach ($language in $languages) {
        $file = Get-Item -LiteralPath (Join-Path $PoDirectory ($language + '.po')) -ErrorAction Stop
        Assert-SourceFileSafe $file
    }
    return $languages
}

function Get-SharedLinuxLocaleInputs([string] $LinuxRoot) {
    $po = Join-Path $LinuxRoot 'po'
    $languages = @(Get-ReleaseCatalogLanguages $po)
    if ($languages -cnotcontains 'de' -or $languages -cnotcontains 'tr') { throw 'Independent GUI locale regression inputs de/tr are required.' }
    foreach ($relative in @('po/LINGUAS', 'werkzeuge/po_zu_js.py') + @($languages | ForEach-Object { 'po/' + $_ + '.po' })) {
        $file = Get-Item -LiteralPath (Join-Path $LinuxRoot $relative) -ErrorAction Stop
        Assert-SourceFileSafe $file
        [pscustomobject]@{ Source = $file.FullName; Relative = 'shared/magnolie-organizer/' + $relative }
    }
}

function Get-SharedLinuxTimezoneInputs([string] $LinuxRoot) {
    $generator = Get-Item -LiteralPath (Join-Path $LinuxRoot 'werkzeuge/zeitzonen_erzeugen.py') -ErrorAction Stop
    Assert-SourceFileSafe $generator
    [pscustomobject]@{ Source = $generator.FullName; Relative = 'shared/magnolie-organizer/werkzeuge/zeitzonen_erzeugen.py' }
    $source = Join-Path (Split-Path -Parent $LinuxRoot) 'port-adapters/timezones'
    if (-not (Test-Path -LiteralPath $source)) { $source = Join-Path $LinuxRoot 'werkzeuge/timezones' }
    foreach ($name in 'resolver.js', 'port-runtime.js', 'bootstrap.template.js', 'provenance.json', 'tzdb-2026egtz.json', 'LICENSE-tzdb.txt') {
        $file = Get-Item -LiteralPath (Join-Path $source $name) -ErrorAction Stop
        Assert-SourceFileSafe $file
        [pscustomobject]@{ Source = $file.FullName; Relative = 'shared/magnolie-organizer/werkzeuge/timezones/' + $name }
    }
}

function Get-ReleaseArchiveSources([string] $Root) {
    $oracleRelative = 'tests/fixtures/recurrence-rfc-oracle.json'
    foreach ($file in Get-ReleaseSourceFiles $Root) {
        if ([IO.Path]::GetRelativePath($Root, $file.FullName).Replace('\', '/') -ceq $oracleRelative) { continue }
        Assert-SourceFileSafe $file
        [pscustomobject]@{
            Source = $file.FullName
            Relative = [IO.Path]::GetRelativePath($Root, $file.FullName).Replace('\', '/')
        }
    }
    $notesFixtures = Join-Path (Split-Path -Parent $Root) 'magnolie-notes/app/src/test/resources'
    foreach ($name in 'notes-actor-start.json', 'notes-actor-data.json', 'notes-actor-ack.json', 'notes-actor-cancel.json') {
        $fixture = Join-Path $notesFixtures $name
        if (Test-Path -LiteralPath $fixture -PathType Leaf) {
            $file = Get-Item -LiteralPath $fixture
            Assert-SourceFileSafe $file
            [pscustomobject]@{ Source = $file.FullName; Relative = "tests/resources/$name" }
        }
    }
    $handbookWeb = Get-SharedHandbookWeb $Root
    foreach ($file in Get-ChildItem -LiteralPath $handbookWeb -Recurse -File -Force |
        Sort-Object { [IO.Path]::GetRelativePath($handbookWeb, $_.FullName).Replace('\', '/') }) {
        $relative = [IO.Path]::GetRelativePath($handbookWeb, $file.FullName).Replace('\', '/')
        if (Test-PrivateReleasePath $relative) { continue }
        if (($relative -split '/') | Where-Object { $_ -in @('.git', 'node_modules', '__pycache__') }) { continue }
        Assert-SourceFileSafe $file
        [pscustomobject]@{
            Source = $file.FullName
            Relative = "shared/magnolie-handbuch/web/$([IO.Path]::GetRelativePath($handbookWeb, $file.FullName).Replace('\', '/'))"
        }
    }
    # Keep the independent Linux GUI reference inside standalone sources.
    # Historical exact-delta tests and artwork checks must not reach back into
    # an outer canonical checkout or silently drop their second GUI matrix.
    $linuxWeb = Join-Path (Split-Path -Parent $Root) 'magnolie-organizer/web'
    if (-not (Test-Path -LiteralPath (Join-Path $linuxWeb 'index.html') -PathType Leaf)) {
        $linuxWeb = Join-Path $Root 'shared/magnolie-organizer/web'
    }
    foreach ($required in 'index.html', 'anwendung.js', 'zeichenblatt.js', 'i18n.js', 'country-flags.png', 'country-flags-LICENSE.txt') {
        if (-not (Test-Path -LiteralPath (Join-Path $linuxWeb $required) -PathType Leaf)) { throw "Independent Linux GUI source missing: $required" }
    }
    foreach ($file in Get-ChildItem -LiteralPath $linuxWeb -Recurse -File -Force |
        Sort-Object { [IO.Path]::GetRelativePath($linuxWeb, $_.FullName).Replace('\', '/') }) {
        $relative = [IO.Path]::GetRelativePath($linuxWeb, $file.FullName).Replace('\', '/')
        # These ignored generator outputs must not make a source archive depend
        # on whether a developer happened to generate catalogues beforehand.
        if ($relative.StartsWith('i18n/', [StringComparison]::Ordinal)) { continue }
        if ($relative -ceq 'normative-timezones.js' -or $relative.StartsWith('timezones/', [StringComparison]::Ordinal)) { continue }
        if (Test-PrivateReleasePath $relative) { continue }
        if (($relative -split '/') | Where-Object { $_ -in @('.git', 'node_modules', '__pycache__') }) { continue }
        Assert-SourceFileSafe $file
        [pscustomobject]@{ Source = $file.FullName; Relative = "shared/magnolie-organizer/web/$relative" }
    }
    $linuxRoot = Split-Path -Parent $linuxWeb
    Get-SharedLinuxLocaleInputs $linuxRoot
    Get-SharedLinuxTimezoneInputs $linuxRoot
    # The country expansion test obtains offline responses from the actual
    # Linux calendar adapter in both the checkout and standalone test layouts.
    $holidayBackend = Join-Path $linuxRoot 'bin'
    if (-not (Test-Path -LiteralPath $holidayBackend -PathType Container)) {
        $holidayBackend = Join-Path $linuxRoot 'pruefungen/holiday-backend'
    }
    foreach ($name in 'magnolie-organizer', 'magnolie_holiday_catalog.py', 'magnolie_holiday_catalog_data.py') {
        $file = Get-Item -LiteralPath (Join-Path $holidayBackend $name)
        Assert-SourceFileSafe $file
        [pscustomobject]@{ Source = $file.FullName; Relative = "shared/magnolie-organizer/pruefungen/holiday-backend/$name" }
    }
    # The cross-engine forecast test needs this one Linux source, not Linux executables.
    $cycleReference = Join-Path $linuxRoot 'bin/magnolie_cycle.py'
    if (-not (Test-Path -LiteralPath $cycleReference -PathType Leaf)) {
        $cycleReference = Join-Path $linuxRoot 'werkzeuge/magnolie_cycle.py'
    }
    $cycleFile = Get-Item -LiteralPath $cycleReference -ErrorAction Stop
    Assert-SourceFileSafe $cycleFile
    [pscustomobject]@{ Source = $cycleFile.FullName; Relative = 'shared/magnolie-organizer/werkzeuge/magnolie_cycle.py' }
    # These reviewed shared regressions are part of tests/run.js. Standalone
    # source archives must carry them instead of reaching outside the archive.
    $sharedTests = Join-Path (Split-Path -Parent $Root) 'magnolie-organizer/pruefungen'
    if (-not (Test-Path -LiteralPath $sharedTests -PathType Container)) { $sharedTests = Join-Path $Root 'shared/magnolie-organizer/pruefungen' }
    foreach ($name in 'phone-personal-status-ui.cjs', 'appointment-occurrence-delete.cjs', 'appointment-replacement.cjs', 'appointment-legacy-occurrence.cjs',
        'waste-holiday-authority.cjs', 'media-trash-ui.cjs', 'task-context-sort-ui.cjs',
        'school-holiday-sources-ui.cjs', 'school-holiday-once-ui.cjs', 'fixtures/openholidays-schulferien-bw-2026.ics', 'fixtures/openholidays-schulferien-bw-2026.import.json',
        'test_holiday_official_catalog.py', 'test_holiday_fetch_coverage.py') {
        $file = Get-Item -LiteralPath (Join-Path $sharedTests $name)
        Assert-SourceFileSafe $file
        [pscustomobject]@{ Source = $file.FullName; Relative = "shared/magnolie-organizer/pruefungen/$name" }
    }
    $sharedTools = Join-Path (Split-Path -Parent $Root) 'tools'
    if (-not (Test-Path -LiteralPath $sharedTools -PathType Container)) { $sharedTools = Join-Path $Root 'shared/tools' }
    foreach ($name in 'media_trash_locales.json', 'media_trash_retention_locales.json', 'school_holiday_once_locales.json') {
        $file = Get-Item -LiteralPath (Join-Path $sharedTools $name)
        Assert-SourceFileSafe $file
        [void]([IO.File]::ReadAllText($file.FullName) | ConvertFrom-Json)
        [pscustomobject]@{ Source = $file.FullName; Relative = "shared/tools/$name" }
    }
    $contracts = Join-Path (Split-Path -Parent $Root) 'contracts'
    if (-not (Test-Path -LiteralPath $contracts -PathType Container)) { $contracts = Join-Path $Root 'contracts' }
    foreach ($required in 'kontakt-sync-contract.json', 'kontakt-import-contract.json', 'phone-region-vectors.json', 'thunderbird-addressbook-fixture.json', 'cycle-forecast-vectors.json', 'recurrence-integration.json', 'recurrence-timezones.json', 'baum-1-receipt-v1-vectors.json', 'baum-1-receipt-v1.md', 'phone-bluetooth-first-pair.md', 'phone-setup-daemon-lifecycle.md', 'phone-wlan-invitation.md') {
        if (-not (Test-Path -LiteralPath (Join-Path $contracts $required) -PathType Leaf)) { throw "Shared contract missing: $required" }
    }
    # Refs #787: these exact public handoff/proof trees are not release inputs.
    # Keep new reviewed JSON/Markdown contracts and all existing safety checks.
    $evidenceDirectories = @('macos-issue-publication-2026-11-26', 'macos-verification-2026-11-26')
    $holidayFixtureLicenses = @(
        'fixtures/holiday-groups-2026-11-28/OPENHOLIDAYS-DATA-LICENSE.txt',
        'fixtures/holiday-provider-regions-2026-11-30/OPENHOLIDAYS-DATA-LICENSE.txt'
    )
    foreach ($entry in Get-ChildItem -LiteralPath $contracts -Force) {
        if ($entry.Name -cin $evidenceDirectories -and
            (-not $entry.PSIsContainer -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
            throw 'Contract evidence boundary must be an ordinary directory, not a file or link.'
        }
    }
    foreach ($file in Get-ChildItem -LiteralPath $contracts -Recurse -File -Force | Sort-Object FullName) {
        $relative = [IO.Path]::GetRelativePath($contracts, $file.FullName).Replace('\', '/')
        $parts = @($relative -split '/')
        if ($parts.Count -gt 1 -and $parts[0] -cin $evidenceDirectories) { continue }
        if (Test-PrivateReleasePath $relative) { continue }
        if ($relative -ceq 'android-tablet-audit-2026-11-26.md') {
            # Refs #795: historical review evidence, not a product contract.
            Assert-SourceFileSafe $file
            continue
        }
        if ($file.Extension -cnotin @('.json', '.md') -and $relative -cnotin $holidayFixtureLicenses) {
            throw "Unexpected file in shared contracts: $relative"
        }
        Assert-SourceFileSafe $file
        $content = if ($relative -cin $holidayFixtureLicenses) {
            [Text.UTF8Encoding]::new($false, $true).GetString([IO.File]::ReadAllBytes($file.FullName))
        } else { [IO.File]::ReadAllText($file.FullName) }
        # Contract maps can use the empty key for nationwide coverage.
        if ($file.Extension -ceq '.json') { [void]($content | ConvertFrom-Json -AsHashtable) }
        elseif (-not $content.Trim()) { throw "Empty contract documentation or license: $relative" }
        [pscustomobject]@{ Source = $file.FullName; Relative = "contracts/$relative" }
    }
    $oracle = Join-Path (Split-Path -Parent $Root) 'magnolie-organizer/pruefungen/fixtures/recurrence-rfc-oracle.json'
    if (-not (Test-Path -LiteralPath $oracle -PathType Leaf)) { $oracle = Join-Path $Root $oracleRelative }
    $oracleFile = Get-Item -LiteralPath $oracle
    Assert-SourceFileSafe $oracleFile
    [void]([IO.File]::ReadAllText($oracleFile.FullName) | ConvertFrom-Json)
    [pscustomobject]@{ Source = $oracleFile.FullName; Relative = $oracleRelative }
}

function Invoke-NativeCommand([string] $FilePath, [object[]] $ArgumentList = @()) {
    & $FilePath @ArgumentList
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        $error = [InvalidOperationException]::new("Nativer Befehl fehlgeschlagen: $FilePath (Exitcode $exitCode)")
        $error.Data["Command"] = $FilePath
        $error.Data["ExitCode"] = $exitCode
        throw $error
    }
}

function Invoke-WindowsApplicationSelfTest {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [Parameter(Mandatory)]
        [ValidateSet('--self-test', '--packaging-self-test')][string] $TestSwitch
    )

    # PowerShell can return from invoking a WinExe before its process exits.
    $startInfo = [Diagnostics.ProcessStartInfo]::new($FilePath, $TestSwitch)
    $startInfo.UseShellExecute = $false
    $startInfo.WorkingDirectory = Split-Path -Parent $FilePath
    Write-Host "Start: `"$FilePath`" $TestSwitch"
    $process = [Diagnostics.Process]::Start($startInfo)
    try {
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        Write-Host "$TestSwitch Prozess-Exitcode=$exitCode"
        if ($exitCode -ne 0) {
            $error = [InvalidOperationException]::new("Windows-Selbsttest fehlgeschlagen: $TestSwitch (Exitcode $exitCode)")
            $error.Data["Command"] = $FilePath
            $error.Data["ExitCode"] = $exitCode
            throw $error
        }
    } finally {
        $process.Dispose()
    }
}

# Preserve missing keys as missing. On modern .NET, passing PowerShell's
# $null to the string setter can instead create an explicit empty override.
function Restore-SourceEnvironment([hashtable] $saved) {
    foreach ($variable in $saved.Keys) {
        if ($null -ne $saved[$variable]) {
            [Environment]::SetEnvironmentVariable($variable, $saved[$variable])
        } elseif (Test-Path -LiteralPath "Env:$variable") {
            Remove-Item -LiteralPath "Env:$variable"
        }
    }
}

function Invoke-ReleaseWebTests([string] $Root) {
    $previous = $env:MAGNOLIE_CORE_TESTS
    try {
        # Both release callers have just run this build from their own extracted source.
        $env:MAGNOLIE_CORE_TESTS = Join-Path $Root 'tests/bin/Release/net8.0/CoreTests.dll'
        Invoke-NativeCommand "bun" @("run", "test")
    } finally {
        $env:MAGNOLIE_CORE_TESTS = $previous
    }
}

function Update-WebCatalogs([string] $Root, [string] $Python) {
    Invoke-NativeCommand $Python @('-B', (Join-Path $Root 'werkzeuge/pot_erzeugen.py'))
    $po = Join-Path $Root 'app/po'
    $languages = @(Get-ReleaseCatalogLanguages $po)
    $nativeArguments = @('-B', (Join-Path $Root 'werkzeuge/po_zu_native.py'), (Join-Path $Root 'app/native-i18n.json'))
    foreach ($language in $languages) {
        $inputFile = Join-Path $po ($language + '.po')
        Invoke-NativeCommand $Python @('-B', (Join-Path $Root 'werkzeuge/po_zu_js.py'),
            $language, $inputFile, (Join-Path $Root ('app/web/i18n/' + $language + '.js')))
        $nativeArguments += @($language, $inputFile)
    }
    Invoke-NativeCommand $Python $nativeArguments
}

function Initialize-StandaloneWebCatalogs([string] $Root, [string] $Python) {
    $comparison = if ([Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    if ([IO.Path]::GetFullPath($Root).Equals([IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot)), $comparison)) {
        throw 'Standalone catalogue generation must not modify the caller source tree.'
    }
    $linux = Join-Path $Root 'shared/magnolie-organizer'
    # Validate all included recipe inputs BEFORE changing any derived data.
    $null = @(Get-SharedLinuxLocaleInputs $linux)
    $null = @(Get-SharedLinuxTimezoneInputs $linux)
    $po = Join-Path $Root 'app/po'
    $languages = @(Get-ReleaseCatalogLanguages $po)
    foreach ($relative in 'werkzeuge/pot_erzeugen.py', 'werkzeuge/po_zu_js.py', 'werkzeuge/po_zu_native.py') {
        Assert-SourceFileSafe (Get-Item -LiteralPath (Join-Path $Root $relative) -ErrorAction Stop)
    }
    $timezoneGenerator = Join-Path $linux 'werkzeuge/zeitzonen_erzeugen.py'
    $timezoneSource = Join-Path $linux 'werkzeuge/timezones'
    # This check precedes ALL locale/asset writes. Missing or changed normative
    # inputs cannot leave apparently refreshed catalogues beside stale rules.
    Invoke-NativeCommand $Python @('-B', $timezoneGenerator, '--source', $timezoneSource, '--check')
    Invoke-NativeCommand $Python @('-B', (Join-Path $Root 'werkzeuge/pot_erzeugen.py'), '--output', (Join-Path $po 'magnolie-organizer.pot'))
    $nativeArguments = @('-B', (Join-Path $Root 'werkzeuge/po_zu_native.py'), (Join-Path $Root 'app/native-i18n.json'))
    foreach ($language in $languages) {
        $inputFile = Join-Path $po ($language + '.po')
        Invoke-NativeCommand $Python @('-B', (Join-Path $Root 'werkzeuge/po_zu_js.py'), $language, $inputFile, (Join-Path $Root ('app/web/i18n/' + $language + '.js')))
        $nativeArguments += @($language, $inputFile)
    }
    Invoke-NativeCommand $Python $nativeArguments
    foreach ($language in @(Get-ReleaseCatalogLanguages (Join-Path $linux 'po'))) {
        Invoke-NativeCommand $Python @('-B', (Join-Path $linux 'werkzeuge/po_zu_js.py'), $language,
            (Join-Path $linux ('po/' + $language + '.po')), (Join-Path $linux ('web/i18n/' + $language + '.js')))
    }
    foreach ($web in @((Join-Path $Root 'app/web'), (Join-Path $linux 'web'))) {
        Invoke-NativeCommand $Python @('-B', $timezoneGenerator, '--source', $timezoneSource, '--output', $web)
    }
}

function New-ReleaseSourceArchive([string] $root, [string] $version, [string] $tree, [string] $stagedArchive) {
    $name = "Magnolie-Organizer-Windows-$version"
    if (-not (Test-Path (Join-Path $root "LICENSE") -PathType Leaf)) { throw "GPLv3-LICENSE fehlt; Quellarchiv wird nicht erzeugt." }
    New-Item -ItemType Directory -Path $tree | Out-Null
    $files = Get-ReleaseArchiveSources $root
    foreach ($file in $files) {
        $relative = $file.Relative
        $target = Join-Path $tree $relative
        $parent = Split-Path -Parent $target
        if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent | Out-Null }
        Copy-Item -LiteralPath $file.Source -Destination $target
    }
    foreach ($required in "app/magnolie-organizer.ico", "app/web/kaffee-qr.mga", "app/symbole/48x48/magnolie-organizer.png", "app/symbole/64x64/magnolie-organizer.png", "app/symbole/128x128/magnolie-organizer.png", "app/symbole/256x256/magnolie-organizer.png", "contracts/kontakt-sync-contract.json", "tests/resources/personal-sync-contract.json", "tests/resources/telefon-control-contract.json", "tests/resources/linux-parity-contract.json", "tests/linux-parity-fixture.js", "tests/generate-linux-parity-fixture.js", "shared/magnolie-handbuch/web/index.html", "shared/magnolie-handbuch/web/inhalt.js", "shared/magnolie-handbuch/web/kaffee-qr.mga", "shared/magnolie-handbuch/web/maik-walter.mga", "LICENSE") {
        if (-not (Test-Path (Join-Path $tree $required) -PathType Leaf)) { throw "Quellarchiv-Pflichtdatei fehlt: $required" }
    }
    New-DeterministicZip $tree $stagedArchive $name
    foreach ($required in 'notes-actor-start.json', 'notes-actor-data.json', 'notes-actor-ack.json', 'notes-actor-cancel.json') {
        if (-not (Test-Path -LiteralPath (Join-Path $tree "tests/resources/$required") -PathType Leaf)) { throw "Shared actor fixture missing: $required" }
    }
}

# Exercise automatic resolution in a separate cold extraction, outside
# checkout ancestry. The complete package suites always run afterwards.
function Invoke-HostedStandaloneChecks([string] $standalone) {
    $saved = @{}
    $pushed = $false
    try {
        foreach ($variable in 'MAGNOLIE_HANDBOOK_WEB', 'MAGNOLIE_HANDBUCH_WEB', 'MAGNOLIE_LINUX_SOURCE', 'MAGNOLIE_TEST_SOURCE_ROOT', 'MAGNOLIE_TEST_PWSH', 'DOTNET_HOST_PATH',
            'MAGNOLIE_OFFICIAL_RELEASE', 'MagnoliePhoneCameraHelperDirectory', 'MagnoliePhoneCameraRuntimeDirectory',
            'MagnoliePhoneCameraParentDirectory', 'MagnoliePhoneCameraSourceDirectory', 'MAGNOLIE_PHONE_VERIFY_RECEIPT',
            'MAGNOLIE_PHONE_VERIFY_PUBLISHER', 'MAGNOLIE_PHONE_VERIFY_TOOL', 'MAGNOLIE_PHONE_VERIFY_HOST',
            'MAGNOLIE_CONTRIBUTOR_HASH', 'MAGNOLIE_GRAPH_CLIENT_ID', 'MagnoliePhotoSync', 'MagnoliePhoneCamera',
            'MagnolieHandbookWeb', 'MagnoliePrivateMediaSettings',
            'MAGNOLIE_CORE_TESTS', 'MAGNOLIE_DOTNET', 'MAGNOLIE_WEB', 'MAGNOLIE_HISTORICAL_GUI_VECTORS',
            'MAGNOLIE_SOURCE_ARCHIVE_TEST', 'MAGNOLIE_RELEASE_BUILD_TEST') {
            $saved[$variable] = [Environment]::GetEnvironmentVariable($variable)
            # An empty configured Linux root must fail. Remove the key entirely.
            if ($null -ne $saved[$variable]) { Remove-Item -LiteralPath "Env:$variable" }
        }
        Push-Location -LiteralPath $standalone
        $pushed = $true
        # Reuse the actual native tools already running this source gate.
        # Child JS runtimes must not guess bare command names or private
        # temporary installations; restore the caller's values in finally.
        $dotnet = Get-Command dotnet -CommandType Application -ErrorAction Stop
        $env:DOTNET_HOST_PATH = $dotnet.Source
        $env:MAGNOLIE_TEST_PWSH = (Get-Process -Id $PID).Path
        $python = if ($env:MAGNOLIE_PYTHON) { Get-Command $env:MAGNOLIE_PYTHON -ErrorAction Stop } else { Get-Command python3 -ErrorAction SilentlyContinue }
        if (-not $python) { $python = Get-Command python -ErrorAction Stop }
        Invoke-NativeCommand (Get-Process -Id $PID).Path @('-NoProfile', '-NonInteractive', '-File', 'tests/source-build-context.ps1')
        Invoke-NativeCommand (Get-Process -Id $PID).Path @('-NoProfile', '-NonInteractive', '-File', 'tests/release-source-context.ps1')
        Invoke-NativeCommand (Get-Process -Id $PID).Path @('-NoProfile', '-NonInteractive', '-File', 'tests/standalone-web-catalogs.ps1')
        Invoke-NativeCommand (Get-Process -Id $PID).Path @('-NoProfile', '-NonInteractive', '-File', 'tests/standalone-timezones.ps1', '-Python', $python.Source)
        Initialize-StandaloneWebCatalogs $standalone $python.Source
        Invoke-NativeCommand $python.Source @('-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/test_windows_pot_source_coverage.py')
        Invoke-NativeCommand (Get-Process -Id $PID).Path @('-NoProfile', '-File', 'tests/release-packaging.ps1')
        # Core historical-restore tests execute the actual jsdom GUI fixture.
        # Install its locked dependencies before, not after, that native gate.
        Invoke-NativeCommand "bun" @("install", "--frozen-lockfile")
        Invoke-NativeCommand $dotnet.Source @("restore", "tests/CoreTests.csproj", "--locked-mode")
        Invoke-NativeCommand $dotnet.Source @("build", "tests/CoreTests.csproj", "-c", "Release", "--no-restore")
        $dll = Join-Path $standalone 'tests/bin/Release/net8.0/CoreTests.dll'
        if (-not (Test-Path -LiteralPath $dll -PathType Leaf)) { throw 'Standalone CoreTests.dll missing.' }
        $coreHash = (Get-FileHash -LiteralPath $dll -Algorithm SHA256).Hash
        $groups = @(
            'Notes actor current local restore source / actual GUI projection parity'
            'Notes actor historical source review / authenticated origin / no save'
            'Notes actor historical native prepare / closed data / exact writer payload'
            'Notes actor historical native confirm / exact SaveACK / terminal receipt'
            'Notes actor historical encrypted native file writer / exact receipt'
            'Notes actor historical uncertain file write / no replay or false receipt'
            'Notes actor actual Windows SaveAsync / historical native job / file receipt'
            'Actual Windows SaveAsync / ordinary encryption / epoch and id fence'
            'Actual historical SaveAsync with fractional drawing / private data preserved'
            'Actual historical SaveAsync preserves independently saved user edits'
            'Historical metadata-only script review / no save route'
            'Reminder / School holiday sources / native ICS / restart'
        )
        try {
            $env:MAGNOLIE_SOURCE_ARCHIVE_TEST = '1'
            Invoke-NativeCommand $dotnet.Source (@($dll, '--only') + $groups)
        } finally {
            $env:MAGNOLIE_SOURCE_ARCHIVE_TEST = $null
        }
        Invoke-NativeCommand $dotnet.Source @("restore", "MagnolieOrganizer.Windows.csproj", "--locked-mode")
        $programs = @(
            'handbook-smoke.js'
            'handbook-source-diagnostics.js'
            'handbook-protection.js'
            'handbook-windows-variants.js'
            'linux-live-parity.js'
            'background-sms-paths.js'
            'background-sms.js'
            'book-normalizer-roundtrip.js'
            'desktop-state-regressions.js'
            'recurrence-worker.js'
            'month-recurrence-stability.js'
            'update-waiting.js'
            'contact-sync-cleanup.js'
            'waste-import.js'
            'release-audit.js'
        )
        $env:MAGNOLIE_CORE_TESTS = $dll
        try {
            Invoke-NativeCommand "bun" (@("run", "test", "--only") + $programs)
        } finally {
            $env:MAGNOLIE_CORE_TESTS = $null
        }
        if ((Get-FileHash -LiteralPath $dll -Algorithm SHA256).Hash -cne $coreHash) {
            throw 'Standalone CoreTests.dll changed during testing.'
        }
        Invoke-NativeCommand $dotnet.Source @("build", "MagnolieOrganizer.Windows.csproj", "-c", "Release", "--no-restore")
        Write-Host "HOSTED TARGETED standalone groups=$($groups.Count) programs=$($programs.Count) coreSha256=$coreHash unbrandedBuild=passed"
    } finally {
        try {
            if ($pushed) { Pop-Location }
        } finally {
            Restore-SourceEnvironment $saved
        }
    }
}

function Assert-HostedSourceDigest([string] $Archive, [string] $Digest) {
    if ($Digest -cnotmatch '^[0-9A-F]{64}$' -or
        (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -cne $Digest) {
        throw 'Hosted source ZIP changed during the release transaction.'
    }
}

function New-DeterministicZip([string] $Source, [string] $Destination, [string] $Prefix = "") {
    Add-Type -AssemblyName System.IO.Compression
    $timestamp = [DateTimeOffset]::Parse("2020-01-01T00:00:00Z")
    $stream = [IO.File]::Open($Destination, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Create)
    try {
        $files = Get-ChildItem -LiteralPath $Source -Recurse -File -Force | Sort-Object { [IO.Path]::GetRelativePath($Source, $_.FullName).Replace('\', '/') }
        foreach ($file in $files) {
            $relative = [IO.Path]::GetRelativePath($Source, $file.FullName).Replace('\', '/')
            if ($file.Extension -ieq ".pdb") { continue }
            $name = if ($Prefix) { "$Prefix/$relative" } else { $relative }
            $entry = $zip.CreateEntry($name, [IO.Compression.CompressionLevel]::Optimal)
            $entry.LastWriteTime = $timestamp
            $entry.ExternalAttributes = 0x81A40000
            $input = [IO.File]::Open($file.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
            $output = $entry.Open()
            try { $input.CopyTo($output) } finally { $output.Dispose(); $input.Dispose() }
        }
    } finally { $zip.Dispose(); $stream.Dispose() }
}

function Assert-BinaryArchiveBuildConfig([string] $Archive, [string] $ExpectedHash) {
    Add-Type -AssemblyName System.IO.Compression
    $stream = [IO.File]::OpenRead($Archive)
    $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Read)
    try {
        $entries = @($zip.Entries | Where-Object { $_.FullName -ceq "build-config.json" })
        if ($entries.Count -ne 1) { throw "Binärarchiv enthält build-config.json nicht genau einmal." }
        $reader = [IO.StreamReader]::new($entries[0].Open(), [Text.Encoding]::ASCII, $false)
        try { $config = $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
        if ($config.contributorHash -cne $ExpectedHash) { throw "Binärarchiv enthält nicht das erwartete Contributor-Branding." }
    } finally { $zip.Dispose(); $stream.Dispose() }
}

function Assert-CurrentWebPayload([string] $Root, [string] $Publish) {
    $source = Join-Path $Root "app/web/anwendung.js"
    $published = Join-Path $Publish "web/anwendung.js"
    if (-not (Test-Path -LiteralPath $published -PathType Leaf)) {
        throw "Publizierte Weboberfläche fehlt: web/anwendung.js"
    }
    if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -cne
        (Get-FileHash -LiteralPath $published -Algorithm SHA256).Hash) {
        throw "Publizierte Weboberfläche entspricht nicht der aktuellen Quell-Webdatei."
    }
    $text = [IO.File]::ReadAllText($published)
    foreach ($marker in "oeffneSuche", "syncMetadaten", "nextcloud") {
        if ($text.IndexOf($marker, [StringComparison]::Ordinal) -lt 0) {
            throw "Publizierte Weboberfläche enthält den Pflichtmarker nicht: $marker"
        }
    }
}

function Enter-ReleaseLock([string] $Root) {
    $path = Join-Path $Root ".magnolie-windows-release.lock"
    return [IO.File]::Open($path, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
}

function Remove-StaleUnsignedInstallers([string] $Root) {
    Get-ChildItem -LiteralPath $Root -File -Force | Where-Object {
        $_.Name -match '(?i)^Magnolie-Organizer-Windows-\d+\.\d+\.\d+-Setup-x64-UNSIGNED\.exe$'
    } | Remove-Item -Force
}

function Install-StagedPath([string] $Staged, [string] $Live) {
    Install-StagedPaths @(,@($Staged, $Live))
}

function Install-StagedPaths([object[]] $Changes, [scriptblock] $Validate = $null) {
    foreach ($change in $Changes) {
        if (Test-Path -LiteralPath "$($change[1]).rollback") { throw "Rollback-Pfad ist belegt: $($change[1]).rollback" }
        if ($change[0] -and -not (Test-Path -LiteralPath $change[0])) { throw "Staging-Pfad fehlt: $($change[0])" }
    }
    $backedUp = [Collections.Generic.List[object]]::new()
    $installed = [Collections.Generic.List[object]]::new()
    $cleanupCopies = [Collections.Generic.List[object]]::new()
    $committed = $false
    try {
        foreach ($change in $Changes) {
            if (Test-Path -LiteralPath $change[1]) {
                Move-Item -LiteralPath $change[1] -Destination "$($change[1]).rollback"
                $backedUp.Add($change)
            }
        }
        foreach ($change in $Changes) {
            if (-not $change[0]) { continue }
            Move-Item -LiteralPath $change[0] -Destination $change[1]
            $installed.Add($change)
        }
        if ($Validate) { & $Validate }
        foreach ($change in $backedUp) {
            $copy = "$($change[1]).rollback-recovery-$([Guid]::NewGuid().ToString('N'))"
            Copy-Item -LiteralPath "$($change[1]).rollback" -Destination $copy -Recurse
            $cleanupCopies.Add(@($copy, $change))
        }
        # Cleanup may fail, but must never roll back after deleting a recovery copy.
        $committed = $true
        foreach ($change in $backedUp) {
            Remove-Item -LiteralPath "$($change[1]).rollback" -Recurse -Force
        }
        foreach ($copy in $cleanupCopies) { Remove-Item -LiteralPath $copy[0] -Recurse -Force }
    } catch {
        if ($committed) {
            throw "Publication committed; cleanup failed. Keep remaining rollback/recovery files: $($_.Exception.Message)"
        }
        for ($index = $installed.Count - 1; $index -ge 0; $index--) {
            $change = $installed[$index]
            if (Test-Path -LiteralPath $change[1]) { Remove-Item -LiteralPath $change[1] -Recurse -Force }
        }
        for ($index = $backedUp.Count - 1; $index -ge 0; $index--) {
            $change = $backedUp[$index]
            $saved = "$($change[1]).rollback"
            if (-not (Test-Path -LiteralPath $saved)) {
                $saved = @($cleanupCopies | Where-Object { $_[1][1] -ceq $change[1] } | Select-Object -Last 1)[0][0]
            }
            if ($saved -and (Test-Path -LiteralPath $saved)) { Move-Item -LiteralPath $saved -Destination $change[1] }
        }
        foreach ($copy in $cleanupCopies) { if (Test-Path -LiteralPath $copy[0]) { Remove-Item -LiteralPath $copy[0] -Recurse -Force } }
        throw
    }
}

function Assert-SourceArchive([string] $Archive, [string] $Root, [string] $Version) {
    if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) { throw "Quellarchiv fehlt: $Archive" }
    Add-Type -AssemblyName System.IO.Compression
    $expectedTop = "Magnolie-Organizer-Windows-$Version"
    $required = @(
        "Directory.Build.props",
        "LICENSE",
        "app/magnolie-organizer.ico",
        "app/web/kaffee-qr.mga",
        "app/symbole/48x48/magnolie-organizer.png",
        "app/symbole/64x64/magnolie-organizer.png",
        "app/symbole/128x128/magnolie-organizer.png",
        "app/symbole/256x256/magnolie-organizer.png",
        "contracts/kontakt-sync-contract.json",
        "contracts/cycle-forecast-vectors.json",
        "contracts/recurrence-integration.json",
        "contracts/recurrence-timezones.json",
        "tests/fixtures/recurrence-rfc-oracle.json",
        "tests/resources/personal-sync-contract.json",
        "tests/resources/telefon-control-contract.json",
        "tests/resources/linux-parity-contract.json",
        "tests/linux-parity-fixture.js",
        "tests/generate-linux-parity-fixture.js",
        "tests/mcp-notes-historical-source-fixture.js",
        "shared/magnolie-organizer/web/index.html",
        "shared/magnolie-organizer/web/anwendung.js",
        "shared/magnolie-organizer/web/zeichenblatt.js",
        "shared/magnolie-organizer/web/i18n.js",
        "shared/magnolie-organizer/web/country-flags.png",
        "shared/magnolie-organizer/web/country-flags-LICENSE.txt",
        "shared/magnolie-organizer/po/LINGUAS",
        "shared/magnolie-organizer/po/de.po",
        "shared/magnolie-organizer/po/tr.po",
        "shared/magnolie-organizer/werkzeuge/po_zu_js.py",
        "shared/magnolie-organizer/werkzeuge/magnolie_cycle.py",
        "shared/magnolie-handbuch/web/index.html",
        "shared/magnolie-handbuch/web/inhalt.js",
        "shared/magnolie-handbuch/web/i18n/en.js",
        "shared/magnolie-handbuch/web/kaffee-qr.mga",
        "shared/magnolie-handbuch/web/maik-walter.mga"
    )
    $stream = [IO.File]::OpenRead($Archive)
    $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Read)
    try {
        $files = @($zip.Entries | Where-Object { $_.Name })
        if (-not $files) { throw "Quellarchiv ist leer: $Archive" }
        $names = @($files | ForEach-Object { $_.FullName.Replace('\', '/') })
        if (@($names | Where-Object { -not $_.StartsWith("$expectedTop/", [StringComparison]::Ordinal) }).Count) {
            throw "Quellarchiv hat nicht ausschließlich den erwarteten Hauptordner $expectedTop."
        }
        if ($names | Group-Object | Where-Object { $_.Count -gt 1 }) { throw "Quellarchiv enthält doppelte Dateipfade." }
        if (@($names | Where-Object { Test-PrivateReleasePath $_ }).Count) { throw 'Private path in source archive.' }
        if ($files.Count -gt 10000 -or @($files | Where-Object Length -GT 134217728).Count -or
            ($files | Measure-Object Length -Sum).Sum -gt 1073741824) { throw 'Source archive exceeds validation limits.' }
        if (@($names | Where-Object { [IO.Path]::GetFileName($_) -ceq "build-config.json" }).Count) {
            throw "Quellarchiv enthält build-config.json."
        }
        $contributorHash = [Environment]::GetEnvironmentVariable("MAGNOLIE_CONTRIBUTOR_HASH")
        if ($contributorHash -match '^[0-9a-fA-F]{64}$') {
            foreach ($file in $files) {
                $entryStream = $file.Open()
                $memory = [IO.MemoryStream]::new()
                try { $entryStream.CopyTo($memory) } finally { $entryStream.Dispose() }
                $content = [Text.Encoding]::ASCII.GetString($memory.ToArray())
                $memory.Dispose()
                if ($content.IndexOf($contributorHash, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                    throw "Quellarchiv enthält den Contributor-Hash: $($file.FullName)"
                }
            }
        }
        $forbiddenDirectories = @(".git", "__pycache__", "Ausgabe", "bin", "handbook-windows-i18n", "handbuch", "node_modules", "obj")
        $forbiddenExtensions = @(".exe", ".dll", ".com", ".scr", ".sys", ".msi", ".msix", ".appx", ".appxbundle", ".msixbundle", ".pdb", ".pyc", ".zip", ".7z", ".rar", ".tar", ".gz", ".nupkg", ".sha256", ".iso", ".qcow2", ".vdi", ".vhd", ".vhdx", ".img", ".raw", ".ppm")
        $internalNotePattern = '(?i)(REVIEW|ENTWURF|OFFENE[-_ ]?PUNKTE|ANALYSE|PLAN|AUDIT).*\.md$'
        $generatedReleasePattern = '(?i)^(?:Magnolie-Organizer-Windows-.*-Setup-.*\.exe(?:\.build\.json)?|.*-x64\.zip|.*-Source\.zip|.*-PRUEFSUMMEN\.sha256)$'
        foreach ($file in $files) {
            $relative = $file.FullName.Replace('\', '/').Substring($expectedTop.Length + 1)
            $parts = $relative -split '/'
            $extension = [IO.Path]::GetExtension($file.Name)
            if ((Test-PrivateReleasePath $relative) -or ($parts -contains '..') -or
                ($parts -contains '.') -or $relative.StartsWith('/') -or $relative.Contains(':') -or
                (($file.ExternalAttributes -shr 16) -band 0xf000) -eq 0xa000 -or
                ($parts | Where-Object { $forbiddenDirectories -contains $_ }) -or
                ($parts | Where-Object { $_ -like '.release-staging-*' }) -or
                $file.Name -like "*~" -or
                ($file.Name -match $internalNotePattern -and
                    $relative -cnotin @('contracts/sms-plan-review-v1.md', 'contracts/media-recovery-preview.md')) -or
                $file.Name -imatch $generatedReleasePattern -or
                $file.Name -ieq ".magnolie-windows-release.lock" -or
                $forbiddenExtensions -contains $extension -or
                ($parts[0] -ieq "vm" -and $extension -ieq ".png")) {
                throw "Quellarchiv enthält erzeugte oder nicht quellgeeignete Datei: $relative"
            }
            $entryStream = $file.Open()
            try {
                $first = $entryStream.ReadByte()
                $second = $entryStream.ReadByte()
            } finally { $entryStream.Dispose() }
            if ($first -eq 0x4d -and $second -eq 0x5a) { throw "Quellarchiv enthält PE-Datei: $relative" }
            $reader = [IO.StreamReader]::new($file.Open(), [Text.Encoding]::ASCII)
            try { $content = $reader.ReadToEnd() } finally { $reader.Dispose() }
            if ($content -match '-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----\r?\n') { throw 'Private key material in source archive.' }
        }
        foreach ($relative in $required) {
            if (-not $zip.GetEntry("$expectedTop/$relative")) { throw "Quellarchiv-Pflichtdatei fehlt: $relative" }
        }
        foreach ($forbidden in "app/web/kaffee-qr.png", "shared/magnolie-handbuch/web/kaffee-qr.png", "shared/magnolie-handbuch/web/maik-walter.jpg") {
            if ($zip.GetEntry("$expectedTop/$forbidden")) { throw "Quellarchiv enthält Klartext-Personenasset: $forbidden" }
        }
        $currentFiles = @(Get-ReleaseArchiveSources $Root)
        $currentNames = @($currentFiles | ForEach-Object { "$expectedTop/$($_.Relative)" })
        if ($currentNames.Count -ne $names.Count -or (Compare-Object $currentNames $names -CaseSensitive)) {
            throw "Quellarchiv-Dateibestand entspricht nicht dem aktuellen Quellbaum."
        }
        foreach ($sourceFile in $currentFiles) {
            $relative = $sourceFile.Relative
            $entry = $zip.GetEntry("$expectedTop/$relative")
            $entryStream = $entry.Open()
            try { $entryHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($entryStream)) } finally { $entryStream.Dispose() }
            $sourceHash = (Get-FileHash -LiteralPath $sourceFile.Source -Algorithm SHA256).Hash
            if ($entryHash -cne $sourceHash) { throw "Quellarchiv ist nicht aktuell: $relative" }
        }
        $propsEntry = $zip.GetEntry("$expectedTop/Directory.Build.props")
        $reader = [IO.StreamReader]::new($propsEntry.Open(), [Text.Encoding]::UTF8, $true)
        try { [xml]$props = $reader.ReadToEnd() } finally { $reader.Dispose() }
        if ([string]$props.Project.PropertyGroup.Version -cne $Version) { throw "Quellarchiv-Version entspricht nicht $Version." }
    } finally { $zip.Dispose(); $stream.Dispose() }
}

function Write-ReleaseChecksums([string] $Root, [string] $Version, [string] $Destination, [object[]] $Artifacts) {
    $entries = foreach ($artifact in $Artifacts) {
        $source = [string]$artifact.Source
        $displayPath = [string]$artifact.DisplayPath
        if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Pflichtartefakt für Prüfsumme fehlt: $source" }
        if (-not $displayPath -or [IO.Path]::IsPathRooted($displayPath) -or $displayPath -match '[\\/:\r\n]' -or $displayPath -in @('.', '..')) {
            throw "Ungültiger relativer Prüfsummenpfad: $displayPath"
        }
        [pscustomobject]@{ Source = [IO.Path]::GetFullPath($source); DisplayPath = $displayPath.Replace('\', '/') }
    }
    if (@($entries | Group-Object DisplayPath | Where-Object Count -gt 1).Count) { throw "Doppelter Prüfsummenpfad." }
    $lines = foreach ($entry in $entries | Sort-Object DisplayPath) {
        "{0}  {1}" -f (Get-FileHash -LiteralPath $entry.Source -Algorithm SHA256).Hash.ToLowerInvariant(), $entry.DisplayPath
    }
    if (-not $lines) { throw "Keine Artefakte für die Prüfsummendatei." }
    [IO.File]::WriteAllText($Destination, (($lines -join "`n") + "`n"), [Text.UTF8Encoding]::new($false))
    foreach ($line in $lines) {
        $hash, $name = $line -split '  ', 2
        $path = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $Destination) $name))
        $entry = $entries | Where-Object DisplayPath -CEQ $name | Select-Object -First 1
        $comparison = if ([Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
        if (-not [string]::Equals($path, $entry.Source, $comparison)) { throw "Prüfsummenpfad zeigt nicht auf das Quellartefakt: $name" }
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -cne $hash) { throw "Prüfsummen-Selbsttest fehlgeschlagen: $name" }
    }
}

function Assert-BinaryPayloadFiles([string] $Publish) {
    foreach ($file in Get-ChildItem -LiteralPath $Publish -Recurse -File -Force) {
        $relative = [IO.Path]::GetRelativePath($Publish, $file.FullName).Replace('\', '/')
        if ((Test-PrivateReleasePath $relative) -or
            (($relative -split '/') | Where-Object { $_ -in @('tests', 'pruefungen', 'fixtures', 'contracts', '.git', 'node_modules') }) -or
            ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Non-product/private file in binary payload: $relative"
        }
    }
}

function Write-WindowsCandidateRecord([string] $Root, [string] $Directory, [string] $Version) {
    Assert-SourceArchive (Join-Path $Directory "Magnolie-Organizer-Windows-$Version-Source.zip") $Root $Version
    $artifacts = [ordered]@{}
    foreach ($suffix in 'Source.zip', 'x64.zip', 'Setup-x64.exe', 'Setup-x64.exe.build.json') {
        $name = "Magnolie-Organizer-Windows-$Version-$suffix"
        $path = Join-Path $Directory $name
        $artifacts[$name] = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    $record = [ordered]@{ schema = 'magnolie-windows-candidate-v1'; version = $Version; artifacts = $artifacts }
    $path = Join-Path $Directory "Magnolie-Organizer-Windows-$Version-provenance.json"
    [IO.File]::WriteAllText($path, ($record | ConvertTo-Json -Depth 5 -Compress) + "`n", [Text.UTF8Encoding]::new($false))
}

function Assert-WindowsCandidate([string] $Root, [string] $Directory, [string] $Version) {
    $record = Get-Content -LiteralPath (Join-Path $Directory "Magnolie-Organizer-Windows-$Version-provenance.json") -Raw | ConvertFrom-Json
    if ($record.schema -cne 'magnolie-windows-candidate-v1' -or $record.version -cne $Version -or
        @($record.artifacts.PSObject.Properties).Count -ne 4) { throw 'Invalid Windows candidate provenance.' }
    foreach ($suffix in 'Source.zip', 'x64.zip', 'Setup-x64.exe', 'Setup-x64.exe.build.json') {
        $name = "Magnolie-Organizer-Windows-$Version-$suffix"
        $expected = $record.artifacts.$name
        $path = Join-Path $Directory $name
        if ($expected -cnotmatch '^[0-9a-f]{64}$' -or
            (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -cne $expected) {
            throw "Windows candidate artifact changed: $name"
        }
    }
    Assert-SourceArchive (Join-Path $Directory "Magnolie-Organizer-Windows-$Version-Source.zip") $Root $Version
}
