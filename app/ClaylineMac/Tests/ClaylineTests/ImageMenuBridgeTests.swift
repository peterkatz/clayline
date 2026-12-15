import AppKit
import WebKit
import XCTest

@testable import Clayline

/// Copy Image and Open Image in New Window on a right-clicked picture, such
/// as a card in the Mesh image browser (Pete, 2026-12-03).
@MainActor
final class ImageMenuBridgeTests: XCTestCase {
    /// A 3 × 2 PNG, small enough to write out here.
    private static let png: Data = {
        let rep = NSBitmapImageRep(
            bitmapDataPlanes: nil, pixelsWide: 3, pixelsHigh: 2, bitsPerSample: 8,
            samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
        )!
        return rep.representation(using: .png, properties: [:])!
    }()

    private var dataURL: String { "data:image/png;base64," + Self.png.base64EncodedString() }

    func testStudioSkipsReloadInEveryLanguageAndPreservesEditingAndImageActions() {
        let menu = NSMenu()
        let reload = menu.addItem(withTitle: "Recharger", action: nil, keyEquivalent: "")
        reload.identifier = NSUserInterfaceItemIdentifier("WKMenuItemIdentifierReload")
        menu.addItem(.separator())
        StudioWebView.removeReload(from: menu)
        XCTAssertTrue(menu.items.isEmpty)
        menu.addItem(withTitle: "Reload", action: NSSelectorFromString("reload:"), keyEquivalent: "")
        menu.addItem(.separator())
        menu.addItem(withTitle: "Paste", action: NSSelectorFromString("paste:"), keyEquivalent: "")
        let image = menu.addItem(withTitle: "Copy Image", action: nil, keyEquivalent: "")
        image.identifier = NSUserInterfaceItemIdentifier(ImageMenuBridge.copyImageIdentifier)
        StudioWebView.removeReload(from: menu)
        XCTAssertEqual(menu.items.map(\.title), ["Paste", "Copy Image"])
    }

    func testReadsThePagesPicture() {
        let picture = ImageMenuBridge.picture(from: ["name": " 12 Leaf Burst ", "png": dataURL])
        XCTAssertEqual(picture, ImageMenuBridge.Picture(name: "12 Leaf Burst", png: Self.png))
    }

    func testAnUnnamedPictureIsCalledImage() {
        XCTAssertEqual(ImageMenuBridge.picture(from: ["name": "", "png": dataURL])?.name, "Image")
        XCTAssertEqual(ImageMenuBridge.picture(from: ["png": dataURL])?.name, "Image")
    }

    func testNoPictureWhenThePageHasNone() {
        XCTAssertNil(ImageMenuBridge.picture(from: nil))
        XCTAssertNil(ImageMenuBridge.picture(from: NSNull()))
        XCTAssertNil(ImageMenuBridge.picture(from: ["name": "x"]))
        XCTAssertNil(ImageMenuBridge.picture(from: ["png": "data:image/jpeg;base64,AAAA"]))
        XCTAssertNil(ImageMenuBridge.picture(from: ["png": "data:image/png;base64,"]))
        XCTAssertNil(ImageMenuBridge.picture(from: ["png": "data:image/png;base64,***"]))
    }

