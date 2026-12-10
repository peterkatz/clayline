import AppKit
import SwiftUI
import WebKit
import XCTest

@testable import Clayline

/// Show All Recent Files…: the real window, hosted off screen and driven the
/// way AppKit drives it, through the search field, the list and the
/// keyboard. Nothing here makes Clayline the app in front. A double-click and
/// the right-click menu are not driven here: clicks sent to a window off
/// screen in a test never reach the list.
///
/// The studio page is not loaded, so a file that opens waits as a pending
/// import, and a file that is no longer there is reported; each list starts
/// with missing files on top, so anything opened by mistake shows up.
@MainActor
final class RecentFilesWindowTests: XCTestCase {
    private var suites: [String] = []
    private var folders: [URL] = []
    private var windows: [NSWindow] = []

    override func tearDown() {
        windows.forEach { $0.close() }
        for suite in suites {
            UserDefaults().removePersistentDomain(forName: suite)
        }
        for folder in folders {
            try? FileManager.default.removeItem(at: folder)
        }
        windows = []
        suites = []
        folders = []
        super.tearDown()
    }

    private func isolatedStore() throws -> RecentFilesStore {
        let suite = "RecentFilesWindowTests.\(UUID().uuidString)"
        suites.append(suite)
        return RecentFilesStore(defaults: try XCTUnwrap(UserDefaults(suiteName: suite)), system: .none)
    }

