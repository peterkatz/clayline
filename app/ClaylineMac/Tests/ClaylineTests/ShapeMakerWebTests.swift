import Testing
import WebKit
@testable import Clayline

/// Exercise the actual editor in the same WebKit engine used by the sheets.
/// Only the GPU view is omitted. Done still produces a real source OBJ.
@MainActor
struct ShapeMakerWebTests {
    private func editor() async throws -> WKWebView {
        let directory = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().appendingPathComponent("../../../../src/clayline/webui/static")
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let view = WKWebView(frame: CGRect(x: 0, y: 0, width: 1280, height: 800), configuration: config)
        _ = try await view.evaluateJavaScript("""
            document.head.innerHTML = '<meta name="theme-color">';
            document.body.innerHTML = '<button id="weaveShapeMaker"></button>';
            window.claylineNativeAppearance = "dark";
            window.ClaylineVesselPreview = () => ({update() {}, dispose() {}});
            void 0
            """)
        for name in ["shape-maker.css", "appearance.css"] {
            let css = try String(contentsOf: directory.appendingPathComponent(name), encoding: .utf8)
            _ = try await view.callAsyncJavaScript(
                "document.head.appendChild(document.createElement('style')).textContent = css;",
                arguments: ["css": css], in: nil, contentWorld: .page
            )
        }
        for name in ["appearance", "shell", "studio-state", "vessel-geometry", "shape-maker"] {
            let source = try String(contentsOf: directory.appendingPathComponent(name + ".js"), encoding: .utf8)
            _ = try await view.evaluateJavaScript(source)
        }
        _ = try await view.evaluateJavaScript("""
            const maker = window.claylineShapeMaker;
            const pick = key => document.querySelector('#shapeMaker [data-' + key + ']');
            const tap = key => pick(key).click();
            const enter = (key, n) => {
              const field = pick('number=' + key);
              field.value = n;
              field.dispatchEvent(new Event("change", {bubbles:true}));
            };
            let saved;
            const openShape = (file = null) => maker.request(file, {}, source => {
              saved = source;
              return true;
            }, {on:true, count:3});
            maker.sync(null, false);
            openShape();
            """)
        return view
    }

    @Test
    func shapeDraftKeepsIndependentEndsAndReachThroughHistoryAndAppearanceChanges() async throws {
        let view = try await editor()
        let result = try await view.callAsyncJavaScript("""
            tap("outline=Star");
            const linked = pick("rim=Star").getAttribute("aria-pressed") === "true";
            tap("rim=Triangle");
            tap("profile=Vase");
            enter("start", 15);
            enter("end", 94);
            enter("above", 31.5);
            enter("below", 15.2);
            const draft = document.querySelector(".sm-fill").getAttribute("d");
            const color = () => getComputedStyle(document.getElementById("shapeMaker")).backgroundColor;
            const dark = color();
            window.claylineAppearance.set("light");
            const changed = color() !== dark;
            tap("action=auto");
            const different = document.querySelector(".sm-fill").getAttribute("d") !== draft;
            maker.step("undo");
            tap("action=match");
            maker.step("undo");
            const restored = document.querySelector(".sm-fill").getAttribute("d") === draft;
            tap("action=done");
            const header = (await saved.slice(0, 4096).text()).split("\\n")[0];
            const shape = JSON.parse(header.slice("# Clayline vessel v2 ".length));
            return [
              linked, changed, different, restored, header.startsWith("# Clayline vessel v2 "),
              shape.footprint === "star", shape.rim.footprint === "polygon", shape.rim.count === 3,
              shape.transition[0] === .15 && shape.transition[1] === .94,
              Math.abs(shape.handles[2][1] * .32 * shape.height - 31.5) < 1e-6,
              Math.abs(shape.handles[2][0] * .2 * shape.height - 15.2) < 1e-6
            ];
            """, arguments: [:], in: nil, contentWorld: .page) as? [Bool]
        #expect(result == Array(repeating: true, count: 11))
    }

