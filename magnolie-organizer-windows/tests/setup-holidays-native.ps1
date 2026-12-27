param([Parameter(Mandatory=$true)][string] $TemporaryRoot,
      [Parameter(Mandatory=$true)][string] $WindowsDesktopReferences)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
[void][IO.Directory]::CreateDirectory($TemporaryRoot)
$files = @('FirstRunSetupState.cs', 'OfficialHolidayCatalogData.Generated.cs', 'WindowsPaths.cs', 'AtomicStore.cs', 'NativeLocalization.cs',
           'tests/FirstRunSetupTests.cs', 'tests/TestRunner.cs', 'tests/setup-holidays-native.cs.txt') |
    ForEach-Object { Join-Path $root $_ }
# PowerShell's bundled Roslyn/.NET compiles the canonical C# without SDK downloads.
Add-Type -Path (Join-Path $PSHOME 'Microsoft.CodeAnalysis.dll')
Add-Type -Path (Join-Path $PSHOME 'Microsoft.CodeAnalysis.CSharp.dll')
function Compile($sources, $references, $output, $extraSource = '') {
    $parse = [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default.WithLanguageVersion(
        [Microsoft.CodeAnalysis.CSharp.LanguageVersion]::Preview)
    $trees = [Microsoft.CodeAnalysis.SyntaxTree[]] @($sources | ForEach-Object {
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($_), $parse, $_)
    })
    if ($extraSource) { $trees += [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($extraSource, $parse) }
    $metadata = [Microsoft.CodeAnalysis.MetadataReference[]] @($references | ForEach-Object {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile($_)
    })
    $options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
        [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary).WithNullableContextOptions(
        [Microsoft.CodeAnalysis.NullableContextOptions]::Enable)
    $compilation = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create(
        ('SetupHolidayProbe' + [Guid]::NewGuid().ToString('N')), [Microsoft.CodeAnalysis.SyntaxTree[]]$trees, $metadata, $options)
    $stream = [IO.MemoryStream]::new()
    $result = $compilation.Emit($stream)
    if (-not $result.Success) {
        $errors = @($result.Diagnostics | Where-Object {
            $_.Severity -eq [Microsoft.CodeAnalysis.DiagnosticSeverity]::Error
        })
        throw ($errors -join "`n")
    }
    $bytes = $stream.ToArray()
    if ($output) { [IO.File]::WriteAllBytes($output, $bytes) }
    else { return [Reflection.Assembly]::Load($bytes) }
}
$refs = @(Get-ChildItem (Join-Path $PSHOME 'ref') -Filter '*.dll' | ForEach-Object FullName)
$coreRefs = $refs
$refs = @($refs | Where-Object { [IO.Path]::GetFileName($_) -notin @('System.Drawing.dll', 'System.Drawing.Primitives.dll') })
$refs += @(Get-ChildItem $WindowsDesktopReferences -Filter '*.dll' | Where-Object {
    $_.Name -in @('System.Windows.Forms.dll', 'System.Windows.Forms.Primitives.dll', 'System.Drawing.Common.dll', 'Accessibility.dll')
} | ForEach-Object FullName)
$refs += Join-Path $PSHOME 'ref/System.Drawing.Primitives.dll'
$formFiles = $files + @('FirstRunSetupForm.cs', 'FirstRunSetupUiSelfTest.cs', 'LibreOfficeUserData.cs',
    'tests/setup-holidays-form-stubs.cs.txt' | ForEach-Object { Join-Path $root $_ })
# The welcome page uses these real product methods. Keep their implementation
# verbatim without pulling unrelated network/device services into this host.
$zonePath = Join-Path $root 'TimeZoneManagement.cs'
$zoneBytes = [IO.File]::ReadAllBytes($zonePath)
$zoneText = [Text.Encoding]::UTF8.GetString($zoneBytes)
$zoneParse = [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default.WithLanguageVersion(
    [Microsoft.CodeAnalysis.CSharp.LanguageVersion]::Preview)
$zoneTree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($zoneText, $zoneParse, $zonePath)
if (@($zoneTree.GetDiagnostics() | Where-Object {
    $_.Severity -eq [Microsoft.CodeAnalysis.DiagnosticSeverity]::Error
}).Count -ne 0) { throw 'Actual TimeZoneManagement source has syntax errors.' }
$zoneClasses = @($zoneTree.GetRoot().DescendantNodes() | Where-Object {
    $_.GetType().Name -eq 'ClassDeclarationSyntax' -and $_.Identifier.ValueText -ceq 'TimeZoneManagement'
})
if ($zoneClasses.Count -ne 1 -or
    $zoneClasses[0].Parent.GetType().Name -ne 'FileScopedNamespaceDeclarationSyntax' -or
    $zoneClasses[0].Parent.Name.ToString() -cne 'MagnolieOrganizer.Windows') {
    throw 'Actual TimeZoneManagement source boundary changed.'
}
$zoneMethods = @($zoneClasses[0].Members | Where-Object {
    $_.GetType().Name -eq 'MethodDeclarationSyntax' -and
    $_.Identifier.ValueText -cin @('ZoneId', 'SystemZone')
})
$zoneNames = @($zoneMethods | ForEach-Object { $_.Identifier.ValueText } | Sort-Object)
if ($zoneMethods.Count -ne 2 -or ($zoneNames -join ',') -cne 'SystemZone,ZoneId') {
    throw 'Actual setup time-zone methods changed; update the scoped compiler.'
}
function SourceSha256([byte[]] $bytes) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
}
$zoneMethodBindings = @($zoneMethods | ForEach-Object {
    $text = $_.ToFullString()
    if ($zoneText.Substring($_.FullSpan.Start, $_.FullSpan.Length) -cne $text) {
        throw 'Time-zone extraction did not preserve the actual method text.'
    }
    [ordered]@{
        name = $_.Identifier.ValueText
        sourceStart = $_.FullSpan.Start
        sourceLength = $_.FullSpan.Length
        sha256 = SourceSha256 ([Text.Encoding]::UTF8.GetBytes($text))
    }
})
$zoneSource = 'using System.Text.RegularExpressions; namespace MagnolieOrganizer.Windows; ' +
    'internal static class TimeZoneManagement {' +
    (($zoneMethods | ForEach-Object ToFullString) -join "`n") + '}'
$zoneSourcePath = Join-Path $TemporaryRoot 'setup-timezone-source.cs'
[IO.File]::WriteAllText($zoneSourcePath, $zoneSource, [Text.UTF8Encoding]::new($false))
$zoneBinding = [ordered]@{
    source = 'magnolie-organizer-windows/TimeZoneManagement.cs'
    sourceSHA256 = SourceSha256 $zoneBytes
    extractedSource = 'setup-timezone-source.cs'
    extractedSHA256 = SourceSha256 ([IO.File]::ReadAllBytes($zoneSourcePath))
    methods = $zoneMethodBindings
    powerShellVersion = $PSVersionTable.PSVersion.ToString()
    coreRuntime = [Runtime.InteropServices.RuntimeInformation]::FrameworkDescription
    roslynVersion = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree].Assembly.GetName().Version.ToString()
    scope = 'Verbatim product methods for WinForms compilation; no GUI or device execution.'
}
if ((SourceSha256 ([IO.File]::ReadAllBytes($zonePath))) -cne $zoneBinding.sourceSHA256) {
    throw 'Actual TimeZoneManagement source changed during extraction.'
}
[IO.File]::WriteAllText((Join-Path $TemporaryRoot 'setup-timezone-source-bindings.json'),
    ($zoneBinding | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
# Both host state/normalizer and form use the same verbatim product zone validator.
$files += $zoneSourcePath
$assembly = Compile $files $coreRefs $null
[void]$assembly.GetType('MagnolieOrganizer.Windows.SetupHolidayProbe').GetMethod('Run').Invoke(
    $null, [object[]]@([string]$TemporaryRoot, [string][IO.Path]::Combine($root, 'app')))
Compile ($formFiles + $zoneSourcePath) $refs (Join-Path $TemporaryRoot 'setup-form-compile-only.dll')
Write-Output 'Canonical WinForms setup and native GUI assertions compiled against Windows reference assemblies. GUI execution pending Windows.'
$tree = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $root 'BridgeDispatcher.cs')))
$members = @($tree.GetRoot().DescendantNodes() | Where-Object {
    ($_.GetType().Name -eq 'MethodDeclarationSyntax' -and $_.Identifier.ValueText -in @(
        'FetchHolidaysAsync', 'AddHolidayEntriesAsync', 'PropertyText', 'Text', 'Boolean')) -or
    ($_.GetType().Name -eq 'RecordDeclarationSyntax' -and $_.Identifier.ValueText -eq 'HolidayRegion') -or
    ($_.GetType().Name -eq 'FieldDeclarationSyntax' -and $_.Declaration.Variables[0].Identifier.ValueText -eq 'HolidayDownloadMaxBytes')
})
if ($members.Count -ne 7) { throw 'Actual provider members changed; update the scoped compiler.' }
$source = 'namespace MagnolieOrganizer.Windows; public sealed partial class SetupHolidayProviderProbe {' +
    (($members | ForEach-Object ToFullString) -join "`n") + '}'
$providerFiles = @('OpenHolidayData.cs', 'OfficialHolidayCatalog.cs',
    'tests/setup-holidays-provider.cs.txt') | ForEach-Object { Join-Path $root $_ }
$provider = Compile ($files + $providerFiles) $coreRefs $null $source
$task = $provider.GetType('MagnolieOrganizer.Windows.SetupHolidayProviderProbe').GetMethod('Run').Invoke($null, $null)
[void]$task.GetAwaiter().GetResult()
