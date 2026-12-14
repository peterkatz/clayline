import Foundation
import Testing
@testable import Clayline

@MainActor
struct NavigationSettingsTests {
    @Test
    func reversedAxesSurviveLaunchAndRestoreSeparately() throws {
        let suite = "Clayline.navigation.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let preferences = NavigationPreferences(defaults: defaults)
        #expect(preferences.reversed.isEmpty)
        for axis in NavigationPreferences.Axis.allCases {
            preferences.set(axis, reversed: true)
        }
        let nextLaunch = NavigationPreferences(defaults: defaults)
        #expect(nextLaunch.reversed == Set(NavigationPreferences.Axis.allCases))
        nextLaunch.restore([.horizontal, .vertical, .pan, .scroll])
        #expect(nextLaunch.reversed == [.twist, .tilt, .roll, .slide, .lift, .push])
        nextLaunch.set(.tilt, reversed: false)
        let newProject = NavigationPreferences(defaults: defaults)
        #expect(newProject.reversed == [.twist, .roll, .slide, .lift, .push])
        newProject.restore(NavigationPreferences.Axis.allCases)
        #expect(defaults.object(forKey: NavigationPreferences.defaultsKey) == nil)
        #expect(defaults.object(forKey: StudioSettingsStore.defaultsKey) == nil)
    }
}
