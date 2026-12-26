"""Generate a test-only variant of the existing actual-app smoke driver.
Seed it with the native restore's exact disk bytes; keep launch/quit/lease checks.
"""
from pathlib import Path
import sys
source = Path(sys.argv[1]).read_text()
def replace(old, new):
    global source
    assert source.count(old) == 1, old[:100]
    source = source.replace(old, new)

replace("var profileURL: URL?", "var profileURL: URL?\nvar seedEpoch: String?")
replace('try require(CommandLine.arguments.count == 3, "Usage: smoke_app.swift BUNDLE.app PROOF_DIRECTORY")',
        'try require(CommandLine.arguments.count == 4, "Usage: seeded-smoke.swift BUNDLE.app PROOF_DIRECTORY RESTORED_SEED")')
start = source.index('          let notes = root["notizen"]')
end = source.index('          root["einstellungen"]', start)
replace(source[start:end], '''          let future = root["futureRoot"] as? [String: Any],
          let unicode = future["unicode"] as? String,
          unicode.utf8.elementsEqual((String(repeating: "😀", count: 65537) + "ä東京<&e\\u{0301}").utf8),
          let epoch = root["syncEpoch"] as? String, epoch == seedEpoch,
          root["notizen"] is [Any],
''')
replace("Real startup/save did not produce the normalized fresh profile and welcome note",
        "Real startup/save did not preserve the restored Unicode and epoch")
replace('    profileURL = file\n    saveObservations("bundle-smoke-observations.json")',
        '''    profileURL = file
    let seed = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[3]))
    guard let seedRoot = try JSONSerialization.jsonObject(with: seed) as? [String: Any],
          let epoch = seedRoot["syncEpoch"] as? String, UUID(uuidString: epoch) != nil else {
        throw SmokeError("Native restored seed lacks an epoch")
    }
    seedEpoch = epoch
    try fm.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    try seed.write(to: file, options: .withoutOverwriting)
    try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    let seedFileNumber = (try fm.attributesOfItem(atPath: file.path)[.systemFileNumber] as? NSNumber)?.uint64Value
    try require(seedFileNumber != nil, "Cannot identify restored seed")
    _ = try profile(file)
    saveObservations("bundle-smoke-observations.json")''')
replace('try require(initialFileNumber != nil, "Cannot identify first saved profile file")',
        'try require(initialFileNumber != nil && initialFileNumber != seedFileNumber, "First real Host did not atomically save restored profile")')
replace('"freshNormalizedProfileSaved": true', '"restoredProfileSavedByActualHost": true')
replace('Real bundled Host/resources, fresh local init, normal save-before-quit, reopen; no editor, permissions, accessibility or full feature acceptance.',
        'Real bundled Host/resources, native-restored synthetic profile, normal save-before-quit acknowledged on both launches; Unicode and epoch preserved. No interactive picker.')
Path(sys.argv[2]).write_text(source)
