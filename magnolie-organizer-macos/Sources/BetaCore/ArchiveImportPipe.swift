import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

/// Private native worker transport; no source path, shell or plaintext file.
/// The caller supplies only a validated app-bundled executable and helper.
public enum ArchiveImportPipe {
    public static func run(executable: URL, arguments: [String], environment: [String: String],
                           directory: URL, header: Data, payload: Data,
                           timeout: TimeInterval = 60, outputLimit: Int = 32768) throws -> Data {
        guard timeout.isFinite, timeout > 0, timeout <= 60, outputLimit > 0, outputLimit <= 32768,
              !header.isEmpty, header.count <= 8192, !payload.isEmpty, payload.count <= 32 * 1024 * 1024 else {
            throw BetaError("Invalid complete archive stream limits.")
        }
        let deadline = DispatchTime.now() + timeout
        let process = Process(), input = Pipe(), output = Pipe(), diagnostic = Pipe()
        let writer = input.fileHandleForWriting, reader = output.fileHandleForReading
        let errors = diagnostic.fileHandleForReading
        let handles = [writer, reader, errors, input.fileHandleForReading,
                       output.fileHandleForWriting, diagnostic.fileHandleForWriting]
        defer { for handle in handles { try? handle.close() } }
        for handle in [writer, reader, errors] {
            let fd = handle.fileDescriptor, flags = fcntl(fd, F_GETFL)
            guard flags >= 0, fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0 else {
                throw BetaError("Cannot configure the complete archive stream.")
            }
        }
        process.executableURL = executable; process.arguments = arguments
        process.environment = environment; process.currentDirectoryURL = directory
        process.standardInput = input; process.standardOutput = output; process.standardError = diagnostic
        try process.run()
        // No other worker can signal this process; all shutdown is here.
        defer {
            try? writer.close()
            if process.isRunning {
                process.terminate()
                let grace = DispatchTime.now() + .milliseconds(250)
                while process.isRunning && DispatchTime.now() < grace { Thread.sleep(forTimeInterval: 0.01) }
                if process.isRunning { _ = kill(process.processIdentifier, SIGKILL) }
                let reap = DispatchTime.now() + .seconds(1)
                while process.isRunning && DispatchTime.now() < reap { Thread.sleep(forTimeInterval: 0.01) }
            }
        }
        // Process closes its child-side pipe ends after successful launch.
        // Block SIGPIPE only on this worker thread, not the app or child.
        var set = sigset_t(), previous = sigset_t(), pending = sigset_t()
        sigemptyset(&set); sigaddset(&set, SIGPIPE)
        guard pthread_sigmask(SIG_BLOCK, &set, &previous) == 0 else {
            throw BetaError("Cannot protect the complete archive stream.")
        }
        let pendingKnown = sigpending(&pending) == 0
        let wasPending = pendingKnown && sigismember(&pending, SIGPIPE) == 1
        var generatedPipeSignal = false
        defer {
            if generatedPipeSignal && pendingKnown && !wasPending && sigpending(&pending) == 0 && sigismember(&pending, SIGPIPE) == 1 {
                var received: Int32 = 0
                _ = sigwait(&set, &received)
            }
            _ = pthread_sigmask(SIG_SETMASK, &previous, nil)
        }
        guard pendingKnown else { throw BetaError("Cannot protect the complete archive stream.") }
        let parts = [header, payload]
        var part = 0, offset = 0, sent = false, outEOF = false, errEOF = false
        var result = Data(), discarded = 0, buffer = [UInt8](repeating: 0, count: 65536)
        while true {
            guard DispatchTime.now() < deadline else { throw BetaError("The complete archive check exceeded its time limit.") }
            if sent && outEOF && errEOF && !process.isRunning { break }
            var descriptors = [pollfd(fd: sent ? -1 : writer.fileDescriptor, events: Int16(POLLOUT), revents: 0),
                               pollfd(fd: outEOF ? -1 : reader.fileDescriptor, events: Int16(POLLIN), revents: 0),
                               pollfd(fd: errEOF ? -1 : errors.fileDescriptor, events: Int16(POLLIN), revents: 0)]
            let ready = descriptors.withUnsafeMutableBufferPointer { poll($0.baseAddress, nfds_t($0.count), 20) }
            if ready < 0 {
                if errno == EINTR { continue }
                throw BetaError("The complete archive stream failed.")
            }
            if descriptors.contains(where: { $0.revents & Int16(POLLNVAL) != 0 }) {
                throw BetaError("The complete archive stream failed.")
            }
            if !sent && descriptors[0].revents != 0 {
                let data = parts[part]
                let count = data.withUnsafeBytes { raw in
                    write(writer.fileDescriptor, raw.baseAddress!.advanced(by: offset), min(65536, data.count - offset))
                }
                if count > 0 {
                    offset += count
                    if offset == data.count { part += 1; offset = 0 }
                    if part == parts.count { try writer.close(); sent = true }
                } else if count == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
                    generatedPipeSignal = count < 0 && errno == EPIPE
                    throw BetaError("The complete archive helper did not receive the full input.")
                }
            }
            for index in 1...2 where descriptors[index].revents != 0 {
                let fd = descriptors[index].fd
                let count = buffer.withUnsafeMutableBytes { read(fd, $0.baseAddress, $0.count) }
                if count > 0 {
                    if index == 1 {
                        guard count <= outputLimit - result.count else { throw BetaError("The complete archive receipt is too large.") }
                        result.append(contentsOf: buffer.prefix(count))
                    } else {
                        guard count <= 65536 - discarded else { throw BetaError("The complete archive diagnostics exceeded their limit.") }
                        discarded += count
                    }
                } else if count == 0 {
                    if index == 1 { outEOF = true; try reader.close() }
                    else { errEOF = true; try errors.close() }
                } else if errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR {
                    throw BetaError("The complete archive response stream failed.")
                }
            }
        }
        guard process.terminationReason == .exit, process.terminationStatus == 0 else {
            throw BetaError("The complete archive helper exited without a successful result.")
        }
        return result
    }
}
