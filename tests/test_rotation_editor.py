"""Whole-design rotation is an explicit, per-weave choice in both editors."""

from weave_page_rig import run_page

_EDITOR = """
    weaveMode.activate();
    const api = weaveMode.surface;
    const turns = (entries = api.patterns().entries) => entries.map(({ settings }) =>
      [settings.rotate_deg, settings.rotate_design]);
    const savedTurns = (pattern) => turns([pattern, ...(pattern.extra_weaves || [])]);
"""


def test_legacy_angles_are_not_upgraded_by_another_edit_or_a_round_trip() -> None:
    result = run_page(
        _EDITOR
        + """
        api.edit([{fields: {shape: "square", rotate_deg: 67, twist: 0.065}}]);
        api.add();
        api.edit([{fields: {shape: "sine", rotate_deg: -30}}]);
        const original = page.weaveSettingsSnapshot();
        out.original = savedTurns(JSON.parse(original.pattern_json));

        api.edit([{index: 0, fields: {rotate_deg: 63, rotate_design: true}}]);
        out.parked = turns();
        const saved = page.weaveSettingsSnapshot();
        const project = await codec.read(await codec.write({
          mode: "weave", settings: saved,
          sources: [{name: "form.obj", bytes: new TextEncoder().encode("v 0 0 0")}],
        }));
        out.valid = page.validWeaveSettings(project.settings);
        out.saved = savedTurns(JSON.parse(project.settings.pattern_json));

        page.applyWeaveSettings(original, {settle: false});
        api.edit([{index: 0, fields: {amplitude: 1.2}}, {index: 1, fields: {twist: 0.1}}]);
        out.legacy = turns();
        page.applyWeaveSettings(project.settings, {settle: false});
        api.edit([{index: 0, fields: {amplitude: 2.3}}, {index: 1, fields: {wavelength: 35}}]);
        out.reopened = turns();
        api.select(0);
        api.edit([{fields: {rotate_deg: 0, rotate_design: true}}]);
        out.reset = turns();
        type("#weaveWaveRotate", "40");
        out.direct = turns();
        """,
        studio_controls=True,
    )
    assert result["valid"]
    assert result["original"] == result["legacy"] == [[67, None], [-30, None]]
    assert result["parked"] == result["saved"] == result["reopened"] == [[63, True], [-30, None]]
    assert result["reset"] == [[None, None], [-30, None]]
    assert result["direct"] == [[40, None], [-30, None]]


def test_an_extra_weave_keeps_its_own_rotation_through_undo_and_reload() -> None:
    result = run_page(
        _EDITOR
        + """
        api.edit([{fields: {shape: "sine", rotate_deg: 67}}]);
        api.add();
        api.edit([{fields: {shape: "triangle", rotate_deg: 63}}]);
        api.edit([{fields: {rotate_deg: 63, rotate_design: true}}]);
        out.turned = turns();
        weaveMode.undo(); await settle(500);
        out.undone = turns();
        weaveMode.redo(); await settle(500);
        out.redone = turns();
        api.add();
        api.edit([{fields: {shape: "sine", rotate_deg: -45}}]);
        const saved = page.weaveSettingsSnapshot();
        api.select(1);
        api.edit([{fields: {rotate_deg: 0}}]);
        out.reset = turns();
        const input = $("#weavePatternFile");
        input.files = [new File([saved.pattern_json], "rotations.clayline-weave.json")];
        input.dispatchEvent(new Event("change", {bubbles: true}));
        await settle(1000);
        api.edit([{fields: {twist: 0.075}}]);
        api.select(0);
        out.reopened = turns();
        """,
        studio_controls=True,
    )
    assert result["turned"] == result["redone"] == [[67, None], [63, True]]
    assert result["undone"] == [[67, None], [63, None]]
    assert result["reset"] == [[67, None], [None, None], [-45, None]]
    assert result["reopened"] == [[67, None], [63, True], [-45, None]]


def test_copy_to_wall_preserves_each_weaves_rotation_and_keeps_edits_local() -> None:
    result = run_page(
        "window.claylineWallStudio = {};"
        + _EDITOR
        + """
        api.edit([{fields: {shape: "sine", rotate_deg: 63, rotate_design: true}}]);
        api.add();
        api.edit([{fields: {shape: "triangle", rotate_deg: -15}}]);
        page.S.file = new File(["v 0 0 0"], "form.obj");
        click("#tessellationsModeButton"); await settle(500);
        out.blank = turns();
        out.copied = weaveMode.copyMeshSurface();
        out.wall = savedTurns(weaveMode.wallPattern().pattern);
        api.edit([{fields: {rotate_deg: -30, rotate_design: true}}]);
        click("#weaveModeButton"); await settle(500);
        out.mesh = turns();
        click("#tessellationsModeButton"); await settle(500);
        out.returned = turns();
        """,
        tessellations=True,
        studio_controls=True,
    )
    assert result["blank"] == [[None, None]]
    assert result["copied"]
    assert result["wall"] == result["mesh"] == [[63, True], [-15, None]]
    assert result["returned"] == [[63, True], [-30, True]]


def test_turning_a_wall_replaces_both_halves_of_a_tile_rotation() -> None:
    from test_tessellations_page import _run
    from test_tessellations_same_pattern import WALL_PAGE

    result = _run(
        "window.claylineWallStudio = {};"
        + _EDITOR
        + """
        click("#tessellationsModeButton"); await settle(1000);
        """
        + WALL_PAGE
        + """
        api.edit([{fields: {shape: "sine", rotate_deg: 15}}]);
        api.add();
        api.edit([{fields: {shape: "sine", rotate_deg: 25}}]);
        await settle(1000);
        point("click", 25, 125);
        await settle(300);
        await openTile();
        // The tile changes only the mode on the first weave, only the angle
        // on the second. Its depth is independent of both rotations.
        api.edit([{index: 0, fields: {rotate_deg: 15, rotate_design: true, amplitude: 1.25}},
                  {index: 1, fields: {rotate_deg: 45}}]);
        await settle(1000);
        click("#tessellationsModeButton"); await settle(1000);
        const own = () => Object.values(wall.state().job.tile_settings)[0].weaves;
        out.before = own();
        api.edit([{index: 0, fields: {rotate_deg: 20}},
                  {index: 1, fields: {rotate_deg: 25, rotate_design: true}}]);
        await settle(1000);
        out.after = own();
        click("#weaveModeButton"); await settle(1000);
        out.tile = turns();
        """,
        studio_controls=True,
    )
    assert result["before"] == [{"amplitude": 1.25, "rotate_design": True}, {"rotate_deg": 45}]
    assert result["after"] == [{"amplitude": 1.25}]
    assert result["tile"] == [[20, None], [25, True]]
