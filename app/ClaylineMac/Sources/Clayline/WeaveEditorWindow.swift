import AppKit
import WebKit

/// Shape Maker and the surface editors move the document's web view
/// into a sheet and back without reloading or opening a second job.
@MainActor
final class WeaveStudioHost: NSView {
    let studio: WKWebView

    init(_ studio: WKWebView) {
        self.studio = studio
        super.init(frame: studio.frame)
        restore()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("Not a nib view") }

    func restore() {
        subviews.forEach { $0.removeFromSuperview() }
        studio.frame = bounds
        studio.autoresizingMask = [.width, .height]
        addSubview(studio)
    }
}

/// AppKit can disable a sheet's standard close button. Route a Close Window
/// action through the current editor even when the button is unavailable.
@MainActor
private final class WeaveEditorPanel: NSPanel {
    override func performClose(_ sender: Any?) {
        guard let editor = delegate as? WeaveEditorWindow else {
            super.performClose(sender)
            return
        }
        _ = editor.windowShouldClose(self)
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if event.modifierFlags.intersection([.command, .option, .control, .shift]) == .command {
            switch event.charactersIgnoringModifiers {
            case "w":
                performClose(self)
                return true
            case "q":
                WeaveEditorWindow.requestQuit()
                return true
            default: break
            }
        }
        return super.performKeyEquivalent(with: event)
    }
}

@MainActor
final class WeaveEditorWindow: NSObject, NSWindowDelegate {
    static let handler = "claylineWeaves"

    enum Editor: String {
        case shapeMaker = "shapemaker"
        case weave, tessellations, images

        var title: String {
            switch self {
            case .shapeMaker: "Shape Maker"
            case .images: "Edit Images"
            case .weave, .tessellations: "Edit Weaves"
            }
        }
        var presentScript: String {
            self == .shapeMaker
                ? "return window.claylineShapeMaker.present()"
                : "return window.claylineSurfaceEditor.present(mode)"
        }
        var closeScript: String {
            self == .shapeMaker
                ? "window.claylineShapeMaker.close()"
                : "window.claylineSurfaceEditor.close()"
        }
    }

    enum Command: Equatable {
        case open(Editor), close, navigation

        init?(_ action: String) {
            switch action {
            case "close": self = .close
            case "navigation": self = .navigation
            default:
                guard let editor = Editor(rawValue: action) else { return nil }
                self = .open(editor)
            }
        }
    }

    private weak var holder: WeaveStudioHost?
    private var ticket: UUID?
    private var sheet: NSPanel?
    private var activeEditor: Editor?
    private var quitting = false

    /// The standard terminate: action is unavailable while a document sheet
    /// is attached. Keep the editor alive if the artist changes their mind.
    static func requestQuit() {
        if !requestQuitFromEditor() { terminateAfterEvent() }
    }

    static func requestQuitFromEditor() -> Bool {
        guard let editor = NSApp.windows.compactMap({
            ($0 as? WeaveEditorPanel)?.delegate as? WeaveEditorWindow
        }).first else { return false }
        editor.confirmQuit()
        return true
    }

