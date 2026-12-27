"""One bounded C# source/store fixture build; isolated output, cached packages only."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "magnolie-organizer-windows"
WORK = Path(tempfile.mkdtemp(prefix="asr02-host-", dir="/tmp/opencode"))
os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
# CoreCLR reserves virtual address space above its physical heap budget. Bound
# resident memory for the entire build process tree with the caller's cgroup.
cgroup = Path("/proc/self/cgroup").read_text().strip().split("::", 1)[1]
limit = (Path("/sys/fs/cgroup") / cgroup.lstrip("/") / "memory.max").read_text().strip()
assert limit != "max" and int(limit) <= 6 * 1024**3, "Run in systemd scope with MemoryMax=6G"

def section(source, first, after):
    if source.count(first) != 1 or source.count(after) != 1:
        raise ValueError(f"Changed native boundaries: {first} / {after}")
    start = source.index(first)
    return source[start:source.index(after, start + len(first))]


def method(source, name):
    # Stop at the next member, including partial declarations (media UI).
    starts = list(re.finditer(r"^    private [^\n(]+ " + re.escape(name) + r"\(", source, re.M))
    if len(starts) != 1:
        raise ValueError(f"Expected one native method: {name}")
    start = starts[0].start()
    end = re.search(r"^(?:    (?:private|internal|public|partial) |\})", source[start + 1:], re.M)
    if not end:
        raise ValueError(f"Missing method end: {name}")
    return source[start:start + 1 + end.start()]


bridge = (SRC / "BridgeDispatcher.cs").read_text()
background = (SRC / "BridgeDispatcher.Background.cs").read_text()
calendar = (SRC / "BridgeDispatcher.CalendarRepair.cs").read_text()
receive = (SRC / "BridgeDispatcher.Receive.cs").read_text()
# Same writer boundary as CoreTests. Include merge/value witnesses when present.
writer = section(bridge, "    private async Task SaveAsync(", "    private async Task UnlockAsync(")
save = method(bridge, "SaveAsync")
guard = ('            if (epoch.Length != 0 && Text(document.RootElement, "syncEpoch") != epoch)\n'
         '                throw new JsonException(T("The save request is invalid."));\n')
if not writer.startswith(save) or save.count(guard) != 1 or save.count('Task SaveAsync(') != 1:
    raise ValueError("Native SaveAsync or persisted epoch guard changed")
negative = save.replace(guard, '').replace('Task SaveAsync(', 'Task SaveBeforeAsync(')
methods = [writer, negative,
           section(bridge, "    private readonly ContactCleanupSnapshot contactCleanupSnapshot", "    private int failedUnlocks;"),
           section(bridge, "    private volatile bool passwordRestartRequired;", "    private Task SendPasswordRestartForInitAsync("),
           section(calendar, "    private bool calendarRepairOffered;", "    private async Task<bool> RecoverCalendarRepairBeforeOpenAsync("),
           section(receive, "    private readonly object receiveConfigurationGate", "    private static bool ReceiveId(")]
names = ["Text", "Integer", "Boolean", "SendPasswordRestartForRestoreAsync", "IsGuiRestore",
         "PreviewGesamtarchivAsync", "SendGesamtarchivPreviewAsync", "RestoreBackupAsync", "ImportGesamtarchivAsync",
         "RestoreSnapshotAsync", "RequireJsonObject", "SnapshotId", "CreateSnapshot", "CreateRestorePoint",
         "PrepareRestoredData", "CompleteRestoreRuntimeAsync", "CommitRestoredProfile", "SendRestoreResultAsync",
         "RefreshReminderData", "DeleteReminderData", "UpdateReminderRuntime"]
methods.extend(method(bridge, name) for name in names)
methods.extend(method(background, name) for name in ["FencePhoneRestoreAsync", "ReleaseRestoreFence",
               "RetryRestoreRepairAsync", "QueueBackground", "QueueNetworkCommand", "NetworkDeadline"])
host = Path(__file__).with_name("Host.cs.txt").read_text()
if host.count("/* METHODS */") != 1:
    raise ValueError("Changed ASR host insertion point")
(WORK / "Program.cs").write_text(host.replace("/* METHODS */", "\n".join(methods)))
project = ET.parse(SRC / "tests/CoreTests.csproj").getroot()
links = []
for node in project.findall("./ItemGroup/Compile"):
    name = node.get("Include", "")
    if not name or node.get("Condition"): continue
    path = (SRC / "tests" / name.replace("\\", "/")).resolve()
    # Only the configuration/owner portion is embedded above. The remaining
    # partial needs WinForms and live receive commands. Never link generated
    # CoreTests target outputs into this separate dispatcher.
    if path == SRC / "BridgeDispatcher.Receive.cs": continue
    if path.parent != SRC or not path.is_file():
        raise ValueError(f"Unexpected CoreTests source: {name}")
    links.append('<Compile Include="' + escape(str(path)) + '" />')
packages = "".join(ET.tostring(node, encoding="unicode") for node in project.findall(".//PackageReference"))
(WORK / "Host.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
    '<TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable>'
    '</PropertyGroup><ItemGroup>' + "".join(links) + packages + '</ItemGroup><ItemGroup><Content Include="' +
    escape(str(SRC / "app/native-i18n.json")) + '" Link="native-i18n.json" CopyToOutputDirectory="PreserveNewest" />'
    '</ItemGroup><Import Project="' + escape(str(SRC / "NormativeTimezones.targets")) + '" /></Project>')
(WORK / "NuGet.Config").write_text('<configuration><packageSources><clear /></packageSources></configuration>')
env = dict(os.environ, HOME=str(WORK), DOTNET_CLI_HOME=str(WORK), DOTNET_PROCESSOR_COUNT="2",
    DOTNET_GCHeapHardLimit="0x30000000", DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
    DOTNET_NOLOGO="1", DOTNET_GENERATE_ASPNET_CERTIFICATE="false", NUGET_PACKAGES=os.environ.get("NUGET_PACKAGES", str(Path.home() / ".nuget/packages")),
    XDG_CONFIG_HOME=str(WORK / "config"), XDG_DATA_HOME=str(WORK / "data"), XDG_CACHE_HOME=str(WORK / "cache"))
dotnet = os.environ.get("MAGNOLIE_DOTNET", "/tmp/opencode/fivefixnative/dotnet/dotnet")
print("Private fixture:", WORK, flush=True)
subprocess.run([dotnet, "build", str(WORK / "Host.csproj"), "--configfile", str(WORK / "NuGet.Config"),
    "-m:1", "-p:UseSharedCompilation=false", "-nodeReuse:false", "-v:q"], env=env, cwd=WORK, check=True, timeout=100)
subprocess.run([dotnet, str(WORK / "bin/Debug/net8.0/Host.dll"), str(WORK / "fixtures")],
    env=env, cwd=WORK, check=True, timeout=100)
