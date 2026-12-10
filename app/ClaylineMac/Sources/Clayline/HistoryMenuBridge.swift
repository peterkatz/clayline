import AppKit
import WebKit

/// Edit → Undo and Edit → Redo reach the studio's own history, the same steps
/// the header buttons take, through the page's `claylineDesktop` bridge.
///
/// One Command-Z must never step twice. WebKit offers a key equivalent to the
/// page first and passes it on to the menu only when the page leaves it
/// unhandled, and nothing promises AppKit will not offer it to the menu first.
/// So the shell tells the page before it loads (`claylineNativeHistoryMenu`)
/// that the menu owns Command-Z and Shift-Command-Z, and the page's own key
/// handler stands aside without handling the key. In either order the menu
/// item is then the only thing that steps, once per press.
enum HistoryMenuBridge {
    enum Direction: String {
        case undo
        case redo
    }

    enum Outcome: Equatable {
        /// The page took one step back or forward.
        case stepped
        /// There was no step to take.
        case nothingToStep
        /// Focus is in free text, which keeps its own native text undo.
        case nativeText
    }

    /// The page reads this before deciding whether its own key handler acts.
    static let ownershipFlag = "claylineNativeHistoryMenu"

    static var userScriptSource: String { "window.\(ownershipFlag) = true;" }

    static func userScript() -> WKUserScript {
        WKUserScript(
            source: userScriptSource,
            injectionTime: .atDocumentStart,
            forMainFrameOnly: true
        )
    }

    static func script(for direction: Direction) -> String {
        "window.claylineDesktop && window.claylineDesktop.\(direction.rawValue)()"
    }

    static func outcome(of value: Any?) -> Outcome {
        switch value as? String {
        case "done": return .stepped
        case "native": return .nativeText
        default: return .nothingToStep
        }
    }

    /// The stock Edit menu's own actions, for a free-text field.
    static func nativeSelector(for direction: Direction) -> Selector {
        direction == .undo ? Selector(("undo:")) : Selector(("redo:"))
    }

    /// The stock text undo or redo. With no window named it goes to the
    /// window in front, as the Edit menu sends it; with one named, it goes
    /// up from whatever has focus in that window.
    ///
    /// The stock undo puts a text field's words back without saying so, and
    /// a SwiftUI text field, such as the Recent Files search, learns its
    /// words only when told: the box would read empty while the list stayed
    /// narrowed to the old search. So the text being typed in that window is
    /// told it changed; a field that already heard hears the same words
    /// again, which changes nothing.
    @MainActor
    static func performNative(_ direction: Direction, in window: NSWindow?) {
        let action = nativeSelector(for: direction)
        guard let window else {
            _ = NSApp.sendAction(action, to: nil, from: nil)
            return
        }
        _ = (window.firstResponder ?? window).tryToPerform(action, with: nil)
        (window.firstResponder as? NSTextView)?.didChangeText()
    }
}