    private static func terminateAfterEvent() {
        // Termination waits for the engine's reply on the main queue.
        // Start from the run loop, outside the sheet completion handler.
        NSApp.perform(#selector(NSApplication.terminate(_:)), with: nil, afterDelay: 0)
    }

    private func confirmQuit() {
        guard !quitting, let sheet, sheet.attachedSheet == nil else { return }
        if activeEditor != .shapeMaker {
            // Done commits live surface edits into the project. Review it
            // through the ordinary quit path once the sheet is down.
            quitting = true
            closeEditor(sheet)
            return
        }
        confirmDiscardDraft(quitting: true)
    }

    private func confirmDiscardDraft(quitting: Bool) {
        guard let sheet, sheet.attachedSheet == nil else { return }
        let alert = NSAlert()
        alert.messageText = "Discard your Shape Maker draft?"
        alert.informativeText = "To keep the shape, choose Keep Editing, then Done to add it to your project."
        alert.addButton(withTitle: "Keep Editing").keyEquivalent = "\r"
        alert.addButton(withTitle: "Discard Draft").hasDestructiveAction = true
        alert.beginSheetModal(for: sheet) { [weak self, weak sheet] response in
            guard let self, let sheet, self.sheet === sheet, response == .alertSecondButtonReturn else { return }
            self.quitting = quitting
            self.closeEditor(sheet)
        }
    }

    func close(from studio: WKWebView) {
        if holder?.studio === studio { dismiss() }
    }

    func open(_ editor: Editor, from studio: WKWebView) {
        guard let host = studio.superview as? WeaveStudioHost,
              let owner = host.window, owner.attachedSheet == nil,
              ticket == nil, sheet == nil else { return }
        holder = host
        let id = UUID()
        ticket = id

        // Freeze the window underneath only for the life of the sheet.
        // A snapshot is never saved and is never used as geometry.
        studio.takeSnapshot(with: nil) { [weak self, weak host, weak owner] image, _ in
            guard let self, self.ticket == id else { return }
            self.ticket = nil
            guard let host, let owner, host.window === owner, owner.attachedSheet == nil else { return }
            self.present(editor, over: owner, host: host, backdrop: image)
        }
    }

    private func present(_ editor: Editor, over owner: NSWindow,
                         host: WeaveStudioHost, backdrop: NSImage?) {
        let studio = host.studio
        let width = max(980, min(1440, host.bounds.width - 42))
        let height = max(620, min(960, host.bounds.height - 44))
        let panel = WeaveEditorPanel(
            contentRect: NSRect(x: 0, y: 0, width: width, height: height),
            styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false
        )
        panel.title = editor.title
        panel.contentMinSize = NSSize(width: 960, height: 600)
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        panel.delegate = self
        sheet = panel
        activeEditor = editor

        let still = NSImageView(frame: host.bounds)
        still.autoresizingMask = [.width, .height]
        still.image = backdrop
        still.imageScaling = .scaleAxesIndependently
        studio.removeFromSuperview()
        host.addSubview(still)
        if let content = panel.contentView {
            studio.frame = content.bounds
            content.addSubview(studio)
        }
        owner.beginSheet(panel) { [weak self, weak panel] _ in
            guard let self, let panel, self.sheet === panel else { return }
            self.restore()
        }
        panel.makeFirstResponder(studio)
        studio.callAsyncJavaScript(
            editor.presentScript,
            arguments: ["mode": editor.rawValue], in: nil, in: .page
        ) { [weak self, weak panel] result in
            guard let self, let panel, self.sheet === panel else { return }
            if case .success(let value) = result, value as? Bool == true { return }
            self.dismiss()
        }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        guard sender === sheet, let editor = activeEditor else { return true }
        if editor == .shapeMaker {
            holder?.studio.evaluateJavaScript("window.claylineShapeMaker.hasChanges()") {
                [weak self, weak sender] value, _ in
                guard let self, let sender, self.sheet === sender else { return }
                if value as? Bool == false { self.closeEditor(sender) }
                else { self.confirmDiscardDraft(quitting: false) }
            }
        } else {
            closeEditor(sender)
        }
        return false
    }

    private func closeEditor(_ sender: NSWindow) {
        guard let editor = activeEditor else { return }
        holder?.studio.evaluateJavaScript(editor.closeScript) {
            [weak self, weak sender] _, error in
            if error != nil, self?.sheet === sender { self?.quitting = false }
        }
    }

    private func dismiss() {
        ticket = nil
        guard let panel = sheet else { return }
        if let owner = panel.sheetParent { owner.endSheet(panel) }
        else { restore() }
    }

    private func restore() {
        sheet?.delegate = nil
        sheet?.orderOut(nil)
        sheet = nil
        activeEditor = nil
        if let host = holder {
            host.studio.removeFromSuperview()
            host.restore()
            host.window?.makeFirstResponder(host.studio)
        }
        holder = nil
        if quitting {
            quitting = false
            Self.terminateAfterEvent()
        }
    }

    func invalidate() {
        ticket = nil
        if let panel = sheet { panel.sheetParent?.endSheet(panel) }
        restore()
    }
}
