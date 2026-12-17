import AppKit
import WebKit

/// Both the red button / Command-W and application termination must wait
/// for the same review. Only the studio window owns a project. SwiftUI
/// remains responsible for the window's other delegate callbacks.
@MainActor
final class StudioCloseGuard: NSObject, NSWindowDelegate {
    private weak var studio: WKWebView?
    private weak var window: NSWindow?
    private weak var original: NSWindowDelegate?
    private var reviewing = false
    private var approved = false

    /// A review includes the gaps between prompts and the wait for a disk
    /// write. The studio can also move into an editor with its own sheets.
    var blocksAutomationEdits: Bool {
        reviewing || approved || studio?.window?.attachedSheet != nil
    }

    func attach(to studio: WKWebView) {
        detach()
        self.studio = studio
        window = studio.window
        original = window?.delegate
        window?.delegate = self
    }

    func detach() {
        if window?.delegate === self { window?.delegate = original }
        original = nil
        window = nil
        studio = nil
    }

    override func responds(to selector: Selector!) -> Bool {
        super.responds(to: selector) || original?.responds(to: selector) == true
    }

    override func forwardingTarget(for selector: Selector!) -> Any? {
        if original?.responds(to: selector) == true { return original }
        return super.forwardingTarget(for: selector)
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if approved { return original?.windowShouldClose?(sender) ?? true }
        guard !reviewing else { return false }
        Task { @MainActor [weak self, weak sender] in
            guard let self, let sender, await self.review(), self.window === sender else { return }
            self.approved = true
            sender.performClose(nil)
            self.approved = false
        }
        return false
    }

    /// Re-read after saving: the studio might have changed while the
    /// archive was being built. A choice to discard lasts for this attempt
    /// only, so cancelling a later panel leaves every project intact.
    func review() async -> Bool {
        guard let studio, let window else { return true }
        guard !reviewing, window.attachedSheet == nil else { return false }
        reviewing = true
        defer { reviewing = false }
        var discarded = Set<String>()
        do {
            while self.studio === studio {
                let result = try await studio.callAsyncJavaScript(
                    "return window.claylineDesktop.projectsBeforeClosing()",
                    arguments: [:], in: nil, contentWorld: .page
                )
                guard let projects = result as? [[String: String]] else { return false }
                guard let project = projects.first(where: { !discarded.contains($0["mode"] ?? "") })
                else { return true }
                guard let mode = project["mode"], let title = project["title"],
                      window.attachedSheet == nil else { return false }

                let alert = NSAlert()
                alert.messageText = "Save changes to your \(title) project?"
                alert.informativeText = "If you don’t save, your changes will be lost."
                alert.addButton(withTitle: "Save…")
                alert.addButton(withTitle: "Don’t Save").hasDestructiveAction = true
                alert.addButton(withTitle: "Cancel").keyEquivalent = "\u{1b}"
                switch await alert.beginSheetModal(for: window) {
                case .alertFirstButtonReturn:
                    let saved = try await studio.callAsyncJavaScript(
                        "return window.claylineDesktop.saveBeforeClosing(mode)",
                        arguments: ["mode": mode], in: nil, contentWorld: .page
                    )
                    guard saved as? Bool == true else { return false }
                case .alertSecondButtonReturn:
                    discarded.insert(mode)
                default:
                    return false
                }
            }
        } catch {
            NSLog("Could not check Clayline projects before closing: %@", error.localizedDescription)
            if self.studio === studio, window.attachedSheet == nil {
                let alert = NSAlert()
                alert.messageText = "Clayline couldn’t check your changes."
                alert.informativeText = "Save your projects with Command-S and try again."
                _ = await alert.beginSheetModal(for: window)
            }
        }
        return false
    }
}
