# Control the running Mac app

The `studio` commands let you, Codex or Claude Code work on the **open Clayline window**. You see the changes and share the same Undo history. For a first look, try asking your agent to inspect a model.

> Use Clayline’s studio CLI to inspect the open piece. Tell me its dimensions, whether it has unsaved changes and what warnings need attention. Leave the piece and files unchanged.

## Connect to the window

Open [Clayline 0.32.0 or later](install.md#get-it-running), then run the bundled tool in Terminal. Adjust the path if you installed the app elsewhere.

```sh
CLAYLINE="/Applications/Clayline.app/Contents/Resources/Engine/ClaylineEngine"
"$CLAYLINE" studio sessions
"$CLAYLINE" studio inspect
```

Keep **`studio`** after the executable name. With the Python CLI, use `clayline studio inspect` or set `CLAYLINE=clayline` for these examples. For files on disk, `clayline weave` runs independently. The browser studio launched by `clayline ui` has no live connection.

If several studios respond, pick the right project in `sessions` and use its process ID on every call, as in `"$CLAYLINE" studio --pid 12345 inspect`. Check `mode`, the filename and `unsaved` before editing. Each mode can hold a separate project.

## Turn and resize a form

For a model open in **Mesh Mode**, save a copy, then set Z rotation to 15 degrees and target height to 120 mm in one undo step.

```sh
"$CLAYLINE" studio settings
"$CLAYLINE" studio save -o before-turn.clayline
"$CLAYLINE" studio configure '{"placement":{"rotation_deg":15,"fit_height":120}}'
"$CLAYLINE" studio wait
```

Check `dimensions_mm` and `sliced`. An existing slice updates after the change. For an unsliced form, run both commands below.

```sh
"$CLAYLINE" studio slice
"$CLAYLINE" studio wait --timeout 180
```

`wait` checks for completion or errors for up to 60 seconds by default. After a timeout, inspect again before repeating an edit. Use `stop` to cancel a Mesh Mode slice or check, and `undo` or `redo` to step through edits.

## Check the bottom and save the result

To inspect the [floor spiral](weave.md#how-the-bottom-prints), read the first layer of the exact path behind the preview.

```sh
"$CLAYLINE" studio moves --floor-only --layer 1 --count 200
```

Motion and layer numbers start at 1. Use `columns` to read each row. The `floors` summary covers one page of up to 2,000 moves. Keep the same filters and pass `next_start` as `--start` until it is `null`.

Check the warnings and [review the path before printing](printing.md#before-you-print). When `exportable` is true you can write the current G-code. These commands only write files.

```sh
"$CLAYLINE" studio save -o turned.clayline
"$CLAYLINE" studio gcode -o turned.gcode
```

**`save` writes a project copy.** Clayline still asks about unsaved work when you close it. Use **Command-S** to save through the app. `mesh -o PATH` copies the original mesh before placement and decoration. All three commands require `--force` to overwrite a file.

## Start a new piece or adjust a control

A `.clayline` project opens in its own mode. An SVG adds a drawing. In Tessellations a mesh opens as a relief, so choose Mesh Mode before opening a form.

```sh
"$CLAYLINE" studio mode weave
"$CLAYLINE" studio open "My vase.obj"
"$CLAYLINE" studio wait
"$CLAYLINE" studio controls rotate
```

To create a vessel in an empty Mesh Mode workspace, try this three-point Shape Maker recipe.

```sh
"$CLAYLINE" studio shape '{
  "footprint":"circle","count":5,"depth":0.33,"roundness":0.24,
  "diameter":80,"height":110,"twist":0,
  "points":[[0,0.65],[0.45,1],[1,0.55]]
}'
"$CLAYLINE" studio wait
```

`open` and `shape` check for unsaved work before replacing a project. Use **`--replace`** only when you mean to discard that work.

| Command | What it does |
| --- | --- |
| `mode draw` | Switch to Draw in Clay. Use `slice` and `gcode` once the drawing is ready. |
| `mode weave` | Switch to Mesh Mode for `configure`, `moves`, `mesh` and `stop`. |
| `mode tessellations` | Switch to the wall. Use **Review & save** in the app for the tile files. |
| `controls` | List control IDs, values and limits. Refresh after changing modes or rebuilding a row. |
| `set ID VALUE` | Set a number, text, option value or switch (`true` or `false`). |
| `click ID` | Press a studio button. Native macOS dialogs require a person to make the choice. |
| `settings` | Read the active project settings. Mesh Mode’s `configure` merges nested objects and replaces whole arrays. |

`configure`, `shape` and `request` accept a JSON object, `@file.json` or `-` for standard input. For example, `request '{"action":"inspect"}'` sends the named action directly.

## Access and privacy

**Any process running as your Mac user with access to the socket can read or edit open projects.** Clayline checks the connecting user on a private Unix socket under `~/Library/Application Support/Clayline/Automation/`. These commands use no network listener or separate agent sign-in. Choose trusted tools. Settings can include artwork, and an agent may send what it reads to its own service.

Successful commands print JSON to standard output. Failures return a nonzero exit code with a message on standard error. Each request and reply is limited to 96 MiB including JSON and base64 encoding. Use the app’s file panels for larger transfers.
