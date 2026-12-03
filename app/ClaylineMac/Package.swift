// swift-tools-version: 6.0

import PackageDescription

let package = Package(
    name: "ClaylineMac",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "Clayline", targets: ["Clayline"])
    ],
    dependencies: [
        // Updates: checks for a newer Clayline and installs it when asked.
        // Pinned exactly so every build carries the same updater.
        .package(url: "https://github.com/sparkle-project/Sparkle", exact: "2.10.1")
    ],
    targets: [
        .executableTarget(
            name: "Clayline",
            dependencies: [
                .product(name: "Sparkle", package: "Sparkle")
            ],
            linkerSettings: [
                // The packaged app carries Sparkle.framework in
                // Contents/Frameworks, beside Contents/MacOS.
                .unsafeFlags(["-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks"])
            ]
        ),
        .testTarget(
            name: "ClaylineTests",
            dependencies: ["Clayline"]
        )
    ],
    swiftLanguageModes: [.v5]
)
