import AppKit
import Combine
import Foundation
import WebKit

@MainActor
final class WebActions: ObservableObject {
    nonisolated static let maximumSVGBytes = 8 * 1_024 * 1_024
    nonisolated static let maximumMeshBytes = 64 * 1_024 * 1_024
    nonisolated static let maximumProjectBytes = 96 * 1_024 * 1_024
    nonisolated static let maximumPrintFileBytes = 128 * 1_024 * 1_024

    /// The most the shell hands the page of each kind of file, from Finder,
    /// the Dock and File → Open Recent alike. One table, so an open panel
    /// never puts on the list a file the menu could not open again.
    nonisolated static func maximumBytes(for kind: ClaylineDocumentKind) -> Int {
        switch kind {
        case .svg: maximumSVGBytes
        case .mesh: maximumMeshBytes
        case .project: maximumProjectBytes
        case .printFile: maximumPrintFileBytes
        }
    }

    /// Whether File → Open Recent could open this file again: a kind the
    /// shell hands over, no larger than that kind's bound. A file that cannot
    /// be measured is left off.
    nonisolated static func reopenRouteCanCarry(_ url: URL) -> Bool {
        guard let kind = ClaylineFileTypes.kind(for: url),
              let size = try? url.resolvingSymlinksInPath()
                .resourceValues(forKeys: [.fileSizeKey]).fileSize
        else {
            return false
        }
        return size <= maximumBytes(for: kind)
    }

    /// An SVG's text the way the page's own picker reads it (Blob.text()):
    /// UTF-8, with a byte that is not replaced rather than refused and a
    /// leading byte-order mark dropped. So a drawing that opens from the
    /// picker opens from Finder and File → Open Recent too.
    nonisolated static func svgText(from data: Data) -> String {
        var text = String(decoding: data, as: UTF8.self)
        if text.unicodeScalars.first == "\u{FEFF}" {
            text.unicodeScalars.removeFirst()
        }
        return text
    }

    @Published private(set) var isReady = false
    /// File → Open Recent. The menu watches it itself.
    let recentFiles: RecentFilesStore
    lazy var navigationSettings = NavigationSettingsWindow()
    var onMeshSelected: ((URL) -> Void)?
    /// The project the page has just taken, so the shell can remember the
    /// folder and put the name in the window title.
    var onProjectOpened: ((URL) -> Void)?
    var hasPendingImports: Bool { !pendingImports.isEmpty }
    private weak var webView: WKWebView?
    /// The studio's own window. A sheet or a project's name for the studio
    /// goes here even while the Recent Files window is in front.
    var studioWindow: NSWindow? { webView?.window }
    private var pendingImports: [ClaylineImportSelection] = []
    /// Where each imported design was read from, so an edit can be written back
    /// over the artist's own file instead of copied into Downloads.
    private var svgSources = SVGSourceIndex()

    init(recentFiles: RecentFilesStore? = nil) {
        self.recentFiles = recentFiles ?? RecentFilesStore()
    }

    func attach(_ webView: WKWebView) {
        self.webView = webView
        isReady = false
    }

    func markReady() {
        isReady = true
        navigationSettings.preferences.attach(webView)
        let queued = pendingImports
        pendingImports = []
        queued.forEach(deliver)
    }

    func detach(_ webView: WKWebView) {
        guard self.webView === webView else { return }
        self.webView = nil
        isReady = false
        onMeshSelected = nil
        onProjectOpened = nil
    }

    func openDocuments() {
        guard isReady else { return }
        webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.open()")
    }

    /// Whether this copy of the app carries the example drawings. Looked up
    /// each time it is asked, never kept.
    var hasGallery: Bool { ClaylineGallery.bundledURL() != nil }

    func openGallery() {
        guard isReady else { return }
        webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.openGallery()")
    }

    func saveGCode() {
        guard isReady else { return }
        webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.exportGcode()")
    }

