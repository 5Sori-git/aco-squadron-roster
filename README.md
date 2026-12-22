# Squadron roster emblems

Emblems shown on the squadron roster board of the VRChat world *Aerial Campaign Operations*.

Every approved emblem lives in `emblems/` as two files with the same name:

- `<id>.png` — the picture (transparent PNG, 128 px or larger)
- `<id>.json` — the text shown with it

```json
{
  "no": "VFA-00",
  "name": "Unit name",
  "owner": "VRChat display name",
  "lore": "Unit history shown when the emblem is opened.",
  "group": "grp_xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "order": 1,
  "slot": 1
}
```

`group`, `order` and `slot` are optional. `order` sorts the board (lower first); `slot` pins an emblem to a position (1 = first).

On every push to `main`, GitHub Actions runs `tools/bake.py`, which packs the emblems into one picture and one list and publishes them with GitHub Pages:

- `atlas.png` — all emblems in 256 px cells
- `list.json` — the text for each cell
- `index.html` — a preview of the board

The world downloads `atlas.png` and `list.json`, so a new emblem appears without a world update.

`config.json`: `capacity` is the number of emblems after which submissions close, `closed: true` closes them right away. The board holds 64 at most.

To try it locally: `pip install pillow`, then `python tools/bake.py` (output in `site/`) or `python tools/bake.py --check`.

Emblems are submitted through the form linked on the board in the world. Each emblem belongs to the person who submitted it.
