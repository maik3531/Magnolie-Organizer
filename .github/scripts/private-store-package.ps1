# Refs #113: build privately on Windows without accessing a user's desktop.
param([Parameter(Mandatory)][ValidateSet('fetch', 'tools', 'transport', 'pack', 'transfer')][string] $Action)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:STORE_SOURCE_COMMIT -cne '3482c12319f86caf56d229560e1d9af2d6b30c3b' -or
    $env:STORE_SOURCE_SHA256 -cnotmatch '^[0-9a-f]{64}$' -or
    $env:GITHUB_RUN_ID -notmatch '^\d+$' -or $env:GITHUB_RUN_ATTEMPT -notmatch '^\d+$') {
    throw 'Invalid private Store source or run identity.'
}

$stage = Join-Path $env:RUNNER_TEMP 'm2034s'
$source = Join-Path $stage 'source'
$logos = Join-Path $stage 'logos'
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

if ($Action -eq 'fetch') {
    $null = New-Item -ItemType Directory -Path $stage, $proof
    $archive = Join-Path $stage 'source.git.tar'
    Invoke-Checked curl.exe @('--silent', '--show-error', '--fail', '--location', '--proto', '=https',
        '--proto-redir', '=https', '--connect-timeout', '15', '--max-time', '240',
        '--max-filesize', '201326592', '--user', "${env:PACKAGE_USER}:$env:PACKAGE_TOKEN",
        '--output', $archive, "$(Get-Registry)/windows-store-source/$pin/source.git.tar")
    if ((Get-FileHash -LiteralPath $archive).Hash -ine $env:STORE_SOURCE_SHA256) {
        throw 'Private Store source archive digest mismatch.'
    }
    Invoke-Checked tar.exe @('-xf', $archive, '-C', $stage)
    if ((Invoke-Checked git.exe @('-C', $source, 'rev-parse', 'HEAD')) -cne $pin -or
        (Invoke-Checked git.exe @('-C', $source, 'rev-list', '--all', '--count')) -cne '1' -or
        (Invoke-Checked git.exe @('-C', $source, 'remote', '-v'))) {
        throw 'Unexpected shallow Store source.'
    }
    Invoke-Checked git.exe @('-C', $source, 'config', 'core.autocrlf', 'false')
    Invoke-Checked git.exe @('-C', $source, 'config', 'core.filemode', 'false')
    Invoke-Checked git.exe @('-C', $source, 'config', 'core.ignorecase', 'true')
    $env:GIT_LFS_SKIP_SMUDGE = '1'
    Invoke-Checked git.exe @('-C', $source, 'read-tree', $pin)
    Invoke-Checked git.exe @('-C', $source, 'checkout-index', '--all')
    if (Invoke-Checked git.exe @('-C', $source, 'status', '--porcelain')) { throw 'Private Store checkout is not clean.' }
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
                Invoke-Checked $env:MAGNOLIE_PYTHON @('-m', 'pip', 'install', '--disable-pip-version-check', 'pytest==8.3.5')
                return
            }
            if ($Action -eq 'transport') {
                Invoke-Checked $env:MAGNOLIE_PYTHON @('-B', (Join-Path $source 'magnolie-handbuch/werkzeuge/kataloge_bauen.py'))
                Write-Output 'Building hosted Store transport.'
                & (Join-Path $windows 'build/Build.ps1') -HostedTransport -Destination $transport
                return
            }
            $tool = Get-Item -LiteralPath $sdk
            if ($tool.VersionInfo.FileVersion -notlike '10.0.26100.*' -or
                (Get-AuthenticodeSignature -LiteralPath $sdk).Status -ne 'Valid') {
                throw 'Expected Microsoft-signed Windows SDK 10.0.26100 MakeAppx.'
            }
            $zip = Join-Path $transport 'Magnolie-Organizer-Windows-2.0.34-x64.zip'
            $hash = (Get-FileHash -LiteralPath $zip).Hash.ToLowerInvariant()
            $output = Join-Path $stage 'output'
            & (Join-Path $windows 'store/Pack-Store.ps1') -TransportZip $zip -TransportSha256 $hash `
                -SourceCommit $pin -LogoDirectory $logos -MakeAppx $sdk -Destination $output
            $receipt = Get-Content -LiteralPath (Join-Path $output 'msix-preflight.json') -Raw | ConvertFrom-Json
            $package = Get-Item -LiteralPath (Join-Path $output 'Magnolie-Organizer-Microsoft-Store-2.0.34-x64.msix')
            if ($receipt.sourceCommit -cne $pin -or $receipt.nativeAcceptance -or $receipt.storeSigned -or
                $receipt.package -cne $package.Name -or $receipt.packageBytes -ne $package.Length -or
                $receipt.transportSha256 -cne $hash -or
                $receipt.packageSha256 -ine (Get-FileHash -LiteralPath $package.FullName).Hash) {
                throw 'Store package receipt does not match the candidate.'
            }
            Copy-Item -LiteralPath $package.FullName, (Join-Path $output 'msix-preflight.json') -Destination $proof
            Move-Item -LiteralPath $zip -Destination $proof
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