    @Test
    func clickThenDeleteUsesTheSelectedDotAndLeavesFieldsAndBaseAlone() async throws {
        let view = try await editor()
        let result = try await view.callAsyncJavaScript("""
            const dots = () => document.querySelectorAll("#shapeMaker [data-point]").length;
            const key = (key, repeat = false) => document.activeElement.dispatchEvent(
              new KeyboardEvent("keydown", {key, repeat, bubbles:true, cancelable:true}));
            tap("profile=Bottle");
            const plot = document.querySelector(".sm-plot");
            // Synthetic pointer events have no system pointer to capture.
            plot.setPointerCapture = () => {};
            pick('point="2"').dispatchEvent(new PointerEvent("pointerdown", {bubbles:true, pointerId:1}));
            plot.dispatchEvent(new PointerEvent("pointerup", {bubbles:true, pointerId:1}));
            if (document.activeElement !== pick('point="2"')) return "dot did not take focus";
            key("Backspace");
            key("Backspace", true);
            if (dots() !== 5) return "one press should remove one dot";
            maker.step("undo");
            if (dots() !== 6) return "undo";
            tap('point="0"');
            key("Delete");
            if (dots() !== 6) return "lost the base";
            tap('point="2"');
            pick("number=width").focus();
            if (!key("Backspace") || dots() !== 6) return "field";
            tap('point="2"');
            key("Delete");
            return dots() === 5 ? "ok" : "forward delete";
            """, arguments: [:], in: nil, contentWorld: .page) as? String
        #expect(result == "ok")
    }

    @Test
    func deletingTheRimTrimsToSuccessiveDotsAndKeepsTheLastOne() async throws {
        let view = try await editor()
        let result = try await view.callAsyncJavaScript("""
            tap("profile=Bottle");
            tap("outline=Flower");
            tap("rim=Star");
            tap('point="2"');
            enter("width", 97.32);
            const value = key => pick("number=" + key).valueAsNumber;
            const dots = () => document.querySelectorAll("#shapeMaker [data-point]").length;
            const trim = () => document.activeElement.dispatchEvent(
              new KeyboardEvent("keydown", {key:"Backspace", bubbles:true, cancelable:true}));
            const path = () => document.querySelector(".sm-fill").getAttribute("d");
            const original = path();
            tap('point="5"');
            for (const [z,d,count] of [[163.4,33,5],[134.16,38,4],[92.88,97.32,3],[36.12,100,2]]) {
              trim();
              if (value("height") !== z || value("width") !== d || dots() !== count) return "trim at "+z;
              if (value("rise") !== z || document.activeElement.dataset.point !== String(count-1)) return "lost rim";
            }
            if (!pick("action=remove").disabled) return "one dot above the base";
            trim();
            if (dots() !== 2) return "lost last dot";
            for (let i=0; i<4; i++) maker.step("undo");
            if (original !== path() || value("height") !== 172) return "undo";
            tap("profile=Cone");
            tap("top=closed");
            tap('point="2"');
            tap("action=remove");
            if (value("height") !== 60 || value("width") !== 50 || dots() !== 2) return "tip";
            if (pick("top=open").getAttribute("aria-pressed") !== "true") return "cone stayed closed";
            tap("action=done");
            const header = (await saved.slice(0, 4096).text()).split("\\n")[0];
            const shape = JSON.parse(header.slice("# Clayline vessel v2 ".length));
            return shape.footprint + " to " + shape.rim.footprint;
            """, arguments: [:], in: nil, contentWorld: .page) as? String
        #expect(result == "flower to star")
    }

