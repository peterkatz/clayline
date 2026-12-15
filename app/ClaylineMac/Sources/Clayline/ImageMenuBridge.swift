import AppKit
import WebKit

/// Right-clicking a picture in the studio, such as a card in the Mesh image
/// browser, brings up WebKit's own menu. Three of its items failed here
/// (Pete, 2026-12-03):
///
/// - Open Image in New Window asks for a new web window, which the shell
///   refuses on purpose (`createWebViewWith` answers nil), so nothing opened.
/// - Download Image hands its download to a WebKit hook the shell has no
///   public way to answer, so the download went nowhere.
/// - WebKit's Copy Image writes TIFF beside HTML and a web archive whose
///   `<img>` points at the picture's address on the local engine. That
///   address needs the shell's private session cookie and changes every
///   launch, so anything that pastes the HTML shows a picture it cannot load.
///
/// The shell answers all three itself, with the picture exactly as the page
/// shows it. Open Image in New Window becomes Open Image in Preview (Pete
/// found a bare window of its own no use); Download Image saves the picture
/// in Downloads and shows it in Finder; Copy Image copies PNG and TIFF only.
/// The shell never passes the picture's address on; it asks the page for the
/// picture it already drew. Every other item in the menu stays WebKit's.
enum ImageMenuBridge {
    static let copyImageIdentifier = "WKMenuItemIdentifierCopyImage"
    static let openImageIdentifier = "WKMenuItemIdentifierOpenImageInNewWindow"
    static let downloadImageIdentifier = "WKMenuItemIdentifierDownloadImage"
    static let openInPreviewTitle = "Open Image in Preview"

    /// Where Copy Image writes. Tests point it at a private pasteboard.
    @MainActor static var pasteboard: NSPasteboard = .general
    /// Where Download Image saves.
    @MainActor static var downloadsFolder: () -> URL? = {
        FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
    }
    /// Where a picture waits for Preview to open it.
    @MainActor static var previewFolder: URL = FileManager.default.temporaryDirectory
        .appendingPathComponent("Clayline Pictures", isDirectory: true)
    @MainActor static var openInPreview: (URL) -> Void = { file in
        let workspace = NSWorkspace.shared
        if let preview = workspace.urlForApplication(withBundleIdentifier: "com.apple.Preview") {
            workspace.open([file], withApplicationAt: preview, configuration: NSWorkspace.OpenConfiguration())
        } else {
            workspace.open(file)
        }
    }
    @MainActor static var showInFinder: (URL) -> Void = { file in
        NSWorkspace.shared.activateFileViewerSelecting([file])
    }

    /// Notes the picture under each right-click, before the menu opens, and
    /// hands it over as PNG when the shell asks.
    static let userScriptSource = """
    (() => {
      let picture = null;
      document.addEventListener("contextmenu", (event) => {
        picture = event.target instanceof HTMLImageElement ? event.target : null;
      }, true);
      Object.defineProperty(window, "claylineContextImage", {
        value: Object.freeze({
          take() {
            const image = picture;
            if (!image || !image.isConnected || !image.complete || !image.naturalWidth) return null;
            try {
              const canvas = document.createElement("canvas");
              canvas.width = image.naturalWidth;
              canvas.height = image.naturalHeight;
              canvas.getContext("2d").drawImage(image, 0, 0);
              const titled = image.closest("[title]");
              const name = (image.alt || (titled && titled.title) || "").trim();
              return { name, png: canvas.toDataURL("image/png") };
            } catch (error) {
              return null;
            }
          }
        })
      });
    })();
    """

    static let takeScript =
        "window.claylineContextImage ? window.claylineContextImage.take() : null"

    static func userScript() -> WKUserScript {
        WKUserScript(source: userScriptSource, injectionTime: .atDocumentStart, forMainFrameOnly: true)
    }

    struct Picture: Equatable {
        let name: String
        let png: Data
    }

    /// The page's answer to `takeScript`, or nil when it had no picture.
    static func picture(from value: Any?) -> Picture? {
        guard let answer = value as? [String: Any],
              let url = answer["png"] as? String
        else { return nil }
        let prefix = "data:image/png;base64,"
        guard url.hasPrefix(prefix),
              let png = Data(base64Encoded: String(url.dropFirst(prefix.count))),
              !png.isEmpty
        else { return nil }
        let name = (answer["name"] as? String)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return Picture(name: name.isEmpty ? "Image" : name, png: png)
    }

    /// Points WebKit's three picture items at the shell's own actions.
    static func takeOver(
        _ menu: NSMenu,
        target: AnyObject,
        copy: Selector,
        openInPreview: Selector,
        download: Selector
    ) {
        for item in menu.items {
            switch item.identifier?.rawValue {
            case copyImageIdentifier:
                item.target = target
                item.action = copy
            case openImageIdentifier:
                item.title = openInPreviewTitle
                item.target = target
                item.action = openInPreview
            case downloadImageIdentifier:
                item.target = target
                item.action = download
            default:
                break
            }
        }
    }