    private func scratchFolder() throws -> URL {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("ClaylineRecentWindow.\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        folders.append(folder)
        return folder
    }

    private struct Hosted {
        let window: NSWindow
        let field: NSTextField
        let list: NSTableView
    }

    private func host(_ actions: WebActions, _ recents: RecentFilesStore) throws -> Hosted {
        _ = NSApplication.shared
        let window = NSWindow(
            contentRect: NSRect(x: -6_000, y: -6_000, width: 560, height: 520),
            styleMask: [.titled, .closable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.isReleasedWhenClosed = false
        window.contentView = NSHostingView(
            rootView: RecentFilesWindow(actions: actions, recentFiles: recents)
        )
        window.orderFrontRegardless()
        windows.append(window)
        let content = try XCTUnwrap(window.contentView)
        settle(until: { !self.views(NSTableView.self, in: content).isEmpty })
        let field = try XCTUnwrap(views(NSTextField.self, in: content).first(where: \.isEditable))
        let list = try XCTUnwrap(views(NSTableView.self, in: content).first)
        settle(until: { list.numberOfRows == recents.urls.count })
        return Hosted(window: window, field: field, list: list)
    }

    private func views<T: NSView>(_ type: T.Type, in view: NSView) -> [T] {
        let own: [T] = (view as? T).map { [$0] } ?? []
        return own + view.subviews.flatMap { views(type, in: $0) }
    }

    /// Lets the window catch up, until `condition` holds or ten seconds pass.
    private func settle(until condition: () -> Bool) {
        let deadline = Date().addingTimeInterval(10)
        while !condition(), Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
        }
    }

    /// Long enough for anything a key or a click set going to have happened.
    private func pause() {
        RunLoop.main.run(until: Date().addingTimeInterval(0.4))
    }

    private func press(_ keyCode: UInt16, _ characters: String, in window: NSWindow) {
        for type in [NSEvent.EventType.keyDown, .keyUp] {
            let event = NSEvent.keyEvent(
                with: type,
                location: .zero,
                modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber,
                context: nil,
                characters: characters,
                charactersIgnoringModifiers: characters,
                isARepeat: false,
                keyCode: keyCode
            )
            window.sendEvent(try! XCTUnwrap(event))
        }
    }

    private func pressReturn(in window: NSWindow) { press(36, "\r", in: window) }
    private func pressDown(in window: NSWindow) { press(125, "\u{F701}", in: window) }
    private func pressUp(in window: NSWindow) { press(126, "\u{F700}", in: window) }

    private func type(_ text: String, into field: NSTextField, in window: NSWindow) {
        _ = window.makeFirstResponder(field)
        let editor = field.currentEditor() as? NSTextView
        editor?.selectAll(nil)
        editor?.insertText(text, replacementRange: NSRange(location: NSNotFound, length: 0))
    }

    /// A list of `missing` files no longer there, newest first, above the
    /// one file that is.
    private func listWithMissingFilesOnTop(_ missing: Int) throws -> (RecentFilesStore, URL) {
        let recents = try isolatedStore()
        let real = try scratchFolder().appendingPathComponent("real.stl")
        try Data("solid real\nendsolid real\n".utf8).write(to: real)
        recents.note(real)
        for index in 1 ... missing {
            recents.note(URL(fileURLWithPath: "/Clayline tests/nowhere/missing-\(index).stl"))
        }
        return (recents, real)
    }

    func testOnlyReturnOrOpenOpensAFileAndTakingOneOffKeepsThePlace() throws {
        let (recents, _) = try listWithMissingFilesOnTop(12)
        let actions = WebActions(recentFiles: recents)
        actions.markReady()
        var reported: [String] = []
        actions.reportMissingRecentFile = { reported.append($0.lastPathComponent) }
        let hosted = try host(actions, recents)
        let window = hosted.window

        XCTAssertEqual(hosted.list.numberOfRows, 13)
        XCTAssertEqual(hosted.list.selectedRow, 0)

        // Leaving the search for the list, by a click or by Tab, opens nothing.
        XCTAssertTrue(window.makeFirstResponder(hosted.field))
        pause()
        XCTAssertTrue(window.makeFirstResponder(hosted.list))
        pause()
        XCTAssertTrue(window.makeFirstResponder(hosted.field))
        pause()
        hosted.field.currentEditor()?.doCommand(by: #selector(NSResponder.insertTab(_:)))
        pause()
        XCTAssertEqual(reported, [])
        XCTAssertFalse(actions.hasPendingImports)

        // Up and down move through the list from the search field.
        XCTAssertTrue(window.makeFirstResponder(hosted.field))
        pause()
        for _ in 1 ... 4 { pressDown(in: window) }
        pressUp(in: window)
        settle(until: { hosted.list.selectedRow == 3 })
        XCTAssertEqual(hosted.list.selectedRow, 3)

        // Return in the search opens the chosen file, once. This one is gone:
        // said so, off the list, and the next file takes its place.
        pressReturn(in: window)
        settle(until: { !reported.isEmpty })
        pause()
        XCTAssertEqual(reported, ["missing-9.stl"])
        XCTAssertEqual(hosted.list.numberOfRows, 12)
        XCTAssertEqual(hosted.list.selectedRow, 3)

        // Return in the list does the same.
        XCTAssertTrue(window.makeFirstResponder(hosted.list))
        pause()
        pressReturn(in: window)
        settle(until: { reported.count == 2 })
        pause()
        XCTAssertEqual(reported, ["missing-9.stl", "missing-8.stl"])
        XCTAssertEqual(hosted.list.numberOfRows, 11)
        XCTAssertEqual(hosted.list.selectedRow, 3)
        XCTAssertFalse(actions.hasPendingImports)
    }

    func testTheSearchNarrowsTheListAndReturnOpensTheFileThatIsThere() throws {
        let (recents, real) = try listWithMissingFilesOnTop(12)
        let actions = WebActions(recentFiles: recents)
        actions.markReady()
        var reported: [String] = []
        actions.reportMissingRecentFile = { reported.append($0.lastPathComponent) }
        let hosted = try host(actions, recents)

        type("REAL", into: hosted.field, in: hosted.window)
        settle(until: { hosted.list.numberOfRows == 1 })
        XCTAssertEqual(hosted.list.numberOfRows, 1)
        XCTAssertEqual(hosted.list.selectedRow, 0)

        type(real.deletingLastPathComponent().lastPathComponent, into: hosted.field, in: hosted.window)
        settle(until: { hosted.list.numberOfRows == 1 })
        XCTAssertEqual(hosted.list.numberOfRows, 1)

        pressReturn(in: hosted.window)
        settle(until: { actions.hasPendingImports })
        XCTAssertTrue(actions.hasPendingImports)
        XCTAssertEqual(reported, [])
    }

    func testCommandZInTheSearchTakesBackTheTypingAndTheListComesBack() throws {
        let (recents, _) = try listWithMissingFilesOnTop(12)
        let actions = WebActions(recentFiles: recents)
        // A studio with no page in it, in no window: Edit → Undo reaches the
        // window in front only once a studio is there to stand aside for.
        let studio = WKWebView()
        actions.attach(studio)
        actions.markReady()
        let hosted = try host(actions, recents)
        actions.frontWindow = { hosted.window }
        XCTAssertEqual(hosted.list.numberOfRows, 13)

        _ = hosted.window.makeFirstResponder(hosted.field)
        let editor = try XCTUnwrap(hosted.field.currentEditor() as? NSTextView)
        for character in "real" {
            editor.insertText(String(character), replacementRange: NSRange(location: NSNotFound, length: 0))
            pause()
        }
        settle(until: { hosted.list.numberOfRows == 1 })
        XCTAssertEqual(hosted.list.numberOfRows, 1)

        // Edit → Undo with this window in front takes back the typing, and
        // the whole list comes back with it, not only the empty box.
        actions.undo()
        settle(until: { hosted.list.numberOfRows == 13 })
        XCTAssertEqual(hosted.field.stringValue, "")
        XCTAssertEqual(hosted.list.numberOfRows, 13)

        // Edit → Redo puts the typing back, and the list narrows again.
        actions.redo()
        settle(until: { hosted.list.numberOfRows == 1 })
        XCTAssertEqual(hosted.field.stringValue, "real")
        XCTAssertEqual(hosted.list.numberOfRows, 1)
        withExtendedLifetime(studio) {}
    }

    func testCommandWClosesTheWindow() throws {
        let (recents, _) = try listWithMissingFilesOnTop(12)
        let actions = WebActions(recentFiles: recents)
        actions.markReady()
        let hosted = try host(actions, recents)
        XCTAssertTrue(hosted.window.isVisible)

        // Typing in the search, as the window opens.
        XCTAssertTrue(hosted.window.makeFirstResponder(hosted.field))
        pause()
        let commandW = try XCTUnwrap(NSEvent.keyEvent(
            with: .keyDown,
            location: .zero,
            modifierFlags: .command,
            timestamp: ProcessInfo.processInfo.systemUptime,
            windowNumber: hosted.window.windowNumber,
            context: nil,
            characters: "w",
            charactersIgnoringModifiers: "w",
            isARepeat: false,
            keyCode: 13
        ))
        // A key held with Command goes to the window in front before the
        // menu, as AppKit offers it; the File menu has no Close of its own.
        XCTAssertTrue(hosted.window.performKeyEquivalent(with: commandW))
        settle(until: { !hosted.window.isVisible })
        XCTAssertFalse(hosted.window.isVisible)
        // Nothing was opened on the way.
        XCTAssertFalse(actions.hasPendingImports)
    }

    func testAFileOpenedElsewhereShowsUpWhileTheWindowIsOpen() throws {
        let (recents, _) = try listWithMissingFilesOnTop(11)
        let actions = WebActions(recentFiles: recents)
        actions.markReady()
        let hosted = try host(actions, recents)
        XCTAssertEqual(hosted.list.numberOfRows, 12)

        recents.note(URL(fileURLWithPath: "/Clayline tests/nowhere/opened-elsewhere.stl"))
        settle(until: { hosted.list.numberOfRows == 13 })
        XCTAssertEqual(hosted.list.numberOfRows, 13)

        recents.remove(URL(fileURLWithPath: "/Clayline tests/nowhere/missing-3.stl"))
        settle(until: { hosted.list.numberOfRows == 12 })
        XCTAssertEqual(hosted.list.numberOfRows, 12)

        // Clear Menu empties it.
        recents.clear()
        settle(until: { hosted.list.numberOfRows == 0 })
        XCTAssertEqual(hosted.list.numberOfRows, 0)
    }

    func testFiveThousandFilesListAndSearchQuickly() throws {
        let recents = try isolatedStore()
        let suite = "RecentFilesWindowTests.\(UUID().uuidString)"
        suites.append(suite)
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defaults.set(
            (0 ..< 5_000).map { "/Users/potter/Clay/Batch \($0)/vase-\($0).stl" },
            forKey: RecentFilesStore.defaultsKey
        )
        let long = RecentFilesStore(defaults: defaults, system: .none)
        let actions = WebActions(recentFiles: long)
        actions.markReady()
        // A short list first, so the time below is the list's and not the
        // first window this test run draws.
        recents.note(URL(fileURLWithPath: "/Users/potter/Clay/first.stl"))
        _ = try host(WebActions(recentFiles: recents), recents)

        let start = Date()
        let hosted = try host(actions, long)
        let listed = Date()
        XCTAssertEqual(hosted.list.numberOfRows, 5_000)

        _ = hosted.window.makeFirstResponder(hosted.field)
        let editor = try XCTUnwrap(hosted.field.currentEditor() as? NSTextView)
        let typing = Date()
        for character in "batch 49" {
            editor.insertText(String(character), replacementRange: NSRange(location: NSNotFound, length: 0))
            hosted.window.contentView?.layoutSubtreeIfNeeded()
            RunLoop.main.run(until: Date())
        }
        settle(until: { hosted.list.numberOfRows == 199 })
        let typed = Date()
        XCTAssertEqual(hosted.list.numberOfRows, 199)

        print(String(
            format: "Recent Files window, 5,000 files: listed in %.3f s, 8 keys typed in %.3f s",
            listed.timeIntervalSince(start),
            typed.timeIntervalSince(typing)
        ))
        // Loose bounds for a busy machine. A debug run listed them in about
        // 0.4 s and took about 10 ms a key.
        XCTAssertLessThan(listed.timeIntervalSince(start), 10)
        XCTAssertLessThan(typed.timeIntervalSince(typing), 10)
    }
}
