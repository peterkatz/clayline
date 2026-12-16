"""Studio appearance applies on first paint and lives outside the document."""

import subprocess
from pathlib import Path

STATIC = Path(__file__).parents[1] / "src/clayline/webui/static"


def test_appearance_follows_system_unless_overridden_and_keeps_native_settings_separate():
    script = """
        const assert = require("node:assert/strict");
        const source = require("node:fs").readFileSync(process.argv[1], "utf8");
        function open({native, stored, blocked} = {}) {
          const events = {}, themes = [], writes = [];
          const root = {dataset:{}}, meta = {};
          const menu = {
            hidden:true, selectedOptions:[{textContent:"Choice"}],
            addEventListener(type, fn) { events.menu = fn; },
          };
          const system = {matches:true, addEventListener(type, fn) { events.system=fn; }};
          const doc = {
            documentElement:root, getElementById:()=>menu,
            querySelector(q) { return q.startsWith("meta") ? meta : events.ready ? menu : null; },
            addEventListener(type, fn) { events.ready=fn; },
          };
          const window = {
            matchMedia:()=>system, claylineNativeAppearance:native,
            addEventListener(type, fn) { events[type]=fn; },
            dispatchEvent(e) { assert.equal(e.type,"claylineappearance"); themes.push(e.detail); },
            get localStorage() {
              assert.equal(native, undefined);
              if (blocked) throw Error("private store");
              return {getItem:()=>stored, setItem:(key,value)=>writes.push([key,value])};
            },
          };
          class CustomEvent { constructor(type,{detail}) { this.type=type;this.detail=detail; } }
          require("node:vm").runInNewContext(source, {window,document:doc,CustomEvent});
          assert(root.dataset.theme);
          assert(meta.content);
          events.ready?.();
          return {menu,events,themes,writes,system,api:window.claylineAppearance};
        }
        const browser = open({stored:"unknown"});
        assert.equal(browser.menu.value, "system");
        assert.equal(browser.menu.hidden, false);
        assert.equal(browser.api.dark, true);
        browser.system.matches=false;
        browser.events.system();
        browser.events.menu({target:{value:"dark"}});
        browser.events.system();
        assert.deepEqual(browser.themes,["dark","light","dark"]);
        assert.deepEqual(browser.writes,[["clayline-appearance","dark"]]);
        browser.events.storage({key:"clayline-appearance",newValue:"light"});
        assert.equal(browser.api.dark, false);
        assert.equal(browser.menu.value,"light");
        assert.equal(open({stored:"light"}).api.dark, false);
        const privateWindow = open({blocked:true});
        privateWindow.events.menu({target:{value:"light"}});
        assert.equal(privateWindow.api.dark, false);
        const mac = open({native:"light"});
        assert.equal(mac.menu.hidden, true);
        assert.equal(mac.api.dark, false);
        mac.api.set("system");
        assert.equal(mac.api.dark, true);
        mac.api.set("dark");
        mac.system.matches=false;
        mac.events.system();
        assert.deepEqual(mac.themes, ["light","dark"]);
        assert.deepEqual(mac.writes, []);
    """
    subprocess.run(["node", "-e", script, STATIC / "appearance.js"], check=True, timeout=15)
