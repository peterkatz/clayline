import AppKit
import Combine
import Foundation

/// One line of File → Open Recent: the file, and the name the menu shows it by.
struct RecentFileEntry: Identifiable, Equatable {
    let url: URL
    let title: String

    var id: String { url.path }
}

/// One file in the Recent Files window: its name and the folder it is in.
struct RecentFileRow: Identifiable, Equatable {
    let url: URL
    let name: String
    /// The folder the file is in, the home folder written as ~.
    let folder: String
    /// The name and the folder with case and accents set aside, as bytes,
    /// worked out once when the list changes, so a search never redoes it
    /// per key.
    let searchText: [UInt8]

    var id: String { url.path }
}

/// Show All Recent Files…: every remembered file, newest first, and the
/// search that narrows it by name or folder as the potter types. Each file
/// is shown by its name with its folder beside it, so no two read the same
/// and no folders need comparing; the rows are built once per change to the
/// list, and a search is then a plain look through text already prepared,
/// quick with thousands of files.
struct RecentFilesIndex {
    /// Newest first.
    let rows: [RecentFileRow]

    init(urls: [URL], home: String = NSHomeDirectory()) {
        rows = urls.map { url in
            let name = url.lastPathComponent
            let folderPath = url.deletingLastPathComponent().path
            let folder = Self.shown(folderPath, home: home)
            return RecentFileRow(
                url: url,
                name: name,
                folder: folder,
                searchText: Array(Self.folded("\(name)\n\(folder)\n\(folderPath)").utf8)
            )
        }
    }

    /// The files whose name or folder holds every word typed, case and
    /// accents aside, newest first. Nothing typed shows them all.
    func matching(_ search: String) -> [RecentFileRow] {
        let words = Self.folded(search)
            .split(whereSeparator: \.isWhitespace)
            .map { Array($0.utf8) }
        guard !words.isEmpty else { return rows }
        return rows.filter { row in
            words.allSatisfy { Self.holds(row.searchText, $0) }
        }
    }

    /// Whether `word` is somewhere in `text`. Both are folded the same way,
    /// so comparing bytes is enough, and many times quicker than comparing
    /// letters across thousands of files.
    private static func holds(_ text: [UInt8], _ word: [UInt8]) -> Bool {
        guard let first = word.first else { return true }
        guard word.count <= text.count else { return false }
        var start = 0
        let lastStart = text.count - word.count
        while start <= lastStart {
            if text[start] == first {
                var offset = 1
                while offset < word.count, text[start + offset] == word[offset] {
                    offset += 1
                }
                if offset == word.count { return true }
            }
            start += 1
        }
        return false
    }

    /// The row to keep chosen once the list shown changes: the one already
    /// chosen while it is still shown, otherwise the first shown, so Return
    /// after typing opens the top match.
    static func selection(keeping current: RecentFileRow.ID?, in shown: [RecentFileRow]) -> RecentFileRow.ID? {
        if let current, shown.contains(where: { $0.id == current }) {
            return current
        }
        return shown.first?.id
    }

    /// The row to keep chosen once the list itself changes, a file taken off
    /// it or one opened elsewhere: the one already chosen while it is still
    /// shown, otherwise the one that took its place, so taking a file off far
    /// down a long list leaves the potter where they were, not at the top.
    static func selection(
        keeping current: RecentFileRow.ID?,
        wasShown before: [RecentFileRow],
        in shown: [RecentFileRow]
    ) -> RecentFileRow.ID? {
        guard let current, !shown.contains(where: { $0.id == current }),
              let at = before.firstIndex(where: { $0.id == current })
        else {
            return selection(keeping: current, in: shown)
        }
        let stillShown = Set(shown.map(\.id))
        if let next = before[(at + 1)...].first(where: { stillShown.contains($0.id) }) {
            return next.id
        }
        if let previous = before[..<at].last(where: { stillShown.contains($0.id) }) {
            return previous.id
        }
        return shown.first?.id
    }

    /// The row an arrow key moves to from the search field: one up or down,
    /// held at the ends; the first row when none shown is chosen.
    static func selection(
        moving current: RecentFileRow.ID?,
        by step: Int,
        in shown: [RecentFileRow]
    ) -> RecentFileRow.ID? {
        guard !shown.isEmpty else { return nil }
        guard let current, let at = shown.firstIndex(where: { $0.id == current }) else {
            return shown.first?.id
        }
        return shown[min(max(at + step, 0), shown.count - 1)].id
    }

