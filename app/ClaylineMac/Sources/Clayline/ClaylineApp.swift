import SwiftUI

extension Bundle {
    var isWeavePreview: Bool { bundleIdentifier == "com.clayline.meshpreview" }
}

@main
struct ClaylineApp: App {
    static let mainWindowID = "main"

    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate

    var body: some Scene {
        Window(Bundle.main.isWeavePreview ? "Clayline Mesh Preview" : "Clayline", id: Self.mainWindowID) {
            RootView(coordinator: appDelegate.coordinator)
        }
        .windowStyle(.titleBar)
        .defaultSize(width: 1_440, height: 900)
        .commands {
            ClaylineCommands(
                actions: appDelegate.coordinator.webActions,
                recentFiles: appDelegate.coordinator.webActions.recentFiles,
                updater: appDelegate.updater
            )
        }

        // File → Open Recent → Show All Recent Files…: every file Clayline
        // remembers, with a search. Opened only from that menu, so it is not
        // also offered under Window.
        Window("Recent Files", id: RecentFilesWindow.sceneID) {
            RecentFilesWindow(
                actions: appDelegate.coordinator.webActions,
                recentFiles: appDelegate.coordinator.webActions.recentFiles
            )
        }
        .defaultSize(width: 560, height: 520)
        .commandsRemoved()
    }
}
