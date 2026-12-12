import Foundation

internal struct URLSessionDAVGenericFileUploadTransport: DAVGenericFileUploadTransport {
    let inactivity: TimeInterval

    init(inactivity: TimeInterval = 60) {
        self.inactivity = inactivity
    }

    func put(_ request: URLRequest, body: DAVOriginalUploadBody) async throws -> BoundedHTTPResponse {
        guard request.httpMethod == "PUT", request.url?.scheme == "https",
              request.value(forHTTPHeaderField: "If-None-Match") == "*",
              let size = request.value(forHTTPHeaderField: "Content-Length"), let expected = Int64(size),
              expected >= 0, String(expected) == size, inactivity.isFinite, inactivity > 0, inactivity <= 60 else {
            throw DAVError.invalidConfiguration
        }
        var input: InputStream?
        var output: OutputStream?
        Stream.getBoundStreams(withBufferSize: 64 * 1024, inputStream: &input, outputStream: &output)
        guard let input, let output else { throw DAVError.invalidResponse }
        let pipe = await DAVUploadOutput(output)
        let operation = DAVStreamedUpload(input: input, output: pipe, expected: expected, inactivity: inactivity)
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = inactivity
        configuration.timeoutIntervalForResource = 0
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        let session = URLSession(configuration: configuration, delegate: operation, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var outgoing = request
        outgoing.timeoutInterval = inactivity
        return try await withTaskCancellationHandler(operation: {
            do {
                try Task.checkCancellation()
                try operation.start(session.uploadTask(withStreamedRequest: outgoing))
                var supplied: Int64 = 0
                try await body { data in
                    try Task.checkCancellation()
                    guard !data.isEmpty, data.count <= DAVFileOriginalStage.blockBytes,
                          Int64(data.count) <= expected - supplied else { throw DAVError.invalidResponse }
                    try await pipe.write(data)
                    supplied += Int64(data.count)
                }
                guard supplied == expected else { throw DAVFileOriginalStageError.incomplete }
                print("upload-probe input-closed supplied=\(supplied)")
                try await pipe.finishWriting()
                return try await operation.waitForResponse()
            } catch {
                operation.fail(error)
                // Preserve the first failure if a network error woke the writer.
                throw operation.failure ?? error
            }
        }, onCancel: { operation.fail(CancellationError()) })
    }
}

@MainActor
private final class DAVUploadOutput: NSObject, StreamDelegate {
    private struct Pending {
        let data: Data
        var offset = 0
        let waiter: CheckedContinuation<Void, Error>
    }

    private let output: OutputStream
    private var pending: Pending?
    private var failure: Error?
    private var closed = false

    init(_ output: OutputStream) {
        self.output = output
        super.init()
        output.delegate = self
        output.schedule(in: .main, forMode: .common)
        output.open()
    }

    func write(_ data: Data) async throws {
        try await withCheckedThrowingContinuation { (waiter: CheckedContinuation<Void, Error>) in
            guard !closed, pending == nil else {
                waiter.resume(throwing: failure ?? DAVError.invalidResponse)
                return
            }
            pending = Pending(data: data, waiter: waiter)
            drain()
        }
    }

    func finishWriting() throws {
        print("upload-probe finish-writing closed=\(closed) pending=\(pending != nil) failed=\(failure != nil)")
        if let failure { throw failure }
        guard pending == nil, !closed else { throw DAVError.invalidResponse }
        close()
    }

    func abort(_ error: Error) {
        guard !closed else { return }
        failure = error
        let waiter = pending?.waiter
        pending = nil
        close()
        waiter?.resume(throwing: error)
    }

    nonisolated func stream(_ stream: Stream, handle event: Stream.Event) {
        Task { @MainActor in
            guard !self.closed else { return }
            if event.contains(.errorOccurred) || event.contains(.endEncountered) {
                print("upload-probe output-event end=\(event.contains(.endEncountered)) error=\(event.contains(.errorOccurred)) stream-error=\(self.output.streamError != nil) pending=\(self.pending != nil)")
                self.abort(self.output.streamError ?? DAVError.invalidResponse)
            } else if event.contains(.hasSpaceAvailable) {
                self.drain()
            }
        }
    }

    private func drain() {
        guard var current = pending else { return }
        while current.offset < current.data.count && output.hasSpaceAvailable {
            let count = min(32 * 1024, current.data.count - current.offset)
            let written = current.data.withUnsafeBytes { bytes in
                guard let start = bytes.bindMemory(to: UInt8.self).baseAddress else { return -1 }
                return output.write(start.advanced(by: current.offset), maxLength: count)
            }
            guard written > 0, written <= count else {
                print("upload-probe output-write written=\(written) requested=\(count) offset=\(current.offset)")
                abort(output.streamError ?? DAVError.invalidResponse)
                return
            }
            current.offset += written
        }
        if current.offset == current.data.count {
            pending = nil
            current.waiter.resume()
        } else {
            pending = current
        }
    }

