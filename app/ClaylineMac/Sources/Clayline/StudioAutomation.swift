import AppKit
import Darwin
import WebKit

/// A local client gets one request and one reply per connection. Serve
/// requests serially so only one project-sized message is in flight and
/// two clients cannot edit the studio at the same time. Only WebKit work
/// runs on the main actor.
final class StudioAutomation: NSObject, @unchecked Sendable {
    private static let maximumBytes = WebActions.maximumProjectBytes
    private static let timeout: DispatchTimeInterval = .seconds(120)
    private static var directory: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Clayline/Automation", isDirectory: true)
    }

    private final class Client: @unchecked Sendable {
        let fd: Int32
        let answered = DispatchSemaphore(value: 0)
        // The main actor writes once, the worker reads after the signal.
        var response: [String: Any]?

        init(_ fd: Int32) { self.fd = fd }
    }

    private let listener: DispatchSourceRead
    private let lock = NSLock()
    private var current: Client?
    private let socketInode: ino_t
    let path: String
    @MainActor private weak var studio: WKWebView?
    private let closeGuard: StudioCloseGuard
    // Unknown actions are treated as edits. CLI save makes an independent
    // copy without touching the native save panel or the edited flag.
    private static let readOnlyActions: Set<String> = [
        "inspect", "controls", "settings", "moves", "mesh", "gcode", "save",
    ]

    @MainActor
    init?(studio: WKWebView, closeGuard: StudioCloseGuard, directory: URL? = nil) {
        let directory = directory ?? Self.directory
        let path = directory.appendingPathComponent("\(getpid()).sock").path
        guard let (fd, inode) = Self.listen(in: directory, path: path) else { return nil }
        self.path = path
        self.socketInode = inode
        self.studio = studio
        self.closeGuard = closeGuard
        let queue = DispatchQueue(label: "com.clayline.automation", qos: .userInitiated)
        listener = DispatchSource.makeReadSource(fileDescriptor: fd, queue: queue)
        super.init()
        listener.setEventHandler { [weak self] in self?.acceptClient(on: fd) }
        listener.setCancelHandler { _ = Darwin.close(fd) }
        listener.activate()
        NotificationCenter.default.addObserver(
            self, selector: #selector(willTerminate(_:)),
            name: NSApplication.willTerminateNotification, object: nil
        )
    }

    deinit { stop() }

    @objc private func willTerminate(_ notification: Notification) { stop() }

    func stop() {
        lock.withLock {
            guard !listener.isCancelled else { return }
            listener.cancel()
            if let current {
                Darwin.shutdown(current.fd, SHUT_RDWR)
                current.answered.signal()
            }
            // A replacement web view may already own the same process path.
            var info = stat()
            if lstat(path, &info) == 0, info.st_ino == socketInode, Self.ownSocket(info) {
                unlink(path)
            }
        }
    }

    private static func ownSocket(_ info: stat) -> Bool {
        info.st_uid == geteuid() && (info.st_mode & mode_t(S_IFMT)) == mode_t(S_IFSOCK)
    }

    private static func listen(in directory: URL, path: String) -> (Int32, ino_t)? {
        var address = sockaddr_un()
        let bytes = Array(path.utf8) + [UInt8(0)]
        guard bytes.count <= MemoryLayout.size(ofValue: address.sun_path) else { return nil }
        address.sun_family = sa_family_t(AF_UNIX)
        address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        withUnsafeMutableBytes(of: &address.sun_path) { $0.copyBytes(from: bytes) }

        let base = directory.deletingLastPathComponent()
        do {
            try FileManager.default.createDirectory(
                at: base, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700]
            )
        } catch { return nil }
        // Never follow a link or chmod somebody else's directory.
        var info = stat()
        guard lstat(base.path, &info) == 0, info.st_uid == geteuid(),
              (info.st_mode & mode_t(S_IFMT)) == mode_t(S_IFDIR), info.st_mode & 0o022 == 0,
              mkdir(directory.path, 0o700) == 0 || errno == EEXIST else { return nil }
        let folder = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard folder >= 0 else { return nil }
        defer { Darwin.close(folder) }
        guard fstat(folder, &info) == 0, info.st_uid == geteuid(), fchmod(folder, 0o700) == 0
        else { return nil }
        // A crash can leave the socket behind until this pid is reused.
        if lstat(path, &info) == 0 {
            guard ownSocket(info), unlink(path) == 0 else { return nil }
        }

        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return nil }
        let bound = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                Darwin.bind(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard bound == 0 else { Darwin.close(fd); return nil }
        guard lstat(path, &info) == 0, ownSocket(info),
              chmod(path, 0o600) == 0, configure(fd), Darwin.listen(fd, 4) == 0 else {
            Darwin.close(fd)
            unlink(path)
            return nil
        }
        return (fd, info.st_ino)
    }

    private static func configure(_ fd: Int32) -> Bool {
        var yes: Int32 = 1
        return fcntl(fd, F_SETFD, FD_CLOEXEC) == 0
            && fcntl(fd, F_SETFL, O_NONBLOCK) == 0
            && setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &yes, socklen_t(MemoryLayout<Int32>.size)) == 0
    }

    private func acceptClient(on fd: Int32) {
        let peer = Darwin.accept(fd, nil, nil)
        guard peer >= 0 else { return }
        defer { Darwin.close(peer) }
        var uid: uid_t = 0
        var gid: gid_t = 0
        guard getpeereid(peer, &uid, &gid) == 0, uid == geteuid(), Self.configure(peer) else { return }
        let client = Client(peer)
        lock.withLock { current = client }
        defer { lock.withLock { current = nil } }
        guard !listener.isCancelled else { return }
        guard let request = Self.request(from: peer) else {
            Self.write(["ok": false, "error": "Expected one JSON request with a named action."], to: peer)
            return
        }
        let operation = Task { @MainActor [weak self] in
            defer { client.answered.signal() }
            guard !Task.isCancelled, let self, !self.listener.isCancelled, let studio = self.studio else { return }
            if self.closeGuard.blocksAutomationEdits,
               !Self.readOnlyActions.contains(request["action"] as? String ?? "") {
                client.response = ["ok": false, "error": "Finish the open dialog or save review before editing."]
                return
            }
            // Only the page's fixed action dispatcher handles input. Every
            // value, including the action name, crosses WebKit as data.
            let value = try? await studio.callAsyncJavaScript(
                "return window.claylineDesktop.automation(request)",
                arguments: ["request": request], in: nil, contentWorld: .page
            )
            client.response = value as? [String: Any]
        }
        let result = client.answered.wait(timeout: .now() + Self.timeout)
        guard !listener.isCancelled else { operation.cancel(); return }
        if result == .timedOut {
            operation.cancel()
            Self.write(["ok": false, "error": "The studio did not reply in time."], to: peer)
        } else {
            Self.write(client.response ?? ["ok": false, "error": "The studio could not complete the action."], to: peer)
        }
    }

    private static func ready(_ fd: Int32, for event: Int32, until deadline: DispatchTime) -> Bool {
        var state = pollfd(fd: fd, events: Int16(event), revents: 0)
        while true {
            let now = DispatchTime.now()
            guard now < deadline else { return false }
            let remaining = (deadline.uptimeNanoseconds - now.uptimeNanoseconds) / 1_000_000
            let count = Darwin.poll(&state, 1, Int32(remaining + 1))
            if count < 0 && errno == EINTR { continue }
            return count > 0 && state.revents & state.events != 0
        }
    }

    private static func request(from fd: Int32) -> [String: Any]? {
        let deadline = DispatchTime.now() + timeout
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 64 * 1024)
        while ready(fd, for: POLLIN, until: deadline) {
            let count = buffer.withUnsafeMutableBytes { Darwin.read(fd, $0.baseAddress, $0.count) }
            if count < 0 && (errno == EINTR || errno == EAGAIN) { continue }
            guard count > 0 else { return nil }
            let end = buffer[..<count].firstIndex(of: 10) ?? count
            guard data.count + end <= maximumBytes else { return nil }
            data.append(contentsOf: buffer[..<end])
            if end == count { continue }
            guard end == count - 1, !data.contains(0),
                  let request = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let action = request["action"] as? String, action.utf8.count <= 64,
                  !action.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
            return request
        }
        return nil
    }

    private static func write(_ response: [String: Any], to fd: Int32) {
        var data: Data
        if JSONSerialization.isValidJSONObject(response),
           let json = try? JSONSerialization.data(withJSONObject: response, options: .withoutEscapingSlashes),
           json.count <= maximumBytes {
            data = json
        } else {
            data = Data(#"{"ok":false,"error":"Invalid or oversized studio reply."}"#.utf8)
        }
        data.append(10)
        let deadline = DispatchTime.now() + timeout
        data.withUnsafeBytes { bytes in
            var offset = 0
            while offset < bytes.count && ready(fd, for: POLLOUT, until: deadline) {
                let count = Darwin.write(fd, bytes.baseAddress!.advanced(by: offset), bytes.count - offset)
                if count < 0 && (errno == EINTR || errno == EAGAIN) { continue }
                guard count > 0 else { return }
                offset += count
            }
        }
    }
}