    func saveMesh() {
        guard isReady else { return }
        webView?.evaluateJavaScript("document.body.dataset.claylineMode === 'weave'") { [weak self] value, _ in
            guard let self else { return }
            guard (value as? Bool) == true else {
                self.webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.exportMesh()")
                return
            }
            let choice = NSAlert()
            choice.messageText = "Export Mesh"
            choice.informativeText = "Printed coils saves the shape as it will print, with every layer line. Designed surface saves the smooth shape with your Weaves and Images on it, and no layer lines."
            choice.addButton(withTitle: "Printed coils…")
            choice.addButton(withTitle: "Designed surface…")
            choice.addButton(withTitle: "Cancel")
            switch choice.runModal() {
            case .alertFirstButtonReturn:
                self.webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.exportMesh()")
            case .alertSecondButtonReturn:
                self.saveDesignedSurface()
            default:
                break
            }
        }
    }

    func saveDesignedSurface() {
        guard isReady else { return }
        webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.exportDesignedSurface()")
    }

    func openProject() {
        guard isReady else { return }
        webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.openProject()")
    }

    func saveProject() {
        guard isReady else { return }
        webView?.evaluateJavaScript("window.claylineDesktop && window.claylineDesktop.saveProject()")
    }

    /// Edit → Undo: one step of the studio's history, or the native text undo
    /// when the page says focus is in free text.
    func undo() {
        stepHistory(.undo)
    }

    /// Edit → Redo, the same way.
    func redo() {
        stepHistory(.redo)
    }

    /// How a free-text field gets its own undo: the stock Edit menu action,
    /// sent up the responder chain from what has focus in the window named,
    /// or in the window in front when none is. Replaceable so the bridge can
    /// be tested.
    var performNativeHistory: @MainActor (HistoryMenuBridge.Direction, NSWindow?) -> Void = { direction, window in
        HistoryMenuBridge.performNative(direction, in: window)
    }

    /// The window in front, which Edit → Undo is meant for. Replaceable so a
    /// test can put another window in front of the studio.
    var frontWindow: @MainActor () -> NSWindow? = { NSApp?.keyWindow }

    private func stepHistory(_ direction: HistoryMenuBridge.Direction) {
        guard isReady, let webView else { return }
        // Another window in front, such as Recent Files with its search, or a
        // sheet over the studio: Command-Z takes back typing there and never
        // a step of the design behind it.
        if let front = frontWindow(), front !== webView.window {
            performNativeHistory(direction, front)
            return
        }
        webView.evaluateJavaScript(HistoryMenuBridge.script(for: direction)) { [weak self] value, _ in
            guard HistoryMenuBridge.outcome(of: value) == .nativeText else { return }
            Task { @MainActor [weak self] in
                self?.performNativeHistory(direction, nil)
            }
        }
    }

    /// A file an open panel has just handed the page goes on File → Open
    /// Recent; so does a project once it is saved.
    func noteRecentFile(_ url: URL) {
        recentFiles.note(url)
    }

    /// File → Open Recent and the Recent Files window: the file opens
    /// exactly as if it had been chosen again, and goes back to the top of
    /// the list once it has. One that is gone is said so and leaves the
    /// list. Returns whether the file was there to open.
    @discardableResult
    func openRecent(_ url: URL) -> Bool {
        guard let file = recentFiles.fileToReopen(url) else {
            presentMissingRecentFile(url)
            return false
        }
        importDocuments([file])
        return true
    }

    /// How a recent file that is gone is reported. Replaceable so the menu
    /// can be tested without a dialog.
    var reportMissingRecentFile: (@MainActor (URL) -> Void)?

    func importDocuments(_ urls: [URL]) {
        guard let selection = ClaylineFileTypes.importSelection(from: urls) else { return }
        guard isReady, webView != nil else {
            pendingImports.append(selection)
            return
        }
        deliver(selection)
    }

