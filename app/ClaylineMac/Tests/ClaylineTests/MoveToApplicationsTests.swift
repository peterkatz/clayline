import XCTest
@testable import Clayline

/// Where a copy of Clayline sits decides whether it offers to move itself
/// into Applications (0.16.0): only where a download lands.
final class MoveToApplicationsTests: XCTestCase {
    private let home = URL(fileURLWithPath: "/Users/potter", isDirectory: true)

    private func placement(_ path: String, translocated: Bool = false) -> MoveToApplications.Placement {
        MoveToApplications.placement(
            of: URL(fileURLWithPath: path, isDirectory: true),
            home: home,
            isTranslocated: translocated
        )
    }

    func testApplicationsFoldersAreHome() {
        XCTAssertEqual(placement("/Applications/Clayline.app"), .applications)
        XCTAssertEqual(placement("/Applications/Pottery/Clayline.app"), .applications)
        XCTAssertEqual(placement("/Users/potter/Applications/Clayline.app"), .applications)
    }

    func testDownloadLandingPlacesOfferTheMove() {
        XCTAssertEqual(placement("/Users/potter/Downloads/Clayline.app"), .offer)
        XCTAssertEqual(placement("/Users/potter/Downloads/Clayline 2.app"), .offer)
        XCTAssertEqual(placement("/Users/potter/Downloads/Clayline-0.16.0/Clayline.app"), .offer)
        XCTAssertEqual(placement("/Users/potter/Desktop/Clayline.app"), .offer)
        XCTAssertEqual(placement("/Volumes/Clayline/Clayline.app"), .offer)
    }

    func testHiddenReadOnlyCopyOffersTheMove() {
        XCTAssertEqual(
            placement("/private/var/folders/x/y/T/AppTranslocation/ABCD/d/Clayline.app"),
            .offer
        )
        XCTAssertEqual(placement("/somewhere/odd/Clayline.app", translocated: true), .offer)
    }

    func testOtherPlacesAreLeftAlone() {
        // A build folder, or a copy someone keeps on purpose elsewhere.
        XCTAssertEqual(placement("/Users/potter/Developer/clayline/build/Clayline.app"), .leave)
        XCTAssertEqual(placement("/Users/potter/Tools/Clayline.app"), .leave)
        // A folder that only starts like Applications is not Applications.
        XCTAssertEqual(placement("/ApplicationsOld/Clayline.app"), .leave)
        XCTAssertEqual(placement("/Users/potter/DownloadsArchive/Clayline.app"), .leave)
    }

    func testDestinationAlwaysUsesThePlainName() {
        let applications = URL(fileURLWithPath: "/Applications", isDirectory: true)
        XCTAssertEqual(
            MoveToApplications.destination(applications: applications, displayName: "Clayline").path,
            "/Applications/Clayline.app"
        )
    }

    func testAnOlderDownloadNeverReplacesANewerCopy() {
        XCTAssertTrue(MoveToApplications.installedIsNewer(installed: "59", running: "58"))
        XCTAssertTrue(MoveToApplications.installedIsNewer(installed: "100", running: "99"))
        XCTAssertFalse(MoveToApplications.installedIsNewer(installed: "58", running: "58"))
        XCTAssertFalse(MoveToApplications.installedIsNewer(installed: "57", running: "58"))
        XCTAssertFalse(MoveToApplications.installedIsNewer(installed: nil, running: "58"))
    }

    /// The shipped Info.plist names the update list and the key updates must
    /// be signed with; without them the updater cannot run.
    func testInfoPlistCarriesTheUpdateSettings() throws {
        let plistURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Info.plist")
        let data = try Data(contentsOf: plistURL)
        let info = try XCTUnwrap(
            PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any]
        )
        XCTAssertEqual(info["SUFeedURL"] as? String, "https://peterkatz.github.io/clayline/appcast.xml")
        let key = try XCTUnwrap(info["SUPublicEDKey"] as? String)
        XCTAssertEqual(Data(base64Encoded: key)?.count, 32)
        XCTAssertEqual(info["SUVerifyUpdateBeforeExtraction"] as? Bool, true)
    }
}
