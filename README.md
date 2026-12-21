# vitals

Every status on a machine from one list of checks: power, disks, network, Syncthing, containers,
repos and services, each with a light. One list feeds every view: this terminal app, an Omarchy
shell panel, and any agent that reads `vitals --json`.

## Use

```
vitals            # the rows that matter now: bar and panel rows, plus anything failing
vitals --all      # every row, healthy background ones included
vitals --json     # every row as JSON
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
