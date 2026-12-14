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
