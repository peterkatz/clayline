import AppKit
import Testing
@testable import Clayline

@MainActor
struct NavigationSettingsTests {
    @Test
    func appearanceIsALaunchPreferenceIndependentOfProjectAndNavigation() throws {
        let suite = "Clayline.appearance.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        let oldAppearance = NSApp?.appearance
        defer {
            NSApp?.appearance = oldAppearance
            defaults.removePersistentDomain(forName: suite)
        }
        let preferences = NavigationPreferences(defaults: defaults)
        #expect(preferences.appearance == .system)
        for mode in [StudioAppearance.dark, .light, .system] {
            preferences.setAppearance(mode)
            #expect(NavigationPreferences(defaults: defaults).appearance == mode)
            let script = StudioSettingsStore(defaults: defaults).injectionSource()
            #expect(script.contains("window.claylineNativeAppearance = \"\(mode.rawValue)\""))
            #expect(defaults.object(forKey: NavigationPreferences.defaultsKey) == nil)
            #expect(defaults.object(forKey: StudioSettingsStore.defaultsKey) == nil)
        }
        defaults.set("unknown", forKey: StudioAppearance.defaultsKey)
        #expect(StudioAppearance.saved(in: defaults) == .system)
    }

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
