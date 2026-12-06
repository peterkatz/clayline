import Foundation

/// Where the panel for Tessellations' tile folder starts.
///
/// The page's folder box holds plain text the potter may have typed, so it can
/// name a place that does not exist yet. The panel starts in that folder when
/// it is there, otherwise in the nearest folder above it that is, and never
/// inside an application: tiles saved into Clayline itself would be thrown
/// away with the next update.
enum WallTileFolder {
    static func startingFolder(
        typed: String?,
        home: URL = FileManager.default.homeDirectoryForCurrentUser,
        isFolder: (URL) -> Bool = WallTileFolder.isFolder
    ) -> URL? {
        let text = (typed ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return nil }
        let expanded: String
        if text == "~" {
            expanded = home.path
        } else if text.hasPrefix("~/") {
            expanded = home.appendingPathComponent(String(text.dropFirst(2))).path
        } else {
            expanded = text
        }
        guard expanded.hasPrefix("/") else { return nil }
        var candidate = URL(fileURLWithPath: expanded).standardizedFileURL
        // A few steps up is enough: a folder typed for a wall that is not
        // made yet sits one or two levels under one that is.
        for _ in 0..<4 {
            if isFolder(candidate) {
                return insideAnApplication(candidate) ? nil : candidate
            }
            let parent = candidate.deletingLastPathComponent()
            if parent.path == candidate.path { break }
            candidate = parent
        }
        return nil
    }

    static func insideAnApplication(_ url: URL) -> Bool {
        url.standardizedFileURL.pathComponents.contains { $0.lowercased().hasSuffix(".app") }
    }

    static func isFolder(_ url: URL) -> Bool {
        var isDirectory: ObjCBool = false
        return FileManager.default.fileExists(atPath: url.path, isDirectory: &isDirectory)
            && isDirectory.boolValue
    }
}
