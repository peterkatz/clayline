import XCTest
@testable import Clayline

/// Where the panel for the tile folder starts: at the folder typed in the
/// page's box, or the nearest real one above it, and never inside an app.
final class WallTileFolderTests: XCTestCase {
    private let home = URL(fileURLWithPath: "/Users/potter", isDirectory: true)

    private func start(_ typed: String?, real: Set<String>) -> String? {
        WallTileFolder.startingFolder(typed: typed, home: home) { real.contains($0.path) }?.path
    }

    func testAFolderThatIsThereIsWhereThePanelStarts() {
        let real: Set<String> = ["/Users/potter/Documents/Clayline tiles", "/Users/potter/Documents"]
        XCTAssertEqual(
            start("/Users/potter/Documents/Clayline tiles", real: real),
            "/Users/potter/Documents/Clayline tiles"
        )
        // The page's default is written with the home folder spelled out, but
        // a potter may type the short form.
        XCTAssertEqual(
            start("~/Documents/Clayline tiles", real: real),
            "/Users/potter/Documents/Clayline tiles"
        )
        XCTAssertEqual(start("  ~/Documents  ", real: real), "/Users/potter/Documents")
        XCTAssertEqual(start("~", real: ["/Users/potter"]), "/Users/potter")
    }

    func testAFolderNotMadeYetStartsAtTheNearestOneAboveIt() {
        let real: Set<String> = ["/Users/potter/Documents"]
        XCTAssertEqual(
            start("/Users/potter/Documents/Clayline tiles", real: real),
            "/Users/potter/Documents"
        )
        XCTAssertEqual(
            start("/Users/potter/Documents/Walls/Sea wall", real: real),
            "/Users/potter/Documents"
        )
        // Too far from anything real to be a useful place to start.
        XCTAssertNil(start("/a/b/c/d/e/f/g", real: ["/a"]))
    }

    func testNothingTypedOrNothingUsableLeavesThePanelToItsOwnChoice() {
        XCTAssertNil(start(nil, real: ["/Users/potter"]))
        XCTAssertNil(start("   ", real: ["/Users/potter"]))
        XCTAssertNil(start("Clayline tiles", real: ["/Users/potter"]))
        XCTAssertNil(start("/Volumes/Gone/tiles", real: []))
    }

    func testThePanelNeverStartsInsideAnApplication() {
        let inside = "/Applications/Clayline.app/Contents/Resources/Gallery"
        XCTAssertNil(start(inside, real: [inside]))
        XCTAssertNil(
            start(inside + "/New wall", real: [inside])
        )
        XCTAssertTrue(WallTileFolder.insideAnApplication(URL(fileURLWithPath: inside)))
        XCTAssertFalse(
            WallTileFolder.insideAnApplication(URL(fileURLWithPath: "/Users/potter/Documents"))
        )
    }
}
