import WebKit
import XCTest

@testable import Clayline

@MainActor
final class StudioReloadTests: XCTestCase {
    func testReloadKeepsTheLiveDocumentAndItsUndoStack() throws {
        _ = NSApplication.shared
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let webView = StudioWebView(frame: .zero, configuration: config)
        let launch = EngineLaunch(
            readiness: EngineReadyMessage(
                schema: EngineReadyMessage.expectedSchema, host: EngineReadyMessage.expectedHost,
                port: 49_152, pid: 4_321
            ),
            token: String(repeating: "a", count: 32)
        )
        let coordinator = ClaylineWebView.Coordinator(
            launch: launch, actions: WebActions(), onReady: {}, onFailure: { XCTFail($0) }
        )
        let loaded = expectation(description: "Original studio document loaded")
        let handled = expectation(description: "WebKit requested a main-frame reload")
        let probe = ReloadProbe(coordinator: coordinator, loaded: loaded, handled: handled)
        webView.navigationDelegate = probe
        defer { withExtendedLifetime(probe) {} }
        webView.loadHTMLString("<!doctype html><body></body>", baseURL: launch.originURL)
        wait(for: [loaded], timeout: 10)
        webView.evaluateJavaScript("window.edits = ['line','bend']; location.reload()")
        wait(for: [handled], timeout: 10)
        let checked = expectation(description: "Unsaved edits remain in the same document")
        webView.evaluateJavaScript("window.edits.join(',')") { result, error in
            XCTAssertNil(error)
            XCTAssertEqual(result as? String, "line,bend")
            checked.fulfill()
        }
        wait(for: [checked], timeout: 10)
    }
}

@MainActor
private final class ReloadProbe: NSObject, WKNavigationDelegate {
    let coordinator: ClaylineWebView.Coordinator
    let loaded: XCTestExpectation
    let handled: XCTestExpectation

    init(coordinator: ClaylineWebView.Coordinator, loaded: XCTestExpectation, handled: XCTestExpectation) {
        self.coordinator = coordinator
        self.loaded = loaded
        self.handled = handled
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loaded.fulfill()
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard action.navigationType == .reload else {
            decisionHandler(.allow)
            return
        }
        XCTAssertTrue(action.targetFrame?.isMainFrame == true)
        coordinator.webView(webView, decidePolicyFor: action) { policy in
            XCTAssertEqual(policy, .cancel)
            decisionHandler(.cancel)
            self.handled.fulfill()
        }
    }
}
