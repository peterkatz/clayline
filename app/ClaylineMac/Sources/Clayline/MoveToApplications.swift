import AppKit
import Darwin
import Foundation

/// Offers to put a freshly downloaded Clayline in the Applications folder
/// (2026-12-02: a potter could not work out how to replace the old copy).
///
/// A copy opened straight from Downloads, the Desktop or a disk image cannot
/// update itself: macOS may run it from a hidden read-only copy. So, at launch
/// and before the engine starts (nothing is open yet, nothing can be lost),
/// such a copy offers to copy itself into /Applications. An older Clayline
/// already there goes to the Trash, the downloaded copy goes to the Trash, and
/// the copy in Applications opens. Copies anywhere else are left alone.
@MainActor
enum MoveToApplications {
    enum Placement: Equatable {
        /// Already in an Applications folder: nothing to offer.
        case applications
        /// Where a download lands: offer the move.
        case offer
        /// Anywhere else (a build folder, for instance): leave it be.
        case leave
    }

    enum Outcome {
        case stay
        case relaunching
    }

    static let suppressionKey = "ClaylineMoveToApplicationsDeclined"

    /// Where this copy sits, as far as the offer is concerned. Pure, so tests
    /// can feed it paths.
    nonisolated static func placement(of bundleURL: URL, home: URL, isTranslocated: Bool) -> Placement {
        let path = bundleURL.standardizedFileURL.path
        let homePath = home.standardizedFileURL.path
        func inside(_ folder: String) -> Bool {
            path.hasPrefix(folder.hasSuffix("/") ? folder : folder + "/")
        }
        if inside("/Applications") || inside(homePath + "/Applications") {
            return .applications
        }
        if isTranslocated
            || path.contains("/AppTranslocation/")
            || inside(homePath + "/Downloads")
            || inside(homePath + "/Desktop")
            || inside("/Volumes") {
            return .offer
        }
        return .leave
    }

    /// The app's name in Applications: always the plain name, so a second
    /// download that Archive Utility called "Clayline 2" still replaces
    /// "Clayline".
    nonisolated static func destination(applications: URL, displayName: String) -> URL {
        applications.appendingPathComponent(displayName + ".app", isDirectory: true)
    }

    /// True when the Clayline already in Applications is a newer build than
    /// this one (CFBundleVersion). An old download opened by mistake must not
    /// replace a copy that has since updated itself.
    nonisolated static func installedIsNewer(installed: String?, running: String?) -> Bool {
        guard let installed, let running else { return false }
        return installed.compare(running, options: .numeric) == .orderedDescending
    }

    /// Call once after launch, before the engine starts.
    static func offerIfNeeded() -> Outcome {
        let bundle = Bundle.main
        let running = bundle.bundleURL
        let translocated = Translocation.isTranslocated(running)
        let home = FileManager.default.homeDirectoryForCurrentUser
        guard placement(of: running, home: home, isTranslocated: translocated) == .offer else {
            return .stay
        }
        guard !UserDefaults.standard.bool(forKey: suppressionKey) else {
            return .stay
        }

        let name = (bundle.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String) ?? "Clayline"
        let applications = URL(fileURLWithPath: "/Applications", isDirectory: true)
        let target = destination(applications: applications, displayName: name)
        let replacing = FileManager.default.fileExists(atPath: target.path)
        if replacing {
            let installed = Bundle(url: target)?.object(forInfoDictionaryKey: "CFBundleVersion") as? String
            let ours = bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String
            if installedIsNewer(installed: installed, running: ours) {
                return .stay
            }
        }

        let alert = NSAlert()
        alert.alertStyle = .informational
        alert.messageText = "Put \(name) in your Applications folder?"
        alert.informativeText = (replacing
            ? "The \(name) already there goes to the Trash, and so does this downloaded copy. "
            : "This downloaded copy then goes to the Trash. ")
            + "From Applications, \(name) can update itself when a new version comes out."
        alert.addButton(withTitle: "Move to Applications")
        alert.addButton(withTitle: "Not Now")
        alert.showsSuppressionButton = true
        alert.suppressionButton?.title = "Don’t ask again"
        NSApp.activate(ignoringOtherApps: true)
        let response = alert.runModal()
        if alert.suppressionButton?.state == .on {
            UserDefaults.standard.set(true, forKey: suppressionKey)
        }
        guard response == .alertFirstButtonReturn else {
            return .stay
        }

        do {
            try move(running: running, translocated: translocated, to: target, name: name)
        } catch {
            let failure = NSAlert()
            failure.alertStyle = .warning
            failure.messageText = "\(name) could not be put in Applications"
            failure.informativeText = "\(error.localizedDescription)\n\nYou can drag \(name) into the Applications folder in Finder instead. This copy keeps working where it is."
            failure.addButton(withTitle: "OK")
            failure.runModal()
            return .stay
        }

        relaunch(target)
        return .relaunching
    }

