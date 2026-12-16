import AppKit
import SwiftUI

struct ClaylineCommands: Commands {
    @ObservedObject var actions: WebActions
    @ObservedObject var recentFiles: RecentFilesStore
    @ObservedObject var updater: ClaylineUpdater

    var body: some Commands {
        // Under About Clayline, as in other Mac apps. What's New opens the
        // guide's page of what each version changed.
        CommandGroup(after: .appInfo) {
            if !Bundle.main.isWeavePreview {
                Button("Check for Updates…") {
                    updater.checkForUpdates()
                }
                .disabled(!updater.canCheckForUpdates)
            }

            Button("What’s New in Clayline") {
                updater.showWhatsNew()
            }
        }

        CommandGroup(after: .appSettings) {
            Button("Settings…") { actions.navigationSettings.show() }
                .keyboardShortcut(",", modifiers: .command)
        }

        CommandGroup(replacing: .appTermination) {
            Button("Quit \(Bundle.main.studioName)") { WeaveEditorWindow.requestQuit() }
                .keyboardShortcut("q", modifiers: .command)
        }

        CommandGroup(replacing: .newItem) {
            Button("Open…") {
                actions.openDocuments()
            }
            .keyboardShortcut("o", modifiers: .command)
            .disabled(!actions.isReady)

            // As in other Mac apps: the newest ten projects, models, drawings
            // and print files opened or saved. Choosing one opens it as if it
            // had been picked again. Clayline remembers every file, not only
            // ten (Pete asked on 2026-12-09 for a way to see them all): once
            // there are more than the menu shows, Show All Recent Files…
            // lists every one.
            Menu("Open Recent") {
                ForEach(recentFiles.entries) { entry in
                    Button(entry.title) {
                        actions.openRecent(entry.url)
                    }
                }
                if !recentFiles.urls.isEmpty {
                    Divider()
                }
                if recentFiles.hasMoreThanTheMenuShows {
                    ShowAllRecentFilesButton()
                }
                // Forgets every file, those only the Recent Files window
                // lists included. With more than the menu shows, it asks
                // first: the list has no limit and nothing brings it back.
                Button("Clear Menu") {
                    if recentFiles.hasMoreThanTheMenuShows {
                        let alert = NSAlert()
                        alert.messageText = "Forget all \(recentFiles.urls.count) recent files?"
                        alert.informativeText = "The files stay where they are. Open Recent and the Recent Files window start empty, and this can’t be undone."
                        alert.addButton(withTitle: "Clear Menu")
                        alert.addButton(withTitle: "Cancel")
                        guard alert.runModal() == .alertFirstButtonReturn else { return }
                    }
                    recentFiles.clear()
                }
                .disabled(recentFiles.urls.isEmpty)
            }
            .disabled(!actions.isReady)

            // Only a copy of the app that carries the example drawings
            // offers them. Shift-Command-O already belongs to Open Project…
            // below, so the gallery takes Option-Command-O.
            if actions.hasGallery {
                Button("Open from Gallery…") {
                    actions.openGallery()
                }
                .keyboardShortcut("o", modifiers: [.command, .option])
                .disabled(!actions.isReady)
            }

            Button("Open Project…") {
                actions.openProject()
            }
            .keyboardShortcut("o", modifiers: [.command, .shift])
            .disabled(!actions.isReady)
        }

        // The studio's own Undo and Redo, the same steps as the header
        // buttons: moves, settings, a model loaded, a drawing edit. See
        // HistoryMenuBridge for why one Command-Z steps exactly once.
        CommandGroup(replacing: .undoRedo) {
            Button("Undo") {
                actions.undo()
            }
            .keyboardShortcut("z", modifiers: .command)
            .disabled(!actions.isReady)

            Button("Redo") {
                actions.redo()
            }
            .keyboardShortcut("z", modifiers: [.command, .shift])
            .disabled(!actions.isReady)
        }

        CommandGroup(replacing: .saveItem) {
            Button("Save Project…") {
                actions.saveProject()
            }
            .keyboardShortcut("s", modifiers: .command)
            .disabled(!actions.isReady)

            Button("Export G-code…") {
                actions.saveGCode()
            }
            .keyboardShortcut("e", modifiers: [.command, .shift])
            .disabled(!actions.isReady)

            // The printed coils as an OBJ: the object the slice window shows.
            Button("Export Mesh…") {
                actions.saveMesh()
            }
            .disabled(!actions.isReady)
        }
    }
}

/// Opens the Recent Files window. A view of its own, so it reads the window
/// opener from the menu it sits in.
private struct ShowAllRecentFilesButton: View {
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Button("Show All Recent Files…") {
            openWindow(id: RecentFilesWindow.sceneID)
        }
    }
}