    /// Which of these files are no longer there. The window asks this off
    /// the main thread, once when it opens and again when the list changes,
    /// so a drive that is slow to answer never stalls the app.
    static func missingPaths(
        _ paths: [String],
        fileExists: (String) -> Bool = { FileManager.default.fileExists(atPath: $0) }
    ) -> Set<String> {
        Set(paths.filter { !fileExists($0) })
    }

    /// A folder as the window shows it, the way Finder's path bar names
    /// one: Home › Jobs inside the home folder, and a drive by its own name
    /// (Stick › Jobs), not a programmer's ~ or /Volumes (2026-12-10).
    static func shown(_ folderPath: String, home: String) -> String {
        let trimmed = home.hasSuffix("/") && home.count > 1 ? String(home.dropLast()) : home
        var parts: [Substring]
        if !trimmed.isEmpty, trimmed != "/", folderPath == trimmed || folderPath.hasPrefix(trimmed + "/") {
            parts = ["Home"] + folderPath.dropFirst(trimmed.count).split(separator: "/")
        } else {
            parts = folderPath.split(separator: "/")
            if parts.first == "Volumes", parts.count > 1 { parts.removeFirst() }
            if parts.isEmpty { return folderPath }
        }
        return parts.joined(separator: " › ")
    }

    /// Case, accents and width set aside, then composed one way, so a name
    /// the disk keeps with its accents split off still matches a typed one.
    private static func folded(_ text: String) -> String {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: nil)
            .precomposedStringWithCanonicalMapping
    }
}

/// macOS's own list of recent documents, which the Dock icon's menu shows.
/// Clayline's menu is kept in its own store; this is a best-effort copy so the
/// Dock lists the same files other apps' Docks would. Replaceable so a test
/// never writes into the list of the process running it.
struct SystemRecentDocuments {
    let note: @MainActor (URL) -> Void
    let clear: @MainActor () -> Void

    static let shared = SystemRecentDocuments(
        note: { NSDocumentController.shared.noteNewRecentDocumentURL($0) },
        clear: { NSDocumentController.shared.clearRecentDocuments(nil) }
    )

    static let none = SystemRecentDocuments(note: { _ in }, clear: {})
}

/// File → Open Recent: every file opened or saved, newest first. The menu
/// shows the newest ten; Show All Recent Files… lists the rest. Projects,
/// models, drawings and print files go in; an exported print file or mesh, a
/// pattern, a reference photo and anything inside an app (the gallery's
/// example drawings, whose path breaks when the app moves) do not. Nothing on
/// this list is ever reopened by itself at launch: a relaunch stays a clean
/// slate (Pete 2026-07-26).
@MainActor
final class RecentFilesStore: ObservableObject {
    static let defaultsKey = "clayline.recent-files.v1"
    /// How many files the menu itself shows, newest first. The list keeps
    /// every one; the rest are under Show All Recent Files….
    static let menuCount = 10

    /// Newest first, each a standardized absolute path, never two the same.
    /// There is no cap: Pete asked on 2026-12-09 for a way to see every file,
    /// not only the newest few, and a path is about a hundred bytes, so even
    /// ten thousand files keep to about a megabyte.
    @Published private(set) var urls: [URL]

    /// Goes up by one each time the list changes.
    private(set) var revision = 0

    private let defaults: UserDefaults
    private let system: SystemRecentDocuments
    private var builtIndex: RecentFilesIndex?

    init(defaults: UserDefaults = .standard, system: SystemRecentDocuments = .shared) {
        self.defaults = defaults
        self.system = system
        urls = Self.load(from: defaults)
    }

    /// What the menu shows, in its order: the newest ten, a shared name told
    /// apart by folder among those ten.
    var entries: [RecentFileEntry] { Self.entries(for: Array(urls.prefix(Self.menuCount))) }

    /// Whether more files are remembered than the menu shows, so it offers
    /// Show All Recent Files….
    var hasMoreThanTheMenuShows: Bool { urls.count > Self.menuCount }

    /// Every remembered file for the Recent Files window, built the first
    /// time it is asked for after the list changes and kept until the next
    /// change.
    var index: RecentFilesIndex {
        if let builtIndex { return builtIndex }
        let built = RecentFilesIndex(urls: urls)
        builtIndex = built
        return built
    }

