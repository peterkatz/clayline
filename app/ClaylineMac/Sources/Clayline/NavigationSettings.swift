import AppKit
import SwiftUI
import WebKit

enum StudioAppearance: String, CaseIterable {
    case system, light, dark
    static let defaultsKey = "clayline.appearance.v1"

    static func saved(in defaults: UserDefaults = .standard) -> Self {
        Self(rawValue: defaults.string(forKey: defaultsKey) ?? "") ?? .system
    }

    var native: NSAppearance? {
        switch self {
        case .system: nil
        case .light: NSAppearance(named: .aqua)
        case .dark: NSAppearance(named: .darkAqua)
        }
    }
}

/// Stored in the preview's app domain, never in the document or Undo stack.
/// The sheet and studio use the same web view, even if the server port changes.
@MainActor
final class NavigationPreferences: ObservableObject {
    enum Axis: String, CaseIterable {
        case horizontal, vertical, pan, scroll
        case twist, tilt, roll, slide, lift, push
    }

    static let defaultsKey = "clayline.navigation.reversed.v1"
    private let defaults: UserDefaults
    private weak var webView: WKWebView?
    @Published private(set) var reversed: Set<Axis>
    @Published private(set) var appearance: StudioAppearance

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        reversed = Set((defaults.stringArray(forKey: Self.defaultsKey) ?? []).compactMap(Axis.init))
        appearance = .saved(in: defaults)
    }

    func setAppearance(_ next: StudioAppearance) {
        guard next != appearance else { return }
        appearance = next
        defaults.set(next.rawValue, forKey: StudioAppearance.defaultsKey)
        NSApp?.appearance = next.native
        sync()
    }

    func attach(_ webView: WKWebView?) {
        self.webView = webView
        sync()
    }

    func set(_ axis: Axis, reversed value: Bool) {
        var next = reversed
        if value { next.insert(axis) } else { next.remove(axis) }
        apply(next)
    }

    func restore(_ axes: [Axis]) {
        apply(reversed.subtracting(axes))
    }

    private var keys: [String] { reversed.map(\.rawValue).sorted() }

    private func apply(_ next: Set<Axis>) {
        guard next != reversed else { return }
        reversed = next
        if next.isEmpty { defaults.removeObject(forKey: Self.defaultsKey) }
        else { defaults.set(keys, forKey: Self.defaultsKey) }
        sync()
    }

    private func sync() {
        webView?.callAsyncJavaScript(
            "window.claylineNavigation?.configure(axes); window.claylineAppearance?.set(appearance)",
            arguments: ["axes": keys, "appearance": appearance.rawValue], in: nil, in: .page,
            completionHandler: nil
        )
    }
}

/// A separate window can stay open while the artist tries a direction in
/// the Edit Weaves sheet. Both the app menu and the camera gear open it.
@MainActor
final class NavigationSettingsWindow {
    let preferences = NavigationPreferences()
    private var window: NSWindow?

    func show() {
        if let window {
            window.makeKeyAndOrderFront(nil)
            return
        }
        let view = NavigationSettings(preferences: preferences) { [weak self] in
            self?.window?.close()
        }
        let settings = NSWindow(contentViewController: NSHostingController(rootView: view))
        settings.title = "Settings"
        settings.styleMask = [.titled, .closable]
        settings.isReleasedWhenClosed = false
        if !settings.setFrameUsingName("ClaylineNavigation") { settings.center() }
        settings.setFrameAutosaveName("ClaylineNavigation")
        window = settings
        settings.makeKeyAndOrderFront(nil)
    }
}

private struct NavigationSettings: View {
    typealias Axis = NavigationPreferences.Axis
    @ObservedObject var preferences: NavigationPreferences
    @State private var spaceMouse = false
    let dismiss: () -> Void

    private var axes: [Axis] {
        spaceMouse ? [.twist, .tilt, .roll, .slide, .lift, .push] : [.horizontal, .vertical, .pan, .scroll]
    }

    private func direction(_ axis: Axis, _ title: String, _ hint: String) -> some View {
        Toggle(isOn: Binding(
            get: { preferences.reversed.contains(axis) },
            set: { preferences.set(axis, reversed: $0) }
        )) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                Text(hint).font(.caption).foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .toggleStyle(.switch)
        .accessibilityIdentifier("reverse-" + axis.rawValue)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 20) {
                Label("Appearance", systemImage: "circle.lefthalf.filled")
                    .font(.headline)
                Picker("Appearance", selection: Binding(
                    get: { preferences.appearance },
                    set: { preferences.setAppearance($0) }
                )) {
                    ForEach(StudioAppearance.allCases, id: \.self) { mode in
                        Text(mode.rawValue.capitalized).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
            }
            Divider().padding(.vertical, 16)
            Label("Navigation", systemImage: "move.3d")
                .font(.title2.bold()).padding(.bottom, 12)
            Picker("Device", selection: $spaceMouse) {
                Text("Mouse & Trackpad").tag(false)
                Text("SpaceMouse").tag(true)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .padding(.bottom, 16)

            GroupBox {
                VStack(alignment: .leading, spacing: 9) {
                    if spaceMouse {
                        direction(.twist, "Reverse twist", "Turn left and right")
                        Divider()
                        direction(.tilt, "Reverse tilt", "Turn over the top and underneath")
                        Divider()
                        direction(.roll, "Reverse roll", "Rotate around the line of sight in Edit Weaves and Mesh Mode")
                        Divider()
                        direction(.slide, "Reverse slide", "Pan left and right")
                        Divider()
                        direction(.lift, "Reverse lift", "Pan up and down")
                        Divider()
                        direction(.push, "Reverse push and pull", "Zoom in and out")
                    } else {
                        direction(.horizontal, "Reverse horizontal orbit", "Drag left and right to turn the piece")
                        Divider()
                        direction(.vertical, "Reverse vertical orbit", "Drag up and down to tilt the piece")
                        Divider()
                        direction(.pan, "Reverse pan", "Shift-drag or right-drag to move the view")
                        Divider()
                        direction(.scroll, "Reverse scroll zoom", "Scroll with the wheel or two fingers to zoom")
                    }
                }
                .padding(9)
            }
            Text("Changes apply immediately to 3D views on this Mac.")
                .font(.callout).foregroundStyle(.secondary).padding(.top, 10)

            HStack {
                Button("Restore Defaults") { preferences.restore(axes) }
                    .disabled(preferences.reversed.isDisjoint(with: axes))
                    .help(spaceMouse ? "Reset SpaceMouse directions" : "Reset mouse and trackpad directions")
                Spacer()
                Button("Done") { dismiss() }
                    .keyboardShortcut(.defaultAction)
            }
            .padding(.top, 20)
        }
        .padding(20)
        .frame(width: 458)
        .fixedSize(horizontal: false, vertical: true)
    }
}
