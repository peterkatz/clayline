import Darwin
import WebKit
import XCTest
@testable import Clayline

@MainActor
final class StudioAutomationTests: XCTestCase {
    // Short enough for sockaddr_un even if the test runner's temporary
    // directory is a long path. No connection to a running Clayline.
    private func temporaryFolder() -> URL {
        URL(fileURLWithPath: "/tmp", isDirectory: true)
            .appendingPathComponent("clayline-\(UUID().uuidString)", isDirectory: true)
    }

    func testPrivateSocketDispatchesOnlyDataAndStopsOnDetach() async throws {
        let root = temporaryFolder()
        let directory = root.appendingPathComponent("Automation", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: .zero, configuration: configuration)
        _ = try await web.evaluateJavaScript("""
            window.calls = 0;
            window.claylineDesktop = { automation: async request => {
                window.calls++;
                if (request.action !== "inspect") throw new Error("unknown");
                return {ok:true, data:request.data};
            }};
            void 0
            """)
        let endpoint = try XCTUnwrap(StudioAutomation(studio: web, closeGuard: .init(), directory: directory))
        defer { endpoint.stop() }
        let path = endpoint.path
        XCTAssertEqual(path, directory.appendingPathComponent("\(getpid()).sock").path)
        for (file, expected) in [(directory.path, 0o700), (path, 0o600)] {
            let attrs = try FileManager.default.attributesOfItem(atPath: file)
            XCTAssertEqual(attrs[.posixPermissions] as? Int, expected)
            XCTAssertEqual(attrs[.ownerAccountID] as? UInt32, geteuid())
        }
        func send(_ body: [String: Any]) async throws -> [String: Any] {
            var request = try JSONSerialization.data(withJSONObject: body)
            request.append(10)
            let response = try await Task.detached { [request] in
                try Self.exchange(path: path, request: request)
            }.value
            XCTAssertEqual(response.last, 10)
            return try XCTUnwrap(JSONSerialization.jsonObject(with: response) as? [String: Any])
        }
        let text = "'); window.calls=99; //\n" + String(repeating: "é", count: 40_000)
        let success = try await send(["action": "inspect", "data": text])
        XCTAssertEqual(success["ok"] as? Bool, true)
        XCTAssertEqual(success["data"] as? String, text)
        let invalid = try await send(["action": " "])
        XCTAssertEqual(invalid["ok"] as? Bool, false)
        let rejected = try await send(["action": "not-supported"])
        XCTAssertEqual(rejected["ok"] as? Bool, false)
        let calls = try await web.evaluateJavaScript("window.calls") as? Int
        XCTAssertEqual(calls, 2)
        endpoint.stop()
        XCTAssertFalse(FileManager.default.fileExists(atPath: path))
    }

    func testInspectionButNoEditsDuringReviewOrNativeSheet() async throws {
        _ = NSApplication.shared
        let root = temporaryFolder()
        defer { try? FileManager.default.removeItem(at: root) }
        let window = NSWindow(contentRect: NSRect(x: -6_000, y: -6_000, width: 600, height: 400),
                              styleMask: .titled, backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: .zero, configuration: configuration)
        window.contentView = web
        let guarder = StudioCloseGuard()
        guarder.attach(to: web)
        defer {
            guarder.detach()
            window.orderOut(nil)
        }
        _ = try await web.evaluateJavaScript("""
            window.edits = 0;
            window.review = new Promise(resolve => { window.finishReview = () => resolve([]); });
            window.claylineDesktop = {
                projectsBeforeClosing: () => window.review,
                automation: request => {
                    if (request.action !== "inspect") window.edits++;
                    return {ok:true, edits:window.edits};
                }
            };
            void 0
            """)
        let endpoint = try XCTUnwrap(StudioAutomation(
            studio: web, closeGuard: guarder, directory: root.appendingPathComponent("Automation")
        ))
        defer { endpoint.stop() }
        let path = endpoint.path
        func action(_ name: String) async throws -> [String: Any] {
            let data = Data("{\"action\":\"\(name)\"}\n".utf8)
            let reply = try await Task.detached { try Self.exchange(path: path, request: data) }.value
            return try XCTUnwrap(JSONSerialization.jsonObject(with: reply) as? [String: Any])
        }
        func checkBlocked() async throws {
            let edit = try await action("set")
            XCTAssertEqual(edit["ok"] as? Bool, false)
            let status = try await action("inspect")
            XCTAssertEqual(status["edits"] as? Int, 0)
        }

        let review = Task { await guarder.review() }
        let limit = Date().addingTimeInterval(5)
        while !guarder.blocksAutomationEdits && Date() < limit {
            try await Task.sleep(for: .milliseconds(20))
        }
        XCTAssertTrue(guarder.blocksAutomationEdits)
        XCTAssertNil(window.attachedSheet)
        try await checkBlocked()
        _ = try await web.evaluateJavaScript("finishReview()")
        let complete = await review.value
        XCTAssertTrue(complete)

        let sheet = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 300, height: 150),
                            styleMask: .titled, backing: .buffered, defer: false)
        let ended = expectation(description: "Native sheet dismissed")
        window.beginSheet(sheet) { _ in ended.fulfill() }
        try await checkBlocked()
        window.endSheet(sheet)
        await fulfillment(of: [ended], timeout: 10)
        let edit = try await action("set")
        XCTAssertEqual(edit["edits"] as? Int, 1)
    }

    func testRefusesLongPathsLinksAndExistingRegularFiles() throws {
        let root = temporaryFolder()
        let folder = root.appendingPathComponent("Automation")
        let web = WKWebView()
        let files = FileManager.default
        try files.createDirectory(at: root, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? files.removeItem(at: root) }
        XCTAssertNil(StudioAutomation(studio: web, closeGuard: .init(), directory: root.appendingPathComponent(String(repeating: "x", count: 110))))
        try files.createSymbolicLink(at: folder, withDestinationURL: root)
        XCTAssertNil(StudioAutomation(studio: web, closeGuard: .init(), directory: folder))
        try files.removeItem(at: folder)
        try files.createDirectory(at: folder, withIntermediateDirectories: false)
        let marker = folder.appendingPathComponent("\(getpid()).sock")
        let contents = Data("untouched".utf8)
        try contents.write(to: marker)
        XCTAssertNil(StudioAutomation(studio: web, closeGuard: .init(), directory: folder))
        XCTAssertEqual(try Data(contentsOf: marker), contents)
    }

    nonisolated private static func exchange(path: String, request: Data) throws -> Data {
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw CocoaError(.fileReadUnknown) }
        let socketFile = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        defer { try? socketFile.close() }
        var timeout = timeval(tv_sec: 30, tv_usec: 0)
        for option in [SO_RCVTIMEO, SO_SNDTIMEO] {
            guard setsockopt(fd, SOL_SOCKET, option, &timeout, socklen_t(MemoryLayout<timeval>.size)) == 0
            else { throw CocoaError(.fileReadUnknown) }
        }
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        withUnsafeMutableBytes(of: &address.sun_path) { $0.copyBytes(from: path.utf8) }
        let connected = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                Darwin.connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard connected == 0 else { throw CocoaError(.fileReadUnknown) }
        try socketFile.write(contentsOf: request)
        return try socketFile.readToEnd() ?? Data()
    }
}
