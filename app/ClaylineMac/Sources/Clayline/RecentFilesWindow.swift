import SwiftUI

/// File → Open Recent → Show All Recent Files…: every file Clayline
/// remembers, newest first, each by its name with the folder it is in. Pete
/// asked on 2026-12-09 why Open Recent had a limit at all: the menu still
/// shows the newest ten, and this window lists every one, however many.
///
/// The window only draws. What it lists, the search and which row stays
/// chosen come from `RecentFilesIndex`; opening goes through the same
/// `WebActions.openRecent` as the menu, so a file opens exactly as it would
/// from there, and one that is no longer there is said so and leaves the list.
struct RecentFilesWindow: View {
    static let sceneID = "recent-files"

    @ObservedObject var actions: WebActions
    @ObservedObject var recentFiles: RecentFilesStore

    @Environment(\.openWindow) private var openWindow
    @Environment(\.dismissWindow) private var dismissWindow
    @Environment(\.dismiss) private var dismiss

    @State private var search = ""
    /// The files the search leaves, newest first. Worked out when the search
    /// or the list changes, not each time the window is drawn.
    @State private var shown: [RecentFileRow] = []
    @State private var selection: RecentFileRow.ID?
    /// Files no longer where they were, shown dimmed.
    @State private var missing: Set<String> = []
    /// Set for the moment a file is opening from this window, so one Return
    /// or double-click never opens it twice; it clears itself straight after.
    @State private var isOpening = false
    @FocusState private var searchHasFocus: Bool

    var body: some View {
        VStack(spacing: 0) {
            TextField("Search", text: $search, prompt: Text("Search by name or folder"))
                .textFieldStyle(.roundedBorder)
                .focused($searchHasFocus)
                .onSubmit(openChosen)
                // Up and down move through the list while typing, so a
                // search, an arrow and Return open a file.
                .onKeyPress(.downArrow) { move(by: 1) }
                .onKeyPress(.upArrow) { move(by: -1) }
                .padding(12)

            Divider()

            ScrollViewReader { scroller in
                List(shown, selection: $selection) { row in
                    RecentFileRowView(row: row, isMissing: missing.contains(row.id))
                }
                .contextMenu(forSelectionType: RecentFileRow.ID.self) { ids in
                    if let row = ids.first.flatMap(shownRow(withID:)) {
                        Button("Open") { open(row) }
                        Button("Remove from List") { recentFiles.remove(row.url) }
                    }
                } primaryAction: { ids in
                    // Double-click.
                    if let row = ids.first.flatMap(shownRow(withID:)) { open(row) }
                }
                .onKeyPress(.return) {
                    openChosen()
                    return .handled
                }
                .onChange(of: selection) {
                    if let selection { scroller.scrollTo(selection) }
                }
                .overlay {
                    if shown.isEmpty { emptyList }
                }
            }

            Divider()

            HStack {
                Text(countLine)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Open", action: openChosen)
                    .disabled(selection == nil || !actions.isReady)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
        }
        // Command-W closes this window, as it closes a window in other Mac
        // apps. The File menu carries no Close, so the key never closes the
        // studio; it is caught here, for this window only.
        .background {
            Button("Close", action: { dismiss() })
                .keyboardShortcut("w", modifiers: .command)
                .focusable(false)
                .opacity(0)
                .accessibilityHidden(true)
        }
        .frame(minWidth: 420, minHeight: 320)
        .onAppear {
            refresh()
            searchHasFocus = true
        }
        .onChange(of: search) { refresh() }
        .onChange(of: recentFiles.revision) { refresh(listChanged: true) }
        // Asked off the main thread, when the window opens and whenever the
        // list changes, so a drive that is slow to answer never holds it up.
        .task(id: recentFiles.revision) {
            let paths = recentFiles.urls.map(\.path)
            let gone = await Task.detached(priority: .utility) {
                RecentFilesIndex.missingPaths(paths)
            }.value
            if !Task.isCancelled { missing = gone }
        }
    }

    @ViewBuilder
    private var emptyList: some View {
        if recentFiles.urls.isEmpty {
            ContentUnavailableView(
                "No Recent Files",
                systemImage: "clock",
                description: Text("Files you open or save are listed here.")
            )
        } else {
            ContentUnavailableView.search(text: search)
        }
    }

    private var countLine: String {
        let all = recentFiles.urls.count
        let files = all == 1 ? "file" : "files"
        if search.trimmingCharacters(in: .whitespaces).isEmpty {
            return "\(all.formatted()) \(files)"
        }
        return "\(shown.count.formatted()) of \(all.formatted()) \(files)"
    }

    /// A new search chooses its top match; a file taken off the list leaves
    /// the choice on the file that took its place.
    private func refresh(listChanged: Bool = false) {
        let before = shown
        shown = recentFiles.index.matching(search)
        selection = listChanged
            ? RecentFilesIndex.selection(keeping: selection, wasShown: before, in: shown)
            : RecentFilesIndex.selection(keeping: selection, in: shown)
    }

    private func move(by step: Int) -> KeyPress.Result {
        selection = RecentFilesIndex.selection(moving: selection, by: step, in: shown)
        return .handled
    }

    private func shownRow(withID id: RecentFileRow.ID) -> RecentFileRow? {
        shown.first { $0.id == id }
    }

    private func openChosen() {
        if let row = selection.flatMap(shownRow(withID:)) { open(row) }
    }

    /// Opens the file as the menu would. Once it opens, the studio comes to
    /// the front with it and this window closes; a file no longer there is
    /// said so here and leaves the list, and the window stays for another.
    private func open(_ row: RecentFileRow) {
        guard actions.isReady, !isOpening,
              recentFiles.urls.contains(where: { $0.path == row.id })
        else {
            return
        }
        guard actions.openRecent(row.url) else { return }
        isOpening = true
        DispatchQueue.main.async { isOpening = false }
        openWindow(id: ClaylineApp.mainWindowID)
        dismissWindow(id: Self.sceneID)
    }
}

/// One file: its name, and below it the folder it is in.
private struct RecentFileRowView: View {
    let row: RecentFileRow
    let isMissing: Bool

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 2) {
                Text(row.name)
                    .lineLimit(1)
                    .truncationMode(.middle)
                // A long folder keeps its end, the folder the file is in.
                Text(row.folder)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.head)
            }
            Spacer(minLength: 8)
            if isMissing {
                Text("Can’t be found")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .opacity(isMissing ? 0.45 : 1)
        .padding(.vertical, 2)
        .help(isMissing ? "This file has been moved or deleted." : row.url.path)
    }
}
