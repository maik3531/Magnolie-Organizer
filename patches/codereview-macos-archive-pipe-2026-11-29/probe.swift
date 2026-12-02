import Foundation
struct BetaError: LocalizedError { let message: String; init(_ message: String) { self.message = message }; var errorDescription: String? { message } }
@main struct Probe {
    static func main() throws {
        let python = URL(fileURLWithPath: CommandLine.arguments[1]), cwd = URL(fileURLWithPath: "/tmp")
        let header = Data("header\n".utf8), payload = Data(repeating: 65, count: 2*1024*1024)
        var passed = 0
        func check(_ name: String, _ script: String, expect: String?, error expectedError: String? = nil, limit: Double = 2) throws {
            let start = Date()
            do {
                let data = try ArchiveImportPipe.run(executable: python, arguments: ["-I", "-S", "-B", "-c", script], environment: ["PATH":"/usr/bin:/bin"], directory: cwd, header: header, payload: payload, timeout: limit)
                guard let expect, String(data: data, encoding: .utf8) == expect else { throw NSError(domain: "unexpected success", code: 1) }
            } catch let error as BetaError {
                guard expect == nil, error.localizedDescription == expectedError, !error.localizedDescription.contains("SECRET") else { throw error }
            }
            if limit < 1 { guard Date().timeIntervalSince(start) >= limit - 0.05 else { throw NSError(domain: "premature timeout", code: 3) } }
            guard Date().timeIntervalSince(start) < limit + 1.8 else { throw NSError(domain: "deadline exceeded", code: 2) }
            passed += 1; print("PASS \(name)")
        }
        try check("complete byte stream", "import sys; b=sys.stdin.buffer.read(); assert b==b'header\\n'+b'A'*2097152; print('ok')", expect: "ok\n")
        try check("concurrent stdout/stderr before input", "import sys; sys.stderr.buffer.write(b'x'*65536); sys.stderr.flush(); sys.stdout.write('ok\\n'); sys.stdout.flush(); assert len(sys.stdin.buffer.read())==2097159", expect: "ok\n")
        try check("stdout flood", "import sys; sys.stdout.buffer.write(b'x'*32769); sys.stdout.flush(); sys.stdin.buffer.read()", expect: nil, error: "The complete archive receipt is too large.")
        try check("stderr flood", "import sys; sys.stderr.buffer.write(b'SECRET'*12000); sys.stderr.flush(); sys.stdin.buffer.read()", expect: nil, error: "The complete archive diagnostics exceeded their limit.")
        try check("early success without input", "print('ok')", expect: nil, error: "The complete archive helper did not receive the full input.")
        try check("nonzero exit", "import sys; sys.stdin.buffer.read(); print('SECRET'); sys.exit(2)", expect: nil, error: "The complete archive helper exited without a successful result.")
        try check("blocked input ignores TERM", "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(30)", expect: nil, error: "The complete archive check exceeded its time limit.", limit: 0.4)
        try check("blocked output after input", "import sys,time; sys.stdin.buffer.read(); time.sleep(30)", expect: nil, error: "The complete archive check exceeded its time limit.", limit: 0.4)
        try check("maximum output accepted", "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'x'*32768)", expect: String(repeating:"x", count:32768))
        print("\(passed)/9 actual subprocess cases passed")
    }
}