    @Test
    func rotatingAGripKeepsTheTangentSmoothUntilOptionDrag() async throws {
        let view = try await editor()
        let result = try await view.callAsyncJavaScript("""
            tap("profile=Bottle");
            tap('point="2"');
            enter("width", 97.32);
            enter("above", 28.19);
            enter("below", 18.92);
            const plot = document.querySelector(".sm-plot");
            plot.setPointerCapture = () => {};
            const upper = pick("grip=above"), lower = pick("grip=below"), dot = pick('point="2"');
            const position = el => [parseFloat(el.style.left), parseFloat(el.style.top)];
            const drag = (dx, dy, altKey = false) => {
              const dispatch = (target, kind, x, y) => target.dispatchEvent(new PointerEvent(kind, {
                pointerId:7, clientX:200+x, clientY:200+y, bubbles:true, altKey, cancelable:true
              }));
              dispatch(upper, "pointerdown", 0, 0);
              dispatch(plot, "pointermove", dx, dy);
              dispatch(plot, "pointerup", dx, dy);
            };
            const [x, y] = position(dot);
            const [u, v] = position(upper);
            drag(-18, 3);
            const [a,b] = position(upper), [c,d] = position(lower);
            if (Math.abs(a-u+18) > .05 || Math.abs(b-v-3) > .05) return "missed pointer";
            if (Math.abs((a-x)*(d-y)-(c-x)*(b-y)) > .2 || c <= x) return "not aligned";
            if (pick("number=width").valueAsNumber !== 97.32) return "moved dot";
            const path = () => document.querySelector(".sm-fill").getAttribute("d");
            const linked = path();
            drag(12, -2, true);
            if (linked === path() || Math.abs(position(lower)[0] - c) > .01) return "option";
            if (pick("action=link").getAttribute("aria-pressed") !== "false") return "still linked";
            maker.step("undo");
            if (path() !== linked) return "undo";
            maker.step("redo");
            const split = path();
            tap('point="5"');
            for (let i=0; i<3; i++) tap("action=remove");
            const trimmed = path();
            if (pick("number=width").valueAsNumber !== 97.32) return "lost shoulder";
            const finalGrip = pick("number=below").valueAsNumber;
            tap('point="1"');
            if (path() !== trimmed) return "selection zoom";
            for (let i=0; i<3; i++) maker.step("undo");
            if (path() !== split) return "undo trim";
            tap('point="2"');
            if (pick("number=below").valueAsNumber !== finalGrip) return "lower grip changed";
            tap("action=done");
            const header = (await saved.slice(0, 4096).text()).split("\\n")[0];
            const shape = JSON.parse(header.slice("# Clayline vessel v2 ".length));
            if (shape.handles[2].length !== 4 || shape.diameter <= 100) return "missing control";
            return "ok";
            """, arguments: [:], in: nil, contentWorld: .page) as? String
        #expect(result == "ok")
    }

    @Test
    func reopenedRecipeSurvivesCancelAndAnotherEditInWebKit() async throws {
        let view = try await editor()
        let result = try await view.callAsyncJavaScript("""
            tap("outline=Star");
            tap("rim=Triangle");
            tap("profile=Vase");
            enter("start", 12);
            enter("end", 92);
            enter("above", 28);
            enter("below", 16);
            tap("action=done");
            // A project reload gives us a new File, outside the recipe cache.
            const file = new File([saved], saved.name);
            const button = document.getElementById("weaveShapeMaker");
            const ready = new Promise(resolve => {
              const observer = new MutationObserver(() => {
                if (!button.hidden) { observer.disconnect(); resolve(true); }
              });
              observer.observe(button, {attributes: true, attributeFilter: ["hidden"]});
              setTimeout(() => { observer.disconnect(); resolve(false); }, 3000);
            });
            maker.sync(file, false);
            if (!(await ready)) return "no Edit action";
            openShape(file);
            tap("action=match");
            tap("action=auto");
            maker.close();
            if (maker.isOpen() || document.querySelector("#shapeMaker")) return "still open";
            openShape(file);
            const value = key => pick("number=" + key).valueAsNumber;
            if (value("above") !== 28 || value("below") !== 16) return "lost handles";
            if (value("start") !== 12 || value("end") !== 92) return "lost transition";
            if (pick("rim=Triangle").getAttribute("aria-pressed") !== "true") return "lost rim";
            if (!pick("action=undo").disabled) return "inherited draft history";
            tap("rim=Circle");
            tap("action=done");
            const header = (await saved.slice(0, 4096).text()).split("\\n")[0];
            const shape = JSON.parse(header.slice("# Clayline vessel v2 ".length));
            return shape.footprint + " to " + shape.rim.footprint;
            """, arguments: [:], in: nil, contentWorld: .page) as? String
        #expect(result == "star to circle")
    }

    @Test
    func invalidFieldsKeepTheDraftOpenAndMatchingEndsRemainCompatible() async throws {
        let view = try await editor()
        let result = try await view.callAsyncJavaScript("""
            tap("rim=Circle");
            enter("start", 73);
            tap("action=done");
            if (!maker.isOpen() || saved) return "accepted invalid transition";
            enter("end", 100);
            enter("start", 20);
            tap("action=match");
            enter("above", 500);
            tap("action=done");
            if (!maker.isOpen() || saved) return "accepted invalid reach";
            enter("above", 16);
            tap("action=auto");
            tap("action=done");
            return (await saved.slice(0, 21).text());
            """, arguments: [:], in: nil, contentWorld: .page) as? String
        #expect(result == "# Clayline vessel v1 ")
    }
}