    func testTakesOverOnlyTheThreePictureItems() {
        final class Target: NSObject {
            @objc func copyIt(_ sender: Any?) {}
            @objc func previewIt(_ sender: Any?) {}
            @objc func downloadIt(_ sender: Any?) {}
        }
        let webKit = NSObject()
        let menu = NSMenu()
        for identifier in [
            ImageMenuBridge.openImageIdentifier,
            ImageMenuBridge.downloadImageIdentifier,
            ImageMenuBridge.copyImageIdentifier,
            "WKMenuItemIdentifierShareMenu",
        ] {
            let item = NSMenuItem(title: identifier, action: Selector(("forwardContextMenuAction:")), keyEquivalent: "")
            item.identifier = NSUserInterfaceItemIdentifier(identifier)
            item.target = webKit
            menu.addItem(item)
        }
        let target = Target()
        ImageMenuBridge.takeOver(
            menu, target: target,
            copy: #selector(Target.copyIt(_:)),
            openInPreview: #selector(Target.previewIt(_:)),
            download: #selector(Target.downloadIt(_:))
        )

        XCTAssertEqual(menu.items[0].title, "Open Image in Preview")
        XCTAssertTrue(menu.items[0].target === target)
        XCTAssertEqual(menu.items[0].action, #selector(Target.previewIt(_:)))
        XCTAssertEqual(menu.items[1].title, ImageMenuBridge.downloadImageIdentifier)
        XCTAssertTrue(menu.items[1].target === target)
        XCTAssertEqual(menu.items[1].action, #selector(Target.downloadIt(_:)))
        XCTAssertTrue(menu.items[2].target === target)
        XCTAssertEqual(menu.items[2].action, #selector(Target.copyIt(_:)))
        XCTAssertEqual(menu.items[3].title, "WKMenuItemIdentifierShareMenu")
        XCTAssertTrue(menu.items[3].target === webKit)
        XCTAssertEqual(menu.items[3].action, Selector(("forwardContextMenuAction:")))
    }

    func testCopiesAPictureAndNoAddress() throws {
        let pasteboard = NSPasteboard(name: NSPasteboard.Name("ClaylineImageMenuTests.\(UUID().uuidString)"))
        defer { pasteboard.releaseGlobally() }
        pasteboard.setString("old", forType: .string)

        XCTAssertTrue(ImageMenuBridge.copy(.init(name: "Leaf", png: Self.png), to: pasteboard))

        let types = try XCTUnwrap(pasteboard.pasteboardItems?.first?.types)
        XCTAssertEqual(Set(types), [.png, .tiff])
        XCTAssertEqual(pasteboard.data(forType: .png), Self.png)
        let tiff = try XCTUnwrap(pasteboard.data(forType: .tiff))
        XCTAssertEqual(NSBitmapImageRep(data: tiff)?.pixelsWide, 3)
    }

    func testFileNamesComeFromThePictureName() {
        XCTAssertEqual(ImageMenuBridge.fileStem(for: "12 Leaf Burst"), "12 Leaf Burst")
        XCTAssertEqual(ImageMenuBridge.fileStem(for: "a/b:c\nd"), "a b c d")
        XCTAssertEqual(ImageMenuBridge.fileStem(for: "..hidden.."), "hidden")
        XCTAssertEqual(ImageMenuBridge.fileStem(for: "  "), "Image")
        XCTAssertEqual(ImageMenuBridge.fileStem(for: String(repeating: "x", count: 200)).count, 80)
    }

    func testSavingNeverWritesOverAFile() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("ClaylineImageMenuTests.\(UUID().uuidString)/Downloads", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: folder.deletingLastPathComponent()) }
        let picture = ImageMenuBridge.Picture(name: "12 Leaf Burst", png: Self.png)

        let first = try ImageMenuBridge.save(picture, in: folder)
        let second = try ImageMenuBridge.save(picture, in: folder)

        XCTAssertEqual(first.lastPathComponent, "12 Leaf Burst.png")
        XCTAssertEqual(second.lastPathComponent, "12 Leaf Burst 2.png")
        XCTAssertEqual(try Data(contentsOf: first), Self.png)
        XCTAssertEqual(try Data(contentsOf: second), Self.png)
    }

    func testTheStudioInstallsThePageScript() {
        let launch = EngineLaunch(
            readiness: EngineReadyMessage(
                schema: EngineReadyMessage.expectedSchema,
                host: EngineReadyMessage.expectedHost,
                port: 49_152,
                pid: 4_321
            ),
            token: String(repeating: "b", count: 32)
        )
        let coordinator = ClaylineWebView.Coordinator(
            launch: launch, actions: WebActions(), onReady: {}, onFailure: { _ in }
        )
        let controller = WKUserContentController()
        coordinator.installSettingsBridge(in: controller)
        XCTAssertEqual(controller.userScripts.filter { $0.source == ImageMenuBridge.userScriptSource }.count, 1)
    }

    /// The page script, in a real web view: the right-clicked picture comes
    /// back as PNG with the card's name; anything else gives nothing.
    func testThePageHandsOverTheRightClickedPicture() throws {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.addUserScript(ImageMenuBridge.userScript())
        let webView = StudioWebView(frame: NSRect(x: 0, y: 0, width: 200, height: 200), configuration: configuration)
        let html = """
        <button type="button" title="12 Leaf Burst"><span><img id="pic" alt="" src="\(dataURL)"></span></button>
        <p id="words">words</p>
        """
        let loaded = expectation(description: "loaded")
        let delegate = LoadDelegate { loaded.fulfill() }
        webView.navigationDelegate = delegate
        webView.loadHTMLString(html, baseURL: nil)
        wait(for: [loaded], timeout: 10)

        func rightClick(_ id: String) -> Any? {
            let answered = expectation(description: "answered \(id)")
            var result: Any?
            let script = """
            document.getElementById("\(id)").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true }));
            """
            webView.evaluateJavaScript(script) { _, _ in
                webView.evaluateJavaScript(ImageMenuBridge.takeScript) { value, _ in
                    result = value
                    answered.fulfill()
                }
            }
            wait(for: [answered], timeout: 10)
            return result
        }

        let picture = try XCTUnwrap(ImageMenuBridge.picture(from: rightClick("pic")))
        XCTAssertEqual(picture.name, "12 Leaf Burst")
        let rep = try XCTUnwrap(NSBitmapImageRep(data: picture.png))
        XCTAssertEqual(rep.pixelsWide, 3)
        XCTAssertEqual(rep.pixelsHigh, 2)

        XCTAssertNil(ImageMenuBridge.picture(from: rightClick("words")))

        // A page thumbnail in the passes list: the drawing's SVG over a blob address.
        let thumbLoaded = expectation(description: "thumbnail loaded")
        let addThumb = """
        return new Promise((resolve) => {
          const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><path d="M2 2 L38 18" stroke="black"/></svg>';
          const img = document.createElement("img");
          img.id = "thumb";
          img.alt = "";
          img.onload = () => resolve(true);
          img.onerror = () => resolve(false);
          img.src = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
          const button = document.createElement("button");
          button.title = "Edit on the bed";
          button.append(img);
          document.body.append(button);
        })
        """
        var thumbOK = false
        webView.callAsyncJavaScript(addThumb, arguments: [:], in: nil, in: .page) { result in
            thumbOK = (try? result.get()) as? Bool ?? false
            thumbLoaded.fulfill()
        }
        wait(for: [thumbLoaded], timeout: 10)
        XCTAssertTrue(thumbOK)
        let thumb = try XCTUnwrap(ImageMenuBridge.picture(from: rightClick("thumb")))
        XCTAssertGreaterThan(NSBitmapImageRep(data: thumb.png)?.pixelsWide ?? 0, 0)
        withExtendedLifetime(delegate) {}
    }
}

extension ImageMenuBridgeTests {
    /// The three menu actions, called as the menu calls them, on a real
    /// studio web view: Download Image saves into Downloads and shows the
    /// file in Finder, Open Image in Preview hands Preview a saved copy, and
    /// Copy Image puts the picture on the pasteboard.
    func testTheMenuActionsSaveOpenAndCopyTheRightClickedPicture() throws {
        let scratch = FileManager.default.temporaryDirectory
            .appendingPathComponent("ClaylineImageMenuTests.\(UUID().uuidString)", isDirectory: true)
        let pasteboard = NSPasteboard(name: NSPasteboard.Name("ClaylineImageMenuTests.\(UUID().uuidString)"))
        let saved = (
            ImageMenuBridge.pasteboard, ImageMenuBridge.downloadsFolder, ImageMenuBridge.previewFolder,
            ImageMenuBridge.openInPreview, ImageMenuBridge.showInFinder
        )
        defer {
            (ImageMenuBridge.pasteboard, ImageMenuBridge.downloadsFolder, ImageMenuBridge.previewFolder,
             ImageMenuBridge.openInPreview, ImageMenuBridge.showInFinder) = saved
            pasteboard.releaseGlobally()
            try? FileManager.default.removeItem(at: scratch)
        }
        let downloads = scratch.appendingPathComponent("Downloads", isDirectory: true)
        let previewFolder = scratch.appendingPathComponent("Preview", isDirectory: true)
        ImageMenuBridge.pasteboard = pasteboard
        ImageMenuBridge.downloadsFolder = { downloads }
        ImageMenuBridge.previewFolder = previewFolder
        var shown: URL?
        var previewed: URL?
        let finder = expectation(description: "shown in Finder")
        let preview = expectation(description: "opened in Preview")
        ImageMenuBridge.showInFinder = { shown = $0; finder.fulfill() }
        ImageMenuBridge.openInPreview = { previewed = $0; preview.fulfill() }

        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.addUserScript(ImageMenuBridge.userScript())
        let webView = StudioWebView(frame: NSRect(x: 0, y: 0, width: 200, height: 200), configuration: configuration)
        let loaded = expectation(description: "loaded")
        let delegate = LoadDelegate { loaded.fulfill() }
        webView.navigationDelegate = delegate
        webView.loadHTMLString(
            "<button type=\"button\" title=\"12 Leaf Burst\"><img id=\"pic\" alt=\"\" src=\"\(dataURL)\"></button>",
            baseURL: nil
        )
        wait(for: [loaded], timeout: 10)
        let clicked = expectation(description: "right-clicked")
        webView.evaluateJavaScript(
            "document.getElementById('pic').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true }))"
        ) { _, _ in clicked.fulfill() }
        wait(for: [clicked], timeout: 10)

        webView.downloadContextImage(nil)
        wait(for: [finder], timeout: 10)
        let downloaded = try XCTUnwrap(shown)
        XCTAssertEqual(downloaded.deletingLastPathComponent().standardizedFileURL, downloads.standardizedFileURL)
        XCTAssertEqual(downloaded.lastPathComponent, "12 Leaf Burst.png")
        XCTAssertEqual(NSBitmapImageRep(data: try Data(contentsOf: downloaded))?.pixelsWide, 3)

        webView.openContextImageInPreview(nil)
        wait(for: [preview], timeout: 10)
        let opened = try XCTUnwrap(previewed)
        XCTAssertEqual(opened.deletingLastPathComponent().standardizedFileURL, previewFolder.standardizedFileURL)
        XCTAssertEqual(NSBitmapImageRep(data: try Data(contentsOf: opened))?.pixelsHigh, 2)

        webView.copyContextImage(nil)
        // Answers come back in order: once this one is in, the copy has run.
        let settled = expectation(description: "settled")
        webView.evaluateJavaScript("0") { _, _ in settled.fulfill() }
        wait(for: [settled], timeout: 10)
        XCTAssertEqual(Set(pasteboard.pasteboardItems?.first?.types ?? []), [.png, .tiff])
        withExtendedLifetime(delegate) {}
    }
}

private final class LoadDelegate: NSObject, WKNavigationDelegate {
    private let onLoad: () -> Void
    init(_ onLoad: @escaping () -> Void) { self.onLoad = onLoad }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { onLoad() }
}