    /// A project, model, drawing or print file outside any app.
    static func isRecordable(_ url: URL) -> Bool {
        guard url.isFileURL, url.path.hasPrefix("/"),
              ClaylineFileTypes.kind(for: url) != nil
        else {
            return false
        }
        return !ClaylineGallery.isInsideAnApp(url.standardizedFileURL.deletingLastPathComponent())
    }

    /// Put a file at the top of the list, or move it there. Returns whether it
    /// went on.
    @discardableResult
    func note(_ url: URL) -> Bool {
        guard Self.isRecordable(url) else { return false }
        let file = url.standardizedFileURL
        var next = urls.filter { $0.path != file.path }
        next.insert(file, at: 0)
        store(next)
        system.note(file)
        return true
    }

    /// Remove from List, and a file chosen that is no longer there. The file
    /// itself is never touched. macOS offers no way to drop one file from
    /// the Dock's list, so the Dock keeps it until Clear Menu or until newer
    /// files push it off.
    func remove(_ url: URL) {
        let path = url.standardizedFileURL.path
        guard urls.contains(where: { $0.path == path }) else { return }
        store(urls.filter { $0.path != path })
    }

    /// Clear Menu: Clayline's list and the Dock's, every file the Recent
    /// Files window lists included.
    func clear() {
        store([])
        system.clear()
    }

    /// The file a chosen entry opens, or nil when it is no longer there — and
    /// then it leaves the list, so the menu stops offering it.
    func fileToReopen(
        _ url: URL,
        fileExists: (String) -> Bool = { FileManager.default.fileExists(atPath: $0) }
    ) -> URL? {
        let file = url.standardizedFileURL
        guard fileExists(file.path) else {
            remove(file)
            return nil
        }
        return file
    }

    /// Each file by its name. Two files that share a name are told apart by
    /// the folder each sits in, and by as many folders above it as it takes
    /// for the two to read differently ("2025/Jobs", "2026/Jobs").
    static func entries(for urls: [URL]) -> [RecentFileEntry] {
        var sharing: [String: [Int]] = [:]
        for (index, url) in urls.enumerated() {
            sharing[url.lastPathComponent.lowercased(), default: []].append(index)
        }
        let folders = urls.map { $0.deletingLastPathComponent() }
        return urls.enumerated().map { index, url in
            let name = url.lastPathComponent
            let others = sharing[name.lowercased(), default: []].filter { $0 != index }
            guard !others.isEmpty else {
                return RecentFileEntry(url: url, title: name)
            }
            let folder = distinguishingFolder(folders[index], from: others.map { folders[$0] })
            return RecentFileEntry(url: url, title: "\(name) — \(folder)")
        }
    }

    /// The fewest trailing folders of `folder` that no other folder ends with
    /// the same way (whatever the case); the whole path once the folders run
    /// out.
    private static func distinguishingFolder(_ folder: URL, from others: [URL]) -> String {
        func label(_ folder: URL, depth: Int) -> String {
            let parts = folder.pathComponents.filter { $0 != "/" }
            guard depth < parts.count else { return folder.path }
            return parts.suffix(depth).joined(separator: "/")
        }
        let depthToWholePath = max(folder.pathComponents.filter { $0 != "/" }.count, 1)
        for depth in 1 ... depthToWholePath {
            let own = label(folder, depth: depth)
            let clashes = others.contains {
                label($0, depth: depth).lowercased() == own.lowercased()
            }
            if !clashes { return own }
        }
        return folder.path
    }

    private func store(_ next: [URL]) {
        builtIndex = nil
        revision += 1
        urls = next
        defaults.set(next.map(\.path), forKey: Self.defaultsKey)
    }

    private static func load(from defaults: UserDefaults) -> [URL] {
        var seen = Set<String>()
        var loaded: [URL] = []
        // Every path saved, the ten an older Clayline kept included. Each is
        // read as a file without asking the disk, so a long list costs
        // nothing at launch and a drive that is not plugged in holds nothing up.
        for path in defaults.stringArray(forKey: defaultsKey) ?? [] {
            let url = URL(fileURLWithPath: path, isDirectory: false).standardizedFileURL
            guard path.hasPrefix("/"), isRecordable(url), seen.insert(url.path).inserted else {
                continue
            }
            loaded.append(url)
        }
        return loaded
    }
}
