"""CI only. Real .NET wrapper and pipes, synthetic metrics + console children, no packages."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from acceptance import Blocked, check, finished, lines, observe, parse, save, validate_gui

probe, evidence = map(Path, sys.argv[1:])
source = Path(__file__).resolve().parents[1] / 'gui-preflight'


def measure(root, label, wrapper, expected=None):
    folder = root / label
    report = folder / 'gui.json'
    argv = [wrapper, '--report', report]
    if expected is not None:
        argv += ['--run', sys.executable, '-c',
                 f"import sys; print('child-out'); print('child-err',file=sys.stderr); sys.exit({expected})"]
    record = observe(folder, argv, root, env=dict(os.environ, MAGNOLIE_GUI_TRACE=str(folder/'trace.txt')),
                     timeout=45, drain=5)
    doc = parse(report.read_bytes())
    trace = [s.partition(' ')[2] for s in lines(folder, 'trace.txt')]
    summary = dict(label=label, status=doc['status'], child=doc['childExitCode'],
                   outer=record['outerExit'], stdout=record['stdout'], stderr=record['stderr'],
                   trace=trace, guiAcceptance='not-assessed')
    save(evidence / (label + '.json'), summary)
    print(json.dumps(summary), flush=True)
    check(finished(record), 'Incomplete process or pipe')
    if expected is None:
        try:
            validate_gui(folder, record, False, {})
        except Blocked:
            check(doc['status'] == 'BLOCKED' and record['outerExit'] == 2, 'Unexpected block')
        return
    check(doc['phase'] == 'test-completed' and doc['status'] == 'READY' and doc['childStarted']
          and doc['childExitCode'] == doc['exitCode'] == record['outerExit'] == expected,
          'Exit or status mismatch')
    check('child-out' in lines(folder) and 'child-err' in lines(folder, 'stderr'), 'Inherited streams')
    check(parse(lines(folder)[-1].removeprefix('MAGNOLIE_GUI_PREFLIGHT ')) == doc, 'Final JSON')
    check(trace[-8:] == [f'child-exit={expected}', 'child-disposed', 'test-completed:report-flush-start',
          'test-completed:report-flushed', 'test-completed:stdout-flush-start',
          'test-completed:stdout-flushed', 'report-disposed', 'command-returned'], 'Lifecycle')


with tempfile.TemporaryDirectory(prefix='Magnolie 113 ') as path:
    root = Path(path)
    measure(root, 'actual-desktop', probe)
    # Isolated temporary project. Only replace desktop measurement, never modify the real probe.
    for name in ('Program.cs', 'GuiPreflightCommand.cs', 'GuiPreflightPolicy.cs'):
        shutil.copyfile(source / name, root / name)
    (root / 'Boundary.csproj').write_text("""<Project Sdk="Microsoft.NET.Sdk">
      <PropertyGroup><TargetFramework>net8.0</TargetFramework><OutputType>Exe</OutputType>
      <Nullable>enable</Nullable><ImplicitUsings>enable</ImplicitUsings>
      <TreatWarningsAsErrors>true</TreatWarningsAsErrors></PropertyGroup></Project>""")
    (root / 'Fixture.cs').write_text("""namespace MagnolieOrganizer.Windows.GuiPreflight;
internal static class WindowsDesktopProbe
{
    internal static DesktopSnapshot Capture() => new()
    {
        UserInteractive = true, WinFormsUserInteractive = true, SessionId = 1,
        Window = new WindowMeasurement {
            ClientBeforeHandle = new(1440,890), ClientAfterHandle = new(1440,890),
            OuterAfterHandle = new(1456,929), MaxWindowTrackSize = new(1940,1100),
            MonitorBounds = new(0,0,1920,1080), WorkingArea = new(0,0,1920,1040),
            Monitor = "synthetic", HighDpiMode = "PerMonitorV2", DeviceDpi = 96, HandleCreated = true }
    };
}""")
    subprocess.run(['dotnet', 'build', 'Boundary.csproj', '-c', 'Release'], cwd=root, check=True)
    for code in (0, 2, 17):
        measure(root, 'synthetic-desktop-' + str(code), root / 'bin/Release/net8.0/Boundary.exe', code)
print('CI-113: native desktop measured, 3/3 console boundaries passed. No package acceptance.')