    private func deliver(_ selection: ClaylineImportSelection) {
        switch selection.kind {
        case .svg:
            importSVGs(selection.urls)
        case .mesh:
            if let url = selection.urls.first {
                onMeshSelected?(url)
                importMesh(url)
            }
        case .project:
            if let url = selection.urls.first {
                importProject(url)
            }
        case .printFile:
            if let url = selection.urls.first {
                importPrintFile(url)
            }
        }
        if selection.ignoredCount > 0 {
            presentIgnoredFilesNotice(selection)
        }
    }

    /// The file a design was imported from, by the name the page knows it by.
    func svgSourceURL(named name: String) -> URL? { svgSources.url(named: name) }

    func saveSVGOverOriginal(name: String, svg: String) -> SVGSaveOutcome {
        SVGSaver.saveOverOriginal(name: name, svg: svg, in: svgSources)
    }

    /// Hand the result back to the page, which is still showing "Saving…".
    func reportSVGSaveResult(_ json: String) {
        guard isReady else { return }
        webView?.evaluateJavaScript(
            "window.claylineDesktop && window.claylineDesktop.svgSaveResult(\(json))"
        )
    }

    /// Hand the save panel's outcome back to the page, which is still showing
    /// "Saving project…". A cancelled panel carries no reason and simply
    /// clears that line.
    func reportProjectSaveResult(ok: Bool, name: String?) {
        guard isReady else { return }
        let payload: [String: Any] = ["ok": ok, "name": name ?? NSNull()]
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8)
        else { return }
        webView?.evaluateJavaScript(
            "window.claylineDesktop && window.claylineDesktop.projectSaveResult(\(json))"
        )
    }

    /// Tessellations asked for a folder to save its tiles into: the page's
    /// folder box takes the one the panel answered.
    func reportChosenFolder(_ url: URL) {
        guard isReady else { return }
        let payload: [String: Any] = ["path": url.path]
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8)
        else { return }
        webView?.evaluateJavaScript(
            "window.claylineDesktop && window.claylineDesktop.folderChosen(\(json))"
        )
    }

    /// A project has been read through and is on the bed: the one way the
    /// shell hears it, whether the file came from the Open panel, Finder, or
    /// a menu. The folder, the window title and File → Open Recent follow
    /// from here.
    func projectWasOpened(at url: URL) {
        recentFiles.note(url)
        onProjectOpened?(url)
    }

    private func importSVGs(_ urls: [URL]) {
        guard isReady, let webView else { return }

        let maximumBytes = Self.maximumBytes(for: .svg)
        var read: [URL] = []
        let files = urls.compactMap { url -> [String: String]? in
            guard let data = Self.readBoundedBinaryFile(url, maximumBytes: maximumBytes) else {
                return nil
            }
            // Recorded before the page is told about it, because the page will
            // ask to save by this same name and only the shell knows the path.
            svgSources.remember(url)
            read.append(url)
            return ["name": url.lastPathComponent, "svg": Self.svgText(from: data)]
        }
        // Not one drawing could be read: say so, rather than a menu item or a
        // Finder open that does nothing.
        guard !files.isEmpty else {
            presentImportFailure(.svg)
            return
        }
        guard let data = try? JSONSerialization.data(withJSONObject: files),
              let json = String(data: data, encoding: .utf8)
        else {
            return
        }
        webView.evaluateJavaScript("window.claylineDesktop.importFiles(\(json))")
        read.forEach { recentFiles.note($0) }
    }

    func restoreMesh(_ url: URL) {
        importMesh(url, showFailure: false)
    }

    private func importMesh(_ url: URL, showFailure: Bool = true) {
        guard isReady,
              let webView,
              ClaylineFileTypes.kind(for: url) == .mesh
        else {
            return
        }

        let filename = url.lastPathComponent
        let maximumBytes = Self.maximumBytes(for: .mesh)
        Task { @MainActor [weak self, weak webView] in
            let base64 = await Task.detached(priority: .userInitiated) {
                Self.readBoundedBinaryFile(url, maximumBytes: maximumBytes)?
                    .base64EncodedString()
            }.value
            guard let self,
                  let webView,
                  self.isReady,
                  self.webView === webView
            else {
                return
            }
            guard let base64 else {
                if showFailure {
                    self.presentImportFailure(.mesh)
                }
                return
            }

            // Passing the payload as a WebKit argument avoids interpolating a
            // local filename or megabytes of encoded data into executable
            // source. JavaScript decodes the bounded bytes into one File and
            // posts the same octet-stream body as browser drag-and-drop.
            let payload: [String: Any] = [
                "name": filename,
                "base64": base64,
            ]
            do {
                let accepted = try await webView.callAsyncJavaScript(
                    "return window.claylineDesktop && window.claylineDesktop.importMesh(payload)",
                    arguments: ["payload": payload],
                    in: nil,
                    contentWorld: .page
                ) as? Bool
                if accepted == true {
                    self.recentFiles.note(url)
                } else if showFailure {
                    self.presentImportFailure(.mesh)
                }
            } catch {
                if showFailure {
                    self.presentImportFailure(.mesh)
                }
            }
        }
    }

    /// Finder, the menu, and the open panel all hand a project over as bytes
    /// the page reads for itself. Bounded and passed as a WebKit argument,
    /// exactly like a mesh, so no filename or payload is ever interpolated
    /// into executable source.
    private func importProject(_ url: URL) {
        guard isReady,
              let webView,
              ClaylineFileTypes.kind(for: url) == .project
        else {
            return
        }

        let filename = url.lastPathComponent
        let maximumBytes = Self.maximumBytes(for: .project)
        Task { @MainActor [weak self, weak webView] in
            let base64 = await Task.detached(priority: .userInitiated) {
                Self.readBoundedBinaryFile(url, maximumBytes: maximumBytes)?
                    .base64EncodedString()
            }.value
            guard let self,
                  let webView,
                  self.isReady,
                  self.webView === webView
            else {
                return
            }
            guard let base64 else {
                self.presentImportFailure(.project)
                return
            }

            let payload: [String: Any] = [
                "name": filename,
                "base64": base64,
            ]
            do {
                let accepted = try await webView.callAsyncJavaScript(
                    "return window.claylineDesktop && window.claylineDesktop.importProject(payload)",
                    arguments: ["payload": payload],
                    in: nil,
                    contentWorld: .page
                ) as? Bool
                if accepted == true {
                    self.projectWasOpened(at: url)
                } else {
                    self.presentImportFailure(.project)
                }
            } catch {
                self.presentImportFailure(.project)
            }
        }
    }

    nonisolated static func readBoundedBinaryFile(_ url: URL, maximumBytes: Int) -> Data? {
        guard maximumBytes >= 0,
              let handle = try? FileHandle(forReadingFrom: url)
        else {
            return nil
        }
        defer { try? handle.close() }

        var data = Data()
        let chunkSize = 1_024 * 1_024
        do {
            while data.count <= maximumBytes {
                let remainingWithSentinel = maximumBytes - data.count + 1
                let next = try handle.read(upToCount: min(chunkSize, remainingWithSentinel)) ?? Data()
                if next.isEmpty { break }
                data.append(next)
            }
        } catch {
            return nil
        }
        return data.count <= maximumBytes ? data : nil
    }

    /// A print file from Finder, the Dock or File → Open Recent goes to Weave
    /// as bytes, bounded and passed as a WebKit argument exactly like a mesh.
    /// The page then reads it as its Model box reads one: a file Clayline
    /// wrote brings back its whole job, another slicer's is rebuilt into a
    /// form.
    private func importPrintFile(_ url: URL) {
        guard isReady,
              let webView,
              ClaylineFileTypes.kind(for: url) == .printFile
        else {
            return
        }

        let filename = url.lastPathComponent
        let maximumBytes = Self.maximumBytes(for: .printFile)
        Task { @MainActor [weak self, weak webView] in
            let base64 = await Task.detached(priority: .userInitiated) {
                Self.readBoundedBinaryFile(url, maximumBytes: maximumBytes)?
                    .base64EncodedString()
            }.value
            guard let self,
                  let webView,
                  self.isReady,
                  self.webView === webView
            else {
                return
            }
            guard let base64 else {
                self.presentImportFailure(.printFile)
                return
            }

            let payload: [String: Any] = [
                "name": filename,
                "base64": base64,
            ]
            do {
                let accepted = try await webView.callAsyncJavaScript(
                    "return window.claylineDesktop && window.claylineDesktop.importPrintFile(payload)",
                    arguments: ["payload": payload],
                    in: nil,
                    contentWorld: .page
                ) as? Bool
                if accepted == true {
                    self.recentFiles.note(url)
                } else {
                    self.presentImportFailure(.printFile)
                }
            } catch {
                self.presentImportFailure(.printFile)
            }
        }
    }

    private func presentIgnoredFilesNotice(_ selection: ClaylineImportSelection) {
        let alert = NSAlert()
        alert.alertStyle = .informational
        alert.messageText = switch selection.kind {
        case .mesh: "Mesh Mode opens one mesh at a time"
        case .project: "Clayline opens one project at a time"
        case .printFile: "Mesh Mode opens one print file at a time"
        case .svg: "Some files were not opened"
        }
        let others = selection.ignoredCount == 1 ? "file" : "\(selection.ignoredCount) files"
        alert.informativeText = switch selection.kind {
        case .mesh:
            "Clayline opened the first model and left out the other \(others)."
        case .project:
            "Clayline opened the first project and left out the other \(others)."
        case .printFile:
            "Clayline opened the first print file and left out the other \(others)."
        case .svg:
            "Clayline opened the drawings it could read and left out the other \(others)."
        }
        alert.addButton(withTitle: "OK")
        if let window = webView?.window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }

    /// How a file the shell could not hand the page is reported. Replaceable
    /// so a test can see it without a dialog.
    var reportImportFailure: (@MainActor (ClaylineDocumentKind) -> Void)?

    private func presentImportFailure(_ kind: ClaylineDocumentKind) {
        if let reportImportFailure {
            reportImportFailure(kind)
            return
        }
        switch kind {
        case .svg: presentDrawingImportFailure()
        case .mesh: presentMeshImportFailure()
        case .project: presentProjectImportFailure()
        case .printFile: presentPrintFileImportFailure()
        }
    }

    private func presentDrawingImportFailure() {
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Drawing could not be opened"
        alert.informativeText = "Choose SVG drawings under 8 MB each."
        alert.addButton(withTitle: "OK")
        if let window = webView?.window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }

    private func presentProjectImportFailure() {
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Project could not be opened"
        alert.informativeText =
            "Choose one Clayline project file under 96 MB."
        alert.addButton(withTitle: "OK")
        if let window = webView?.window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }

    private func presentPrintFileImportFailure() {
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Print file could not be opened"
        alert.informativeText = "Choose one G-code file under 128 MB."
        alert.addButton(withTitle: "OK")
        if let window = webView?.window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }

    private func presentMissingRecentFile(_ url: URL) {
        if let reportMissingRecentFile {
            reportMissingRecentFile(url)
            return
        }
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "“\(url.lastPathComponent)” can’t be found."
        alert.informativeText = "It may have been moved or deleted."
        alert.addButton(withTitle: "OK")
        // On the window the file was chosen in: the Recent Files window when
        // it was chosen there, otherwise the studio.
        if let window = NSApp.keyWindow ?? webView?.window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }

    private func presentMeshImportFailure() {
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Mesh could not be opened"
        alert.informativeText = "Choose one OBJ, STL, 3MF or PLY file under 64 MB."
        alert.addButton(withTitle: "OK")
        if let window = webView?.window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }
}
