"""Only projects with per-weave band spacing need the new settings version."""

import json
from dataclasses import replace

from test_project_file import _run_node

from clayline.wave import pattern_to_json
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings
from clayline.webui.app import weave_settings_schema


def test_band_spacing_selects_v5_for_the_server_and_project_file() -> None:
    rotated = WeaveSettings(
        rotate_deg=63, rotate_design=True, stretch_mode="linear", stretch_ratio=2.19
    )
    original = Pattern(settings=rotated)
    primary = Pattern(settings=replace(rotated, band_spacing_mm=14))
    muted = ExtraWeave(rotate_deg=-90, rotate_design=True, band_spacing_mm=10, wave_on=False)
    extra = Pattern(extra_weaves=(ExtraWeave(), muted))
    v4, v5 = "clayline.weave-settings.v4", "clayline.weave-settings.v5"
    snapshots = []
    for pattern, expected in [(original, v4), (primary, v5), (extra, v5)]:
        for supports in (False, True):
            schema = weave_settings_schema(pattern, has_supports=supports)
            assert schema == expected
            settings: dict[str, object] = {
                "schema": schema,
                "pattern_json": pattern_to_json(pattern),
            }
            if supports:
                settings["support_settings"] = {"schema_version": 1, "placements": []}
            snapshots.append(settings)

    result = _run_node(
        """
        const codec = require(process.argv[1]);
        const assert = require("node:assert");
        const write = (settings) => codec.write({ mode: "weave", settings, sources: [] });
        (async () => {
          const reopened = [];
          for (const settings of JSON.parse(process.argv[2])) {
            const file = await write(settings);
            const project = await codec.read(new Uint8Array(await file.arrayBuffer()));
            reopened.push(project.settings);
            const schema = settings.schema.endsWith(".v5")
              ? "clayline.weave-settings.v4" : "clayline.weave-settings.v5";
            await assert.rejects(write({ ...settings, schema }), /settings must be/);
          }
          console.log(JSON.stringify(reopened));
        })();
        """,
        json.dumps(snapshots),
    )
    assert result == snapshots
