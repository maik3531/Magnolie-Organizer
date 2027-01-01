"""Refs #786. Build an isolated XCTest target, without linking an Apple store."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
SUITE = MAC / "Tests/BetaCoreTests"
NATIVE = MAC / "Sources/MacBeta"
CASES = ("testLateSuccess", "testLateFailure", "testLostLocalReceipt")


def between(source, first, last):
    if source.count(first) != 1 or source.count(last) != 1:
        raise ValueError(f"Review probe boundaries: {first!r}, {last!r}")
    return source[source.index(first):source.index(last, source.index(first))]


def facade():
    source = (NATIVE / "SystemAccounts.swift").read_text()
    # Keep the actual continuation, timer, serial queue, worker, lock and writer.
    # Omit copy/read adapters and the private EventKit/Contacts store.
    head = between(source, "final class SystemAccounts {", "    private func perform<T>")
    writer = between(source, "    func applySync(operation: SystemAccountSync.Operation, source: SystemAccountSync.Source,\n                   context: CalendarTimeContext) async",
                     "/// Private queue-confined native objects")
    if ".asyncAfter(deadline: .now() + 20)" not in head or "SystemSourceReadControl(timeout: 20)" not in head:
        raise ValueError("Check the production deadline before running this test")
    return head + writer


def prepare(target):
    host = (NATIVE / "SystemAccountSyncHost.swift").read_text()
    # Existing manual grant, in-memory test keys, no keychain or interactive consent.
    run = between(host, "    func begin(request:", "\n}\n#endif")
    helpers = between(host, "    func automaticGrants(", "    private func confirmSynchronization(")
    (target / "DeadlineHost.swift").write_text(
        "import Foundation\nimport BetaCore\n@MainActor final class SystemAccountSyncHost {\n"
        "    let ledger: SystemAccountSyncLedger\n"
        "    init(ledger: SystemAccountSyncLedger) { self.ledger = ledger }\n"
        "    private func confirmSynchronization(_ source: SystemAccountSync.Source, count: Int,\n"
        "        excluded: Int, tr: (String) -> String) throws -> Bool {\n"
        '        throw BetaError("Unexpected consent request")\n    }\n' + helpers + run + "\n}\n")
    # Keep private fixture helpers in the same file. No production source edits.
    fixtures = (SUITE / "SystemAccountSyncTests.swift").read_text()
    keys = between((SUITE / "SystemAccountSyncLedgerTests.swift").read_text(),
                   "private final class SystemSyncMemoryKeys:", "final class SystemAccountSyncLedgerTests:")
    (target / "SystemAccountSyncTests.swift").write_text(
        fixtures + "\n" + keys + facade() + (HERE / "DeadlineTests.swift").read_text())


def main():
    with tempfile.TemporaryDirectory(prefix="magnolie-786-") as tmp:
        package = Path(tmp) / MAC.name
        target = package / "Tests/BetaCoreTests"
        target.mkdir(parents=True)
        prepare(target)
        if sys.argv[1:] == ["--check"]:
            subprocess.run(["swiftc", "-parse", *sorted(target.glob("*.swift"))], check=True)
            print("Probe assembled and parsed. No XCTest executed.")
            return
        if sys.platform != "darwin" or sys.argv[1:]:
            raise SystemExit("Run on macOS, or use --check to parse only")
        shutil.copytree(MAC / "Sources/BetaCore", package / "Sources/BetaCore")
        shutil.copytree(SUITE / "Fixtures", target / "Fixtures")
        shutil.copy2(SUITE / "CalendarTestContext.swift", target)
        (Path(tmp) / "port-adapters").symlink_to(MAC.parent / "port-adapters", target_is_directory=True)
        (package / "Package.swift").write_text("""// swift-tools-version: 5.9
import PackageDescription
let package = Package(name: "Deadline", platforms: [.macOS("12.7")], targets: [
    .target(name: "BetaCore", linkerSettings: [.linkedLibrary("sqlite3")]),
    .testTarget(name: "BetaCoreTests", dependencies: ["BetaCore"], resources: [.copy("Fixtures")])
])
""")
        result = subprocess.run(["swift", "test", "--jobs", "3", "--filter",
                                 "SystemAccountSyncTests"], cwd=package, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        print(result.stdout)
        result.check_returncode()
        for case in CASES:
            if len(re.findall(r"Test Case .*SystemAccountSyncTests[ .]" + case + r".*? passed ", result.stdout)) != 1:
                raise SystemExit(f"Missing unique XCTest pass for {case}")


if __name__ == "__main__":
    main()
