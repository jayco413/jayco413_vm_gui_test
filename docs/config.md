# `vm-gui-test.json` reference

A project describes its GUI test in one JSON file in its own repository (by convention
`tools/vm-gui-test/vm-gui-test.json`). Paths are relative to the repository root (the nearest folder with `.git`
above the file, or `root` relative to the file). Any field marked *per OS* may also be written as
`{"windows": ..., "linux": ...}`.

## Top level

| Field | Meaning |
|---|---|
| `name` | Short name; the guest folder is `<work_dir>/<name>` |
| `vms` | VM roles to test, from your settings (default `["windows", "ubuntu"]`) |
| `build` *per OS* | Host command that produces the app (run in the repository root through the shell). `{out}` is a per-OS build folder under the output folder |
| `artifact` *per OS* | The folder (or file) copied into the guest as `{app_dir}` |
| `app` *per OS* | The executable in the guest, e.g. `{app_dir}\\MyApp.exe`, `{app_dir}/MyApp` |
| `args`, `env`, `unset_env`, `cwd` *per OS* | Command-line arguments, environment to set / remove, working folder |
| `process` *per OS* | Process name (Windows: without `.exe`); used to stop the app, find UI Automation targets and filter event-log errors |
| `title` *per OS* | Regex of the main window title (Linux: used to find the window; default: any window of the process) |
| `window` *per OS* | `{"x":0,"y":0,"width":1000,"height":700}` or `{"maximize": true}`: placement after start |
| `state_env` | If the app can write its UI state as JSON: the environment variable naming that file. The harness sets it to `{state_file}` and reads the file before every check |
| `ready` | `{"expr": "...", "timeout": 60, "name": "..."}`: wait until this is true after start |
| `start_timeout` | Seconds to wait for the main window (default 60) |
| `files` | `[{"from": "repo/relative/path", "to": "name"}]`, copied to `{files}` in the guest |
| `install` *per OS* | Guest commands run after copying, before starting (Windows: PowerShell; Linux: bash, `sudo` allowed) |
| `steps` | The test (below) |
| `settle` | Seconds to wait after each input (default 0.8) |
| `checkpoint` | Checkpoint restored before the run (default from settings, `clean`; `null` to skip) |
| `check_errors` | Fail if the app logged unhandled exceptions (journal / Application event log); default `true` |
| `error_ignore` | Substrings of logged errors to ignore |
| `final_shot` | Screenshot `zz-end.png` after the steps (default `true`) |
| `stop_on_fail` | Stop at the first failing step (default `false`; also per step) |

Placeholders in strings: `{work}` (guest project folder), `{app_dir}`, `{files}`, `{state_file}`, `{sep}` (path
separator), and every `let` variable. `{{` and `}}` are literal braces.

## Steps

Each step is an object with exactly one action. Any step can have `"only": "windows"` or `"only": "linux"` and a
`"name"`.

| Step | Does |
|---|---|
| `{"check": "name", "expr": "...", "equals": v}` | Passes when `expr` equals `v`; or use `contains`, `matches` (regex), or nothing (truthy) |
| `{"let": {"L": "expr", ...}}` | Remember values for later expressions and placeholders |
| `{"click": "expr"}`, `double_click`, `right_click` | Click at a point: `(x, y)`, `[x, y]` or `"x,y"` in guest screen pixels |
| `{"drag": "expr", "by": [dx, dy]}` or `"to": "expr"` | Press, move in small steps, release |
| `{"key": "ctrl+Tab"}` | Key combination (`ctrl`, `alt`, `shift`, `super`, letters, digits, `F1`-`F24`, `Return`, `Tab`, `Escape`, arrows, `Home`, `End`, `PageUp`, `Delete`, …) |
| `{"type": "text"}` *per OS* | Type text (Windows: ASCII, no `;`) |
| `{"wait": 1.5}` | Sleep |
| `{"wait_until": "expr", "timeout": 30}` | Recorded as a check |
| `{"shot": "02-dragged"}` | Screenshot to `<output>/<vm>/02-dragged.png` |
| `{"window": "title regex", "exists": true, "timeout": 15}` | Check that a window with that title is (or is not) on screen |
| `{"uia": "invoke:Open;set:File name=x;toggle:Y;expand:Z;exists:W;wait:500;list"}` | Windows only: drive controls by accessible name through UI Automation (no input needed); fails on the first missing control |
| `{"guest": "command", "expect": "regex"}` *per OS* | Run a command in the guest; with `expect`, a check on its output |
| `{"restart_app": true}` | Start the app again |

## Expressions

Small Python expressions. Names: `s` (the state JSON, `{}` without `state_env`), `w` (`s["windows"]` keyed by
`title`, when the state has such a list), `wins` (visible top-level windows from the guest: `title`, `rect`,
`foreground`; listed only when the expression mentions `wins`), the `let` variables, and helpers:
`center(r)`, `left(r, inset)`, `right(r, inset)`, `corner(r, inset=3)` for rectangles `[x, y, w, h]`, and
`find(items, key=value_or_regex, ...)`. Builtins are limited to harmless ones (`len`, `round`, `min`, `any`, …).

The config belongs to the project and is trusted like its build script.

## Making an app testable

The most robust checks read the app's own view of itself. If you can, let the app write a small JSON file when an
environment variable names one (only then), with its windows, their titles, states, active flags and on-screen
rectangles (screen pixels), and the rectangles of named controls. Aim input from those rectangles and check results
there, rather than guessing coordinates. Without that, use `window` checks, `wins`, UI Automation (Windows) and
screenshots.
