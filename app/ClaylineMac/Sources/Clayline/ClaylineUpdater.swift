import AppKit
import Combine
import Sparkle

/// Keeps Clayline up to date (2026-12-02: a potter found replacing the app by
/// hand after every release too hard).
///
/// Sparkle reads the update list named by SUFeedURL in Info.plist (the guide
/// site's appcast.xml), shows what changed, downloads the new version, checks
/// it against SUPublicEDKey and Clayline's Developer ID signature, and swaps
/// it in. It asks before it checks on its own (on the second launch), and it
/// never installs without the potter saying so.
@MainActor
final class ClaylineUpdater: NSObject, ObservableObject {
    /// The guide page that lists what each version changed.
    static let whatsNewURL = URL(string: "https://peterkatz.github.io/clayline/whats-new/")!

    @Published private(set) var canCheckForUpdates = false

    private var controller: SPUStandardUpdaterController?

    override init() {
        super.init()
        guard !Bundle.main.isWeavePreview else { return }
        let controller = SPUStandardUpdaterController(
            startingUpdater: true,
            updaterDelegate: self,
            userDriverDelegate: nil
        )
        self.controller = controller
        controller.updater.publisher(for: \.canCheckForUpdates)
            .receive(on: RunLoop.main)
            .assign(to: &$canCheckForUpdates)
    }

    func checkForUpdates() {
        controller?.checkForUpdates(nil)
    }

    func showWhatsNew() {
        NSWorkspace.shared.open(Self.whatsNewURL)
    }

    /// A restart still goes through the ordinary review of unsaved projects.
    fileprivate func confirmRestart(version: String, restart: @escaping () -> Void) {
        let alert = NSAlert()
        alert.alertStyle = .informational
        alert.messageText = "Restart Clayline to finish the update?"
        alert.informativeText = """
            Clayline closes and opens again as version \(version). You can save \
            any changed projects before it closes.

            Choose Later to finish the update the next time you quit Clayline.
            """
        alert.addButton(withTitle: "Restart Now")
        alert.addButton(withTitle: "Later")
        NSApp.activate(ignoringOtherApps: true)
        if alert.runModal() == .alertFirstButtonReturn {
            restart()
        }
    }
}

extension ClaylineUpdater: SPUUpdaterDelegate {
    nonisolated func updater(
        _ updater: SPUUpdater,
        shouldPostponeRelaunchForUpdate item: SUAppcastItem,
        untilInvokingBlock installHandler: @escaping () -> Void
    ) -> Bool {
        let version = item.displayVersionString
        DispatchQueue.main.async { [weak self] in
            MainActor.assumeIsolated {
                guard let self else {
                    installHandler()
                    return
                }
                self.confirmRestart(version: version, restart: installHandler)
            }
        }
        return true
    }
}
