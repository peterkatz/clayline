import AppKit

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let coordinator = AppCoordinator()
    let updater = ClaylineUpdater()
    private var terminationReplyPending = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = StudioAppearance.saved().native
        // A copy opened from Downloads first offers to move itself into
        // Applications; if it does, it quits here and the moved copy opens.
        // The offer waits for the launch to finish, so the window is up
        // behind it; the engine starts only after. It runs from a run-loop
        // timer, not the main dispatch queue: quitting to reopen from
        // Applications waits on the engine's shutdown, which is delivered on
        // the main queue and could not run inside a main-queue block.
        perform(#selector(offerMoveThenStart), with: nil, afterDelay: 0)
    }

    @objc private func offerMoveThenStart() {
        if !Bundle.main.isWeavePreview, MoveToApplications.offerIfNeeded() == .relaunching {
            return
        }
        coordinator.startIfNeeded()
    }

    /// Finder, the Dock and Open With: projects, models, drawings and print
    /// files, each routed by its kind, and each on File → Open Recent once it
    /// has opened.
    func application(_ application: NSApplication, open urls: [URL]) {
        coordinator.webActions.importDocuments(urls)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard !terminationReplyPending else {
            return .terminateLater
        }
        terminationReplyPending = true
        coordinator.shutdown {
            sender.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }
}
