# vitals

Every status on a machine from one list of checks: power, disks, network, Syncthing, containers,
repos and services, each with a light. One list feeds every view: this terminal app, an Omarchy
shell panel, and any agent that reads `vitals --json`.

## Use

```
vitals            # the rows that matter now: bar and panel rows, plus anything failing
vitals --all      # every row, healthy background ones included
vitals --json     # every row as JSON
vitals watch      # the same view, redrawn every second
vitals --now      # run the checks here instead of reading the collector's state
```

Link it onto your PATH: `ln -s "$PWD/bin/vitals" ~/.local/bin/vitals`. Python 3.11 or newer, standard library only.

## The check list

`checks.toml`, or `~/.config/vitals/checks.toml` when that exists. Each `[[check]]` has an `id`,
`group`, `label`, `kind` and a `level`:

- `bar`: always shown, and counted in the bar light
- `panel`: shown in the panel and the terminal
- `hidden`: shown only when it warns or fails

Kinds that collect (`containers`, `syncthing-folders`, `syncthing-devices`, `repos`) give one row per
thing they find, so a new container shows up without editing the list. `quiet_ok = true` hides a
collection's healthy rows. The kinds are in `vitals/kinds.py`.

## The collector

`vitals collect` runs each check when its `every` (seconds, default 15) comes due and writes every row,
with its last 60 values for graphs, to `$XDG_RUNTIME_DIR/vitals/state.json`. While that file is under a
minute old, `vitals` and `vitals watch` read it instead of running the checks (0.2 s instead of 1 s),
and the Omarchy panel reads it directly. As a systemd user service:

```
systemctl --user enable --now "$PWD/systemd/vitals.service"
```

It uses about 1% of one core and 20 MB.

While the card is open or `vitals watch` runs, each touches `$XDG_RUNTIME_DIR/vitals/watching`, and
checks with `every_open` (battery, disks, memory, temperature: 2 s) run at that pace; 10 s after the
last touch they return to `every`.

## The Omarchy bar light

`plugin/zyaire.status` is an Omarchy shell plugin: a heart in the bar colored by the worst status
(the bar's own color when all is clear, the theme's warning and urgent colors otherwise), and a card
on click with every shown row, its value, a line of its recent history and its detail. It reads the
collector's state file and runs nothing itself.

```
ln -s "$PWD/plugin/zyaire.status" ~/.config/omarchy/plugins/zyaire.status
omarchy plugin enable zyaire.status
omarchy bar put zyaire.status --section right
```

`omarchy-shell shell toggle zyaire.status` opens and closes the card; bind it in
`~/.config/hypr/bindings.lua`:

```lua
o.bind("SUPER + CTRL + ALT + V", "Vitals", { panel = "zyaire.status" })
```

The shell does not pick up edits to this plugin by hot reload; `omarchy restart shell` loads them.
