import AppKit
import WebKit
import XCTest
@testable import Clayline

// Use XCTest's host run loop. In Swift Testing's command-line helper,
// dismissing successive sheets can stop the run loop before the test ends.
@MainActor
final class StudioCloseGuardTests: XCTestCase {
    private final class Owner: NSObject, NSWindowDelegate {
        var closeRequests = 0
        func windowShouldClose(_ sender: NSWindow) -> Bool {
            closeRequests += 1
            return false
        }
        func windowWillResize(_ sender: NSWindow, to size: NSSize) -> NSSize {
            NSSize(width: 1200, height: 850)
        }
    }

    private func waitFor(
        _ condition: () async throws -> Bool, file: StaticString = #filePath, line: UInt = #line
    ) async throws {
        let limit = Date().addingTimeInterval(15)
        while Date() < limit {
            if try await condition() { return }
            try await Task.sleep(for: .milliseconds(20))
        }
        XCTFail("Timed out waiting for the studio", file: file, line: line)
        throw CancellationError()
    }

    func testWindowCloseAndQuitReviewTheSameProjectsAndWaitForTheWrite() async throws {
        _ = NSApplication.shared
        let owner = Owner()
        let window = NSWindow(contentRect: NSRect(x: -6_000, y: -6_000, width: 1200, height: 850),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.delegate = owner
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
            window.jobs = [{ mode: "weave", title: "Mesh Mode" }];
            window.claylineDesktop = {
              projectsBeforeClosing: async () => jobs,
              saveBeforeClosing: mode => new Promise(resolve => {
                window.pending = mode;
                window.answer = ok => {
                  if (ok) jobs = jobs.filter(job => job.mode !== mode);
                  window.pending = "";
                  resolve(ok);
                };
              })
            };
            void 0
            """)
        func respond(_ code: NSApplication.ModalResponse) async throws {
            try await waitFor { window.attachedSheet != nil }
            let sheet = try XCTUnwrap(window.attachedSheet)
            window.endSheet(sheet, returnCode: code)
            try await waitFor { window.attachedSheet !== sheet }
        }

        XCTAssertEqual(window.delegate?.windowWillResize?(window, to: .zero).width, 1200)
        // Same request as the window's close button. Neither Cancel nor a
        // second quit while a sheet is up should reach the original delegate.
        window.performClose(nil)
        try await waitFor { window.attachedSheet != nil }
        let duplicate = await guarder.review()
        XCTAssertFalse(duplicate)
        try await respond(.alertThirdButtonReturn)
        XCTAssertEqual(owner.closeRequests, 0)

        // Ask as applicationShouldTerminate does. Cancelling the file panel
        // doesn't count as saving, and the next attempt must still ask.
        let attempt = Task { await guarder.review() }
        try await respond(.alertFirstButtonReturn)
        try await waitFor { try await web.evaluateJavaScript("window.pending") as? String == "weave" }
        _ = try await web.evaluateJavaScript("answer(false)")
        let cancelledSave = await attempt.value
        XCTAssertFalse(cancelledSave)

        _ = try await web.evaluateJavaScript("jobs.push({mode:'draw', title:'Draw in Clay'})")
        let multiple = Task { await guarder.review() }
        try await respond(.alertSecondButtonReturn)
        try await respond(.alertThirdButtonReturn)
        let cancelledReview = await multiple.value
        XCTAssertFalse(cancelledReview)
        let count = try await web.evaluateJavaScript("jobs.length") as? Int
        XCTAssertEqual(count, 2)

        window.performClose(nil)
        try await respond(.alertFirstButtonReturn)
        try await waitFor { try await web.evaluateJavaScript("window.pending") as? String == "weave" }
        XCTAssertEqual(owner.closeRequests, 0)
        _ = try await web.evaluateJavaScript("answer(true)")
        try await respond(.alertSecondButtonReturn)
        try await waitFor { owner.closeRequests == 1 }
        let remaining = try await web.evaluateJavaScript("jobs[0].mode") as? String
        XCTAssertEqual(remaining, "draw")

        _ = try await web.evaluateJavaScript("jobs.length = 0")
        let clean = await guarder.review()
        XCTAssertTrue(clean)
        guarder.detach()
        XCTAssertTrue(window.delegate === owner)
    }
}