    private struct MoveError: LocalizedError {
        let errorDescription: String?
    }

    private static func move(running: URL, translocated: Bool, to target: URL, name: String) throws {
        let fileManager = FileManager.default
        let ownPID = ProcessInfo.processInfo.processIdentifier
        let bundleID = Bundle.main.bundleIdentifier ?? ""
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID)
            .filter { $0.processIdentifier != ownPID }
        if !others.isEmpty {
            throw MoveError(errorDescription: "Another \(name) is open. Quit it, then open this one again.")
        }

        if fileManager.fileExists(atPath: target.path) {
            do {
                try fileManager.trashItem(at: target, resultingItemURL: nil)
            } catch {
                throw MoveError(errorDescription: "The older \(name) in Applications could not be moved to the Trash.")
            }
        }

        // ditto keeps the bundle exactly as signed: symlinks, permissions and
        // all. Copy from the running copy; a translocated one reads the same.
        try run("/usr/bin/ditto", [running.path, target.path])
        // A copy that keeps the download mark would be run from a hidden
        // read-only copy again. This one already passed the Mac's check when
        // it opened.
        try? run("/usr/bin/xattr", ["-dr", "com.apple.quarantine", target.path])

        // The downloaded copy goes to the Trash so only one Clayline is left.
        // A disk image is read-only and is left as it is.
        let original = translocated ? Translocation.originalURL(of: running) : running
        if let original, !original.path.hasPrefix("/Volumes/") {
            try? fileManager.trashItem(at: original, resultingItemURL: nil)
        }
    }

    private static func run(_ executable: String, _ arguments: [String]) throws {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        let errors = Pipe()
        process.standardError = errors
        try process.run()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            let detail = String(data: errors.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            NSLog("Clayline could not copy itself: %@", detail)
            throw MoveError(errorDescription: "Clayline couldn't copy itself there.")
        }
    }

    /// Opens the copy in Applications once this process has gone, then quits.
    private static func relaunch(_ target: URL) {
        let pid = ProcessInfo.processInfo.processIdentifier
        let waiter = Process()
        waiter.executableURL = URL(fileURLWithPath: "/bin/sh")
        waiter.arguments = [
            "-c",
            "while /bin/kill -0 \"$0\" 2>/dev/null; do /bin/sleep 0.2; done; /usr/bin/open \"$1\"",
            String(pid),
            target.path,
        ]
        try? waiter.run()
        NSApp.terminate(nil)
    }
}

/// macOS runs a downloaded app that was never moved from a hidden read-only
/// copy ("App Translocation"). Security.framework can say whether that is so
/// and where the real copy is; the calls are looked up at run time because
/// they are not in the public headers.
enum Translocation {
    private typealias IsTranslocated = @convention(c) (CFURL, UnsafeMutablePointer<Bool>, UnsafeMutablePointer<Unmanaged<CFError>?>?) -> Bool
    private typealias OriginalPath = @convention(c) (CFURL, UnsafeMutablePointer<Unmanaged<CFError>?>?) -> Unmanaged<CFURL>?

    private static let security = dlopen("/System/Library/Frameworks/Security.framework/Security", RTLD_LAZY)

    static func isTranslocated(_ url: URL) -> Bool {
        if let symbol = security.flatMap({ dlsym($0, "SecTranslocateIsTranslocatedURL") }) {
            let function = unsafeBitCast(symbol, to: IsTranslocated.self)
            var result = false
            if function(url as CFURL, &result, nil) {
                return result
            }
        }
        return url.path.contains("/AppTranslocation/")
    }

    static func originalURL(of url: URL) -> URL? {
        guard let symbol = security.flatMap({ dlsym($0, "SecTranslocateCreateOriginalPathForURL") }) else {
            return nil
        }
        let function = unsafeBitCast(symbol, to: OriginalPath.self)
        return function(url as CFURL, nil)?.takeRetainedValue() as URL?
    }
}