    private func close() {
        closed = true
        output.delegate = nil
        output.remove(from: .main, forMode: .common)
        output.close()
    }
}

private final class DAVStreamedUpload: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let lock = NSLock()
    private let output: DAVUploadOutput
    private let expected: Int64
    private let inactivity: DispatchTimeInterval
    private let timer = DispatchSource.makeTimerSource()
    private var input: InputStream?
    private var task: URLSessionUploadTask?
    private var deadline: DispatchTime = .now()
    private var sent: Int64 = 0
    private var response: HTTPURLResponse?
    private var data = Data()
    private var result: Result<BoundedHTTPResponse, Error>?
    private var waiter: CheckedContinuation<BoundedHTTPResponse, Error>?

    init(input: InputStream, output: DAVUploadOutput, expected: Int64, inactivity: TimeInterval) {
        self.input = input
        self.output = output
        self.expected = expected
        self.inactivity = .nanoseconds(Int(inactivity * 1_000_000_000))
        super.init()
        timer.setEventHandler { [weak self] in self?.finish(.failure(DAVError.timeout), onlyIfStalled: true) }
        timer.activate()
    }

    func start(_ task: URLSessionUploadTask) throws {
        try lock.withLock {
            if let result { _ = try result.get(); throw DAVError.invalidResponse }
            guard self.task == nil else { throw DAVError.invalidResponse }
            self.task = task
            renewDeadline()
            task.resume()
        }
    }

    func waitForResponse() async throws -> BoundedHTTPResponse {
        try await withCheckedThrowingContinuation { continuation in
            let ready = lock.withLock {
                if result == nil { waiter = continuation }
                return result
            }
            if let ready { continuation.resume(with: ready) }
        }
    }

    func fail(_ error: Error, line: UInt = #line) {
        print("upload-probe failure line=\(line) reason=\(String(describing: error))")
        finish(.failure(error))
    }

    var failure: Error? {
        lock.withLock {
            if case .failure(let error)? = result { return error }
            return nil
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    needNewBodyStream completionHandler: @escaping (InputStream?) -> Void) {
        let stream = lock.withLock {
            let first = input
            input = nil
            return first
        }
        print("upload-probe body-request first=\(stream != nil)")
        if stream == nil { fail(DAVError.invalidResponse) }
        completionHandler(stream)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                    totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        let invalid = lock.withLock {
            guard result == nil else { return false }
            guard totalBytesSent >= sent, totalBytesSent <= expected else {
                print("upload-probe invalid-progress previous=\(sent) current=\(totalBytesSent) expected=\(expected)")
                return true
            }
            if totalBytesSent > sent {
                sent = totalBytesSent
                renewDeadline()
            }
            return false
        }
        if invalid { fail(DAVError.invalidResponse) }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        print("upload-probe response status=\((response as? HTTPURLResponse)?.statusCode ?? 0) same-url=\(response.url == dataTask.originalRequest?.url)")
        guard let http = response as? HTTPURLResponse, http.url == dataTask.originalRequest?.url else {
            fail(DAVError.invalidResponse)
            completionHandler(.cancel)
            return
        }
        guard http.statusCode == 201 else {
            fail(http.statusCode == 412 ? DAVError.conflict(status: 412) : DAVError.httpStatus(http.statusCode))
            completionHandler(.cancel)
            return
        }
        lock.withLock { self.response = http }
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        let tooLarge = lock.withLock {
            guard result == nil else { return false }
            guard data.count <= 8192 - self.data.count else { return true }
            self.data.append(data)
            return false
        }
        if tooLarge { fail(DAVError.responseTooLarge) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if let error {
            if (error as? URLError)?.code == .timedOut { fail(DAVError.timeout) }
            else { fail(error) }
            return
        }
        let receipt: BoundedHTTPResponse? = lock.withLock {
            print("upload-probe completion stored-response=\(response?.statusCode ?? 0) task-response=\((task.response as? HTTPURLResponse)?.statusCode ?? 0) sent=\(sent) task-count=\(task.countOfBytesSent) expected=\(expected) body-supplied=\(input == nil)")
            guard let response, max(sent, task.countOfBytesSent) == expected, expected == 0 || input == nil else { return nil }
            let headers = response.allHeaderFields.reduce(into: [String: String]()) { fields, header in
                fields[String(describing: header.key)] = String(describing: header.value)
            }
            return BoundedHTTPResponse(status: response.statusCode, headers: headers, body: data)
        }
        if let receipt { finish(.success(receipt)) }
        else { fail(DAVError.invalidResponse) }
    }

    // Called with lock held. Stream-buffer progress never renews the deadline.
    private func renewDeadline() {
        deadline = .now() + inactivity
        timer.schedule(deadline: deadline)
    }

    private func finish(_ outcome: Result<BoundedHTTPResponse, Error>, onlyIfStalled: Bool = false) {
        let transition: (URLSessionUploadTask?, CheckedContinuation<BoundedHTTPResponse, Error>?)? = lock.withLock {
            guard result == nil else { return nil }
            if onlyIfStalled, DispatchTime.now() < deadline {
                timer.schedule(deadline: deadline)
                return nil
            }
            result = outcome
            let previous = (task, waiter)
            task = nil
            waiter = nil
            input = nil
            timer.cancel()
            return previous
        }
        guard let (task, waiter) = transition else { return }
        if case .failure(let error) = outcome {
            task?.cancel()
            Task { @MainActor in self.output.abort(error) }
        }
        waiter?.resume(with: outcome)
    }
}
