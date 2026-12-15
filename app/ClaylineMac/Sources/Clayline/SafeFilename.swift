import Foundation

enum SafeFilename {
    static let fallback = "clayline-job.gcode"
    private static let maximumStemCharacters = 80
    /// Extensions the studio legitimately downloads. Anything else keeps the
    /// historical G-code default — but a saved pattern must never come back
    /// as `name.json.gcode` (Pete 2026-07-20: the picker greyed out the
    /// app's own file), and neither must a saved project or a saved drawing.
    /// A wall tile saved as STL is a mesh like an OBJ; as `name.stl.gcode` no
    /// program would open it.
    static let knownExtensions = ["gcode", "json", "clayline", "obj", "stl", "svg"]
    private static let emptyStemNames = [
        "gcode": fallback,
        "json": "clayline-pattern.json",
        "clayline": "clayline-project.clayline",
        "obj": "clayline-coils.obj",
        "stl": "clayline-tile.stl",
        "svg": "clayline-drawing.svg",
    ]

    static func download(_ proposed: String?) -> String {
        let raw = (proposed ?? "")
            .replacingOccurrences(of: "\\", with: "/")
            .split(separator: "/", omittingEmptySubsequences: true)
            .last
            .map(String.init)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""

        var stem = raw
        var fileExtension = "gcode"
        for candidate in knownExtensions where raw.lowercased().hasSuffix(".\(candidate)") {
            stem = String(raw.dropLast(candidate.count + 1))
            fileExtension = candidate
            break
        }

        var sanitized = ""
        var lastWasReplacement = false
        for scalar in stem.unicodeScalars {
            let safe = scalar.isASCII && (
                CharacterSet.alphanumerics.contains(scalar)
                    || scalar == "."
                    || scalar == "_"
                    || scalar == "-"
            )
            if safe {
                sanitized.unicodeScalars.append(scalar)
                lastWasReplacement = false
            } else if !lastWasReplacement {
                sanitized.append("-")
                lastWasReplacement = true
            }
        }
        sanitized = sanitized.trimmingCharacters(in: CharacterSet(charactersIn: "-._"))
        // A long SVG name must keep the distinguishing copy suffix. Simply
        // truncating it can suggest the exact name of an 80-character import.
        if fileExtension == "svg", sanitized.count > maximumStemCharacters,
           let suffix = sanitized.range(of: #"-(lines|copy(-[0-9]+)?)$"#, options: .regularExpression),
           sanitized[suffix].count < maximumStemCharacters {
            let tag = sanitized[suffix]
            sanitized = String(sanitized.prefix(maximumStemCharacters - tag.count)) + tag
        } else {
            sanitized = String(sanitized.prefix(maximumStemCharacters))
                .trimmingCharacters(in: CharacterSet(charactersIn: "-._"))
        }
        guard !sanitized.isEmpty else {
            return emptyStemNames[fileExtension] ?? fallback
        }
        return "\(sanitized).\(fileExtension)"
    }
}
