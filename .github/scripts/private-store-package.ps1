# Refs #113: build privately on Windows without accessing a user's desktop.
param([Parameter(Mandatory)][ValidateSet('fetch', 'tools', 'transport', 'pack', 'transfer')][string] $Action)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:STORE_SOURCE_COMMIT -cne '3482c12319f86caf56d229560e1d9af2d6b30c3b' -or
    $env:STORE_SOURCE_SHA256 -cne '2202aa19df4cb0a351db0976cba25f6142b8332014c7f8bf66dc8b8bfac0698f' -or
    $env:GITHUB_RUN_ID -notmatch '^\d+$' -or $env:GITHUB_RUN_ATTEMPT -notmatch '^\d+$') {
    throw 'Invalid private Store source or run identity.'
}

$stage = Join-Path $env:RUNNER_TEMP 'm2034s'
$source = Join-Path $stage 'source'
$proof = Join-Path $stage 'proof'
$pin = $env:STORE_SOURCE_COMMIT
$windows = Join-Path $source 'magnolie-organizer-windows'

function Invoke-Checked {
    param([string] $Program, [string[]] $Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with code $LASTEXITCODE." }
}

function Get-Registry {
    if ($env:PACKAGE_PROJECT -cne '78315791' -or !$env:PACKAGE_USER -or !$env:PACKAGE_TOKEN) {
        throw 'Missing private registry credentials.'
    }
    return "https://gitlab.com/api/v4/projects/$env:PACKAGE_PROJECT/packages/generic"
}

function Restore-StoreSource([string] $Directory) {
    $checkout = Join-Path $Directory 'source'
    $archive = Join-Path $stage 'source.git.tar'
    if ((Get-FileHash -LiteralPath $archive).Hash -ine $env:STORE_SOURCE_SHA256) {
        throw 'Private Store source archive digest mismatch.'
    }
    Invoke-Checked tar.exe @('-xf', $archive, '-C', $Directory)
    if ((Invoke-Checked git.exe @('-C', $checkout, 'rev-parse', 'HEAD')) -cne $pin -or
        (Invoke-Checked git.exe @('-C', $checkout, 'rev-list', '--all', '--count')) -cne '1' -or
        (Invoke-Checked git.exe @('-C', $checkout, 'remote', '-v'))) {
        throw 'Unexpected shallow Store source.'
    }
    Invoke-Checked git.exe @('-C', $checkout, 'config', 'core.autocrlf', 'false')
    Invoke-Checked git.exe @('-C', $checkout, 'config', 'core.filemode', 'false')
    Invoke-Checked git.exe @('-C', $checkout, 'config', 'core.ignorecase', 'true')
    $env:GIT_LFS_SKIP_SMUDGE = '1'
    Invoke-Checked git.exe @('-C', $checkout, 'read-tree', $pin)
    Invoke-Checked git.exe @('-C', $checkout, 'checkout-index', '--all')
    if (Invoke-Checked git.exe @('-C', $checkout, 'status', '--porcelain')) { throw 'Private Store checkout is not clean.' }
}

if ($Action -eq 'fetch') {
    $null = New-Item -ItemType Directory -Path $stage, $proof
    $archive = Join-Path $stage 'source.git.tar'
    Invoke-Checked curl.exe @('--silent', '--show-error', '--fail', '--location', '--proto', '=https',
        '--proto-redir', '=https', '--connect-timeout', '15', '--max-time', '240',
        '--max-filesize', '201326592', '--user', "${env:PACKAGE_USER}:$env:PACKAGE_TOKEN",
        '--output', $archive, "$(Get-Registry)/windows-store-source/$pin/source.git.tar")
    Restore-StoreSource $stage
    $verifiedLog = Join-Path $stage 'transport-tests-47511918597.log'
    Invoke-Checked curl.exe @('--silent', '--show-error', '--fail', '--location', '--proto', '=https',
        '--proto-redir', '=https', '--connect-timeout', '15', '--max-time', '60', '--max-filesize', '400000',
        '--user', "${env:PACKAGE_USER}:$env:PACKAGE_TOKEN", '--output', $verifiedLog,
        "$(Get-Registry)/windows-store-return/47511918597-1/store-build.log")
    if ((Get-FileHash -LiteralPath $verifiedLog).Hash -ine '15159f0a768cdf0452f43f9288d05f9369b75e6074efc5d381203e56dee1fd46') {
        throw 'Private Store test evidence digest mismatch.'
    }
    return
}

if ($Action -in 'tools', 'transport', 'pack') {
    $log = Join-Path $proof 'store-build.log'
    $venv = Join-Path $stage 'python'
    $env:MAGNOLIE_PYTHON = Join-Path $venv 'Scripts/python.exe'
    $kits = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits/10/bin'
    $sdk = Join-Path $kits '10.0.26100.0/x64/makeappx.exe'
    $transport = Join-Path $stage 'transport'
    $env:PATH = "$(Join-Path $env:ProgramFiles 'gettext-iconv/bin');$env:PATH"
    Write-Host "Store phase ${Action}: started."
    try {
        & {
            Write-Output "Store phase ${Action}: started at $([DateTime]::UtcNow.ToString('o'))."
            if ($Action -eq 'tools') {
                Write-Output 'Installing pinned gettext.'
                Invoke-Checked choco.exe @('install', 'gettext', '--version=0.26.0', '-y', '--no-progress', '--execution-timeout=480')
                $null = Get-Command msgfmt.exe, xgettext.exe -ErrorAction Stop
                Write-Output 'Creating isolated Python environment.'
                Invoke-Checked python.exe @('-m', 'venv', $venv)
                return
            }
            if ($Action -eq 'transport') {
                Invoke-Checked $env:MAGNOLIE_PYTHON @('-B', (Join-Path $source 'magnolie-handbuch/werkzeuge/kataloge_bauen.py'))
                $build = Join-Path $windows 'build/Build.ps1'
                $archiveBuilder = Join-Path $windows 'build/BuildSource.ps1'
                if ((Get-FileHash -LiteralPath $build).Hash -ine 'faf01ac877fb21b81a58cf2bdb884dbca94dd59738da94d6fac03b122913c832' -or
                    (Get-FileHash -LiteralPath $archiveBuilder).Hash -ine 'd92facdedda6d72f77d1bf6369a492d5e26195882208ae8c6dc2f2744ffedb41') {
                    throw 'Store build script differs from the verified test run.'
                }
                $verifiedLog = Join-Path $stage 'transport-tests-47511918597.log'
                if ((Get-FileHash -LiteralPath $verifiedLog).Hash -ine '15159f0a768cdf0452f43f9288d05f9369b75e6074efc5d381203e56dee1fd46') {
                    throw 'Missing verified Store test evidence.'
                }
                # Continue the exact hosted Build.ps1 at publish. Keep catalog
                # generation, locked project restore, and the payload audits.
                $text = [IO.File]::ReadAllText($build).Replace("`r`n", "`n")
                $testStart = $text.IndexOf('        Invoke-NativeCommand (Get-Process -Id $PID).Path', [StringComparison]::Ordinal)
                $publish = $text.IndexOf('        $publishArguments = @("publish"', [StringComparison]::Ordinal)
                if ($testStart -lt 0 -or $publish -le $testStart -or
                    !$text.Substring($testStart, $publish - $testStart).Contains('Invoke-NativeCommand "bun" @("run", "test")')) {
                    throw 'Store continuation cannot identify the previously passed test stage.'
                }
                $quotedRoot = (Split-Path -Parent $build).Replace("'", "''")
                $rootBinding = "`$PSScriptRoot = '$quotedRoot'`n" + '$ErrorActionPreference = "Stop"'
                $archiveText = [IO.File]::ReadAllText($archiveBuilder).Replace("`r`n", "`n")
                $archiveTests = $archiveText.IndexOf('    $extract = Join-Path $work "standalone"', [StringComparison]::Ordinal)
                $archiveReady = $archiveText.IndexOf('    if ($Destination) { Move-Item', [StringComparison]::Ordinal)
                if ($archiveTests -lt 0 -or $archiveReady -le $archiveTests -or
                    !$archiveText.Substring($archiveTests, $archiveReady - $archiveTests).Contains('Invoke-NativeCommand "bun" @("run", "test")')) {
                    throw 'Store continuation cannot identify the previously passed source archive tests.'
                }
                $continuedArchive = $archiveText.Substring(0, $archiveTests) + $archiveText.Substring($archiveReady)
                $verifiedSourceBuilder = Join-Path $stage 'Continue-StoreSource.ps1'
                [IO.File]::WriteAllText($verifiedSourceBuilder,
                    $continuedArchive.Replace('$ErrorActionPreference = "Stop"', $rootBinding))
                $restore = '        Invoke-NativeCommand "dotnet" @("restore", "MagnolieOrganizer.Windows.csproj", "--locked-mode")'
                $continued = $text.Substring(0, $testStart) + $restore + "`n" + $text.Substring($publish)
                $continued = $continued.Replace('$ErrorActionPreference = "Stop"', $rootBinding).
                    Replace('(Join-Path $PSScriptRoot "BuildSource.ps1")', '$verifiedSourceBuilder')
                $entry = Join-Path $stage 'Continue-StoreTransport.ps1'
                [IO.File]::WriteAllText($entry, $continued)
                Write-Output 'Reusing the verified transport tests from run 47511918597 for the identical source archive.'
                & $entry -HostedTransport -Destination $transport
                Move-Item -LiteralPath (Join-Path $transport 'Magnolie-Organizer-Windows-2.0.34-x64.zip') -Destination $proof
                return
            }
            $tool = Get-Item -LiteralPath $sdk
            if ($tool.VersionInfo.FileVersion -notlike '10.0.26100.*' -or
                (Get-AuthenticodeSignature -LiteralPath $sdk).Status -ne 'Valid') {
                throw 'Expected Microsoft-signed Windows SDK 10.0.26100 MakeAppx.'
            }
            $zip = Join-Path $proof 'Magnolie-Organizer-Windows-2.0.34-x64.zip'
            $hash = (Get-FileHash -LiteralPath $zip).Hash.ToLowerInvariant()
            $output = Join-Path $stage 'output'
            # The transport build regenerates tracked catalogs in its checkout.
            # Pack without weakening Pack-Store.ps1's clean-source requirement.
            $packStage = Join-Path $stage 'pack'
            $null = New-Item -ItemType Directory -Path $packStage
            Restore-StoreSource $packStage
            & (Join-Path $packStage 'source/magnolie-organizer-windows/store/Pack-Store.ps1') `
                -TransportZip $zip -TransportSha256 $hash -SourceCommit $pin `
                -LogoDirectory (Join-Path $packStage 'logos') -MakeAppx $sdk -Destination $output
            $receipt = Get-Content -LiteralPath (Join-Path $output 'msix-preflight.json') -Raw | ConvertFrom-Json
            $package = Get-Item -LiteralPath (Join-Path $output 'Magnolie-Organizer-Microsoft-Store-2.0.34-x64.msix')
            if ($receipt.sourceCommit -cne $pin -or $receipt.nativeAcceptance -or $receipt.storeSigned -or
                $receipt.package -cne $package.Name -or $receipt.packageBytes -ne $package.Length -or
                $receipt.transportSha256 -cne $hash -or
                $receipt.packageSha256 -ine (Get-FileHash -LiteralPath $package.FullName).Hash) {
                throw 'Store package receipt does not match the candidate.'
            }
            Copy-Item -LiteralPath $package.FullName, (Join-Path $output 'msix-preflight.json') -Destination $proof
        } *>> $log
    } catch {
        $_ | Out-String | Add-Content -LiteralPath $log
        throw "Store phase ${Action} failed; see returned private build log."
    }
    Write-Host "Store phase ${Action}: completed."
    return
}

if (Test-Path -LiteralPath $proof -PathType Container) {
    $returnUrl = "$(Get-Registry)/windows-store-return/$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"
    foreach ($name in 'store-build.log', 'msix-preflight.json', 'Magnolie-Organizer-Microsoft-Store-2.0.34-x64.msix',
        'Magnolie-Organizer-Windows-2.0.34-x64.zip') {
        $file = Join-Path $proof $name
        if (Test-Path -LiteralPath $file -PathType Leaf) {
            Invoke-Checked curl.exe @('--silent', '--show-error', '--fail', '--proto', '=https',
                '--connect-timeout', '15', '--max-time', '300', '--user', "${env:PACKAGE_USER}:$env:PACKAGE_TOKEN",
                '--upload-file', $file, "$returnUrl/$name")
        }
    }
}
