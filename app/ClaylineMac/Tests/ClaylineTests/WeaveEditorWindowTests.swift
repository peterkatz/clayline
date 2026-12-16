import Testing
import WebKit
@testable import Clayline

@MainActor
struct WeaveEditorWindowTests {
    typealias Command = WeaveEditorWindow.Command

    @Test
    func allEditorCommandsAreAvailableInTheApp() {
        #expect(Command("shapemaker") == .open(.shapeMaker))
        #expect(Command("close") == .close)
        #expect(Command("other") == nil)
        #expect(Command("navigation") == .navigation)
        #expect(Command("weave") == .open(.weave))
        #expect(Command("tessellations") == .open(.tessellations))
        #expect(Command("images") == .open(.images))
        #expect(WeaveEditorWindow.Editor.images.title == "Edit Images")
    }

    @Test
    func commandQAndMenuBothLetTheArtistKeepTheShapeDraft() async throws {
        _ = NSApplication.shared
        let frame = NSRect(x: -6_000, y: -6_000, width: 1_250, height: 800)
        let owner = NSWindow(contentRect: frame, styleMask: .titled, backing: .buffered, defer: false)
        owner.isReleasedWhenClosed = false
        let view = WKWebView(frame: NSRect(origin: .zero, size: frame.size))
        let host = WeaveStudioHost(view)
        let editor = WeaveEditorWindow()
        owner.contentView = host
        defer {
            editor.invalidate()
            owner.orderOut(nil)
        }
        _ = try await view.evaluateJavaScript("""
            window.draft = 0;
            window.claylineShapeMaker = {
                present() { window.draft += 1; return true; },
                close() { window.draft = 0; }
            };
            void 0
            """)
        func settle(_ ready: () -> Bool) async throws {
            let limit = Date().addingTimeInterval(5)
            while !ready(), Date() < limit { try await Task.sleep(for: .milliseconds(20)) }
            try #require(ready())
        }
        editor.open(.shapeMaker, from: view)
        try await settle { owner.attachedSheet != nil }
        let panel = try #require(owner.attachedSheet)
        try #require(panel.delegate === editor && NSApp.windows.contains(panel))
        let commandQ = try #require(NSEvent.keyEvent(
            with: .keyDown, location: .zero, modifierFlags: .command,
            timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: panel.windowNumber,
            context: nil, characters: "q", charactersIgnoringModifiers: "q", isARepeat: false, keyCode: 12
        ))
        for useKeyboard in [true, false] {
            if useKeyboard { #expect(panel.performKeyEquivalent(with: commandQ)) }
            else { WeaveEditorWindow.requestQuit() }
            try await settle { panel.attachedSheet != nil }
            let prompt = try #require(panel.attachedSheet)
            WeaveEditorWindow.requestQuit()
            #expect(panel.attachedSheet === prompt)
            panel.endSheet(prompt, returnCode: .alertFirstButtonReturn)
            try await settle { panel.attachedSheet == nil }
            #expect(view.window === panel)
            let draft = try await view.evaluateJavaScript("window.draft") as? Int
            #expect(draft == 1)
        }
        editor.close(from: view)
        try await settle { view.superview === host }
    }

    @Test
    func eachSheetOpensAndClosesItsOwnEditor() async throws {
        let view = WKWebView()
        _ = try await view.evaluateJavaScript("""
            window.steps = [];
            window.claylineShapeMaker = {
              async present() { steps.push("shape"); return true; },
              close() { steps.push("cancel"); }
            };
            window.claylineSurfaceEditor = {
              present(mode) { steps.push(mode); return true; },
              close() { steps.push("done"); }
            };
            void 0
            """)
        for editor in [WeaveEditorWindow.Editor.shapeMaker, .weave, .tessellations, .images] {
            let opened = try await view.callAsyncJavaScript(
                editor.presentScript, arguments: ["mode": editor.rawValue],
                in: nil, contentWorld: .page
            )
            #expect(opened as? Bool == true)
            _ = try await view.evaluateJavaScript(editor.closeScript)
        }
        let steps = try await view.evaluateJavaScript("window.steps") as? [String]
        #expect(steps == ["shape", "cancel", "weave", "done", "tessellations", "done", "images", "done"])
    }
}
