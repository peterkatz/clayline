import WebKit
import XCTest

@testable import Clayline

/// Drive a real WebKit download. Only the user's choice in the save panel
/// is simulated, and all possible destinations are in temporary storage.
@MainActor
final class SVGSaveAsTests: XCTestCase {
    private let page = """
    <!doctype html><meta charset="utf-8"><body><script>
    window.imported = [];
    window.claylineDesktop = { importFiles: files => window.imported.push(...files) };
    window.exportCopy = svg => {
      const link = document.createElement("a");
      link.download = "rosette-study-copy.svg";
      link.href = URL.createObjectURL(new Blob([svg], {type: "image/svg+xml"}));
      document.body.append(link);
      link.click();
      link.remove();
    };
    </script></body>
    """

    private func load(_ webView: WKWebView) {
        let expectation = expectation(description: "page loaded")
        let probe = LoadProbe { expectation.fulfill() }
        webView.navigationDelegate = probe
        webView.loadHTMLString(page, baseURL: URL(string: "http://127.0.0.1:49152/")!)
        wait(for: [expectation], timeout: 10)
        webView.navigationDelegate = nil
        withExtendedLifetime(probe) {}
    }

    private func evaluate(_ script: String, in webView: WKWebView) throws -> Any? {
        let expectation = expectation(description: "script ran")
        var value: Any?
        var failure: Error?
        webView.evaluateJavaScript(script) { result, error in
            value = result
            failure = error
            expectation.fulfill()
        }
        wait(for: [expectation], timeout: 10)
        if let failure { throw failure }
        return value
    }

    func testOnlyAnExplicitPanelChoiceCanReplaceAnSVG() throws {
        _ = NSApplication.shared
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let secondFolder = directory.appendingPathComponent("other")
        try FileManager.default.createDirectory(at: secondFolder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let original = directory.appendingPathComponent("rosette-study.svg")
        let namesake = secondFolder.appendingPathComponent(original.lastPathComponent)
        let copy = directory.appendingPathComponent("rosette-study-copy.svg")
        let firstData = Data("<svg>first</svg>".utf8)
        let secondData = Data("<svg>second</svg>".utf8)
        try firstData.write(to: original)
        try secondData.write(to: namesake)

        let suite = "SVGSaveAsTests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let recents = RecentFilesStore(defaults: defaults, system: .none)
        let actions = WebActions(recentFiles: recents)
        let launch = EngineLaunch(
            readiness: EngineReadyMessage(
                schema: EngineReadyMessage.expectedSchema,
                host: EngineReadyMessage.expectedHost,
                port: 49_152,
                pid: 4_321
            ),
            token: String(repeating: "a", count: 32)
        )
        var destination: URL?
        var presented: XCTestExpectation?
        let coordinator = ClaylineWebView.Coordinator(
            launch: launch, actions: actions, onReady: {}, onFailure: { XCTFail($0) },
            presentSavePanel: { panel, _, done in
                XCTAssertEqual(panel.title, "Save SVG As")
                XCTAssertEqual(panel.nameFieldStringValue, copy.lastPathComponent)
                XCTAssertEqual(panel.allowedContentTypes, [ClaylineFileTypes.svg])
                XCTAssertEqual(try? Data(contentsOf: original), firstData)
                XCTAssertEqual(try? Data(contentsOf: namesake), secondData)
                done(destination)
                presented?.fulfill()
            }
        )
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        coordinator.installSettingsBridge(in: configuration.userContentController)
        let webView = WKWebView(frame: .zero, configuration: configuration)
        defer { coordinator.invalidate(webView: webView) }
        actions.attach(webView)
        load(webView)
        webView.navigationDelegate = coordinator
        actions.markReady()
        actions.importDocuments([original])
        actions.importDocuments([namesake])
        XCTAssertEqual(try evaluate("window.imported.length", in: webView) as? Int, 2)
        XCTAssertEqual(
            try evaluate("Object.keys(window.imported[0]).sort().join(',')", in: webView) as? String,
            "name,svg"
        )
        XCTAssertEqual(
            try evaluate("typeof window.webkit.messageHandlers.claylineSaveSVG", in: webView) as? String,
            "undefined"
        )
        XCTAssertEqual(recents.urls, [namesake.standardizedFileURL, original.standardizedFileURL])

        for choice in [nil, copy, original] as [URL?] {
            destination = choice
            let panel = expectation(description: "Export presents Save SVG As")
            presented = panel
            _ = try evaluate("window.exportCopy('<svg>edited</svg>')", in: webView)
            wait(for: [panel], timeout: 5)
            if let choice {
                let data = Data("<svg>edited</svg>".utf8)
                let deadline = Date().addingTimeInterval(5)
                while (try? Data(contentsOf: choice)) != data && Date() < deadline {
                    RunLoop.main.run(until: Date().addingTimeInterval(0.01))
                }
                XCTAssertEqual(try Data(contentsOf: choice), data)
            } else {
                XCTAssertFalse(FileManager.default.fileExists(atPath: copy.path))
            }
            if choice != original { XCTAssertEqual(try Data(contentsOf: original), firstData) }
            XCTAssertEqual(try Data(contentsOf: namesake), secondData)
        }
    }
}

private final class LoadProbe: NSObject, WKNavigationDelegate {
    private let finished: @MainActor () -> Void

    init(finished: @escaping @MainActor () -> Void) {
        self.finished = finished
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        MainActor.assumeIsolated { finished() }
    }
}