    /// Puts the picture on the pasteboard as PNG and TIFF and nothing else,
    /// so whatever it is pasted into receives a picture, never an address.
    @discardableResult
    static func copy(_ picture: Picture, to pasteboard: NSPasteboard) -> Bool {
        guard let image = NSImage(data: picture.png) else { return false }
        let item = NSPasteboardItem()
        item.setData(picture.png, forType: .png)
        if let tiff = image.tiffRepresentation {
            item.setData(tiff, forType: .tiff)
        }
        pasteboard.clearContents()
        return pasteboard.writeObjects([item])
    }

    /// The picture's name as a file name: no slashes, colons or control
    /// characters, no leading dot, at most 80 characters.
    static func fileStem(for name: String) -> String {
        var stem = ""
        for scalar in name.unicodeScalars {
            let unsafe = CharacterSet.controlCharacters.contains(scalar) || scalar == "/" || scalar == ":"
            stem.unicodeScalars.append(unsafe ? " " : scalar)
        }
        stem = stem.split(separator: " ", omittingEmptySubsequences: true).joined(separator: " ")
        stem = stem.trimmingCharacters(in: CharacterSet(charactersIn: ". "))
        if stem.count > 80 {
            stem = String(stem.prefix(80)).trimmingCharacters(in: CharacterSet(charactersIn: ". "))
        }
        return stem.isEmpty ? "Image" : stem
    }

    /// Writes the picture into `folder` as `<name>.png`, or `<name> 2.png`
    /// and so on when that name is taken. Never writes over a file.
    static func save(_ picture: Picture, in folder: URL) throws -> URL {
        let files = FileManager.default
        try files.createDirectory(at: folder, withIntermediateDirectories: true)
        let stem = fileStem(for: picture.name)
        var number = 1
        while true {
            let name = number == 1 ? "\(stem).png" : "\(stem) \(number).png"
            let file = folder.appendingPathComponent(name, isDirectory: false)
            if !files.fileExists(atPath: file.path) {
                do {
                    try picture.png.write(to: file, options: .withoutOverwriting)
                    return file
                } catch CocoaError.fileWriteFileExists {
                    // Taken between the look and the write: try the next name.
                }
            }
            number += 1
        }
    }
}

/// The studio's web view: WebKit's, with the picture menu answered by the shell.
final class StudioWebView: WKWebView {
    // Reload is a browser action that can discard unsaved studio work. Match
    // the WebKit identifier and the standard selectors in every UI language.
    static func removeReload(from menu: NSMenu) {
        let reloadItems = menu.items.filter {
            $0.identifier?.rawValue == "WKMenuItemIdentifierReload"
                || $0.action == NSSelectorFromString("reload:")
                || $0.action == NSSelectorFromString("reloadFromOrigin:")
        }
        guard !reloadItems.isEmpty else { return }
        for item in reloadItems { menu.removeItem(item) }
        // WebKit normally follows Reload with a separator, even when it
        // was the only command on the menu.
        for i in menu.items.indices.reversed() where menu.items[i].isSeparatorItem {
            if i == 0 || i == menu.numberOfItems - 1 || menu.items[i - 1].isSeparatorItem {
                menu.removeItem(at: i)
            }
        }
    }

    override func willOpenMenu(_ menu: NSMenu, with event: NSEvent) {
        super.willOpenMenu(menu, with: event)
        Self.removeReload(from: menu)
        ImageMenuBridge.takeOver(
            menu,
            target: self,
            copy: #selector(copyContextImage(_:)),
            openInPreview: #selector(openContextImageInPreview(_:)),
            download: #selector(downloadContextImage(_:))
        )
    }

    @objc func copyContextImage(_ sender: Any?) {
        takeContextImage { picture in
            guard let picture, ImageMenuBridge.copy(picture, to: ImageMenuBridge.pasteboard) else {
                NSSound.beep()
                return
            }
        }
    }

    @objc func openContextImageInPreview(_ sender: Any?) {
        takeContextImage { picture in
            guard let picture,
                  let file = try? ImageMenuBridge.save(picture, in: ImageMenuBridge.previewFolder)
            else {
                NSSound.beep()
                return
            }
            ImageMenuBridge.openInPreview(file)
        }
    }

    @objc func downloadContextImage(_ sender: Any?) {
        takeContextImage { picture in
            guard let picture,
                  let folder = ImageMenuBridge.downloadsFolder(),
                  let file = try? ImageMenuBridge.save(picture, in: folder)
            else {
                NSSound.beep()
                return
            }
            ImageMenuBridge.showInFinder(file)
        }
    }

    private func takeContextImage(_ done: @escaping @MainActor (ImageMenuBridge.Picture?) -> Void) {
        evaluateJavaScript(ImageMenuBridge.takeScript) { value, _ in
            done(ImageMenuBridge.picture(from: value))
        }
    }
}
