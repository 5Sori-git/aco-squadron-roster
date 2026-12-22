# Bakes the squadron roster: every approved emblem in emblems/ -> site/atlas.png + site/list.json (+ a preview page).
# The VRChat world downloads those two files from GitHub Pages at fixed addresses.
#
#   python tools/bake.py            bake into site/
#   python tools/bake.py --check    validate only, write nothing (exit 1 on any error)
#
# One emblem = two files with the same name in emblems/:
#   <id>.png   the picture (transparent PNG)
#   <id>.json  {"no": "VFA-00", "name": "unit name", "owner": "VRChat display name", "lore": "text",
#               "group": "grp_... (optional)", "order": 123 (optional), "slot": 1 (optional, pins the position)}
# Order on the board: "order" ascending (missing = after the ones that have it), then file name.
# An entry with "slot" is put at that position (1 = first), the rest move around it.
#
# The list format must stay what the world script reads (ACO_EmblemWall.ParseList):
#   {"rev": N, "full": bool, "cols": 8, "rows": 8, "cell": 256, "pad": 8,
#    "slots": [{"no", "name", "owner", "lore", "group"}]}    slot i sits in atlas cell (i % cols, i // cols) from the top-left
import hashlib
import html
import json
import os
import re
import sys

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "emblems")
OUT = os.path.join(ROOT, "site")
LIMITS = {"no": 12, "name": 32, "owner": 32, "lore": 1200}   # same cuts as the world script
GROUP = re.compile(r"^grp_[0-9A-Za-z-]{6,60}$")
MIN_SIDE = 128   # smaller pictures would look blurred in a 240 px cell


def load_config():
    cfg = {"cols": 8, "rows": 8, "cell": 256, "pad": 8, "capacity": 64, "closed": False}
    path = os.path.join(ROOT, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf8") as f:
            cfg.update(json.load(f))
    cells = cfg["cols"] * cfg["rows"]
    if cfg["cols"] * cfg["cell"] > 2048 or cfg["rows"] * cfg["cell"] > 2048:
        raise SystemExit("config: the atlas would be larger than 2048 px (VRChat image loading limit)")
    cfg["capacity"] = max(0, min(int(cfg["capacity"]), cells, 64))   # the world shows 64 at most
    return cfg


def clean(text, limit, multiline=False):
    text = "" if text is None else str(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    keep = "\n" if multiline else ""
    text = "".join(c for c in text if c in keep or (ord(c) >= 32 and ord(c) != 127))
    if not multiline:
        text = " ".join(text.split())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit].rstrip()


def read_entries(errors, warnings):
    entries = []
    if not os.path.isdir(SRC):
        return entries
    names = sorted(os.listdir(SRC))
    stems = sorted({os.path.splitext(n)[0] for n in names if n.lower().endswith((".png", ".json"))})
    for stem in stems:
        png, meta = os.path.join(SRC, stem + ".png"), os.path.join(SRC, stem + ".json")
        if not os.path.exists(png) or not os.path.exists(meta):
            errors.append("%s: needs both %s.png and %s.json" % (stem, stem, stem))
            continue
        try:
            with open(meta, encoding="utf8") as f:
                m = json.load(f)
            if not isinstance(m, dict):
                raise ValueError("not an object")
        except (ValueError, OSError) as e:
            errors.append("%s.json: cannot read (%s)" % (stem, e))
            continue
        e = {"id": stem, "png": png,
             "no": clean(m.get("no"), LIMITS["no"]), "name": clean(m.get("name"), LIMITS["name"]),
             "owner": clean(m.get("owner"), LIMITS["owner"]), "lore": clean(m.get("lore"), LIMITS["lore"], True),
             "group": clean(m.get("group"), 64)}
        for key in ("name", "owner"):
            if not e[key]:
                errors.append("%s.json: \"%s\" is empty" % (stem, key))
        if e["group"] and not GROUP.match(e["group"]):
            warnings.append("%s.json: group id \"%s\" is not a VRChat group id (grp_...), left out" % (stem, e["group"]))
            e["group"] = ""
        for key in ("order", "slot"):
            v = m.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                errors.append("%s.json: \"%s\" must be a number" % (stem, key))
                v = None
            e[key] = v
        try:
            with Image.open(png) as im:
                if im.format != "PNG":
                    errors.append("%s.png: not a PNG file (%s)" % (stem, im.format))
                if min(im.size) < MIN_SIDE:
                    errors.append("%s.png: %dx%d is too small (at least %d px)" % (stem, im.width, im.height, MIN_SIDE))
                if max(im.size) > 4096:
                    errors.append("%s.png: %dx%d is too large (at most 4096 px)" % (stem, im.width, im.height))
        except Exception as ex:   # PIL raises many kinds for broken files
            errors.append("%s.png: cannot open (%s)" % (stem, ex))
        entries.append(e)
    return entries


def arrange(entries, errors, warnings):
    free = sorted((e for e in entries if e["slot"] is None),
                  key=lambda e: (e["order"] is None, e["order"] if e["order"] is not None else 0, e["id"]))
    pinned = sorted((e for e in entries if e["slot"] is not None), key=lambda e: (e["slot"], e["id"]))
    seen = {}
    for e in pinned:
        if e["slot"] in seen:
            errors.append("%s.json and %s.json both pin slot %s" % (seen[e["slot"]], e["id"], e["slot"]))
        seen[e["slot"]] = e["id"]
        free.insert(max(0, min(int(e["slot"]) - 1, len(free))), e)
    owners, numbers = {}, {}
    for e in free:
        key = e["owner"].casefold()
        if key and key in owners:
            errors.append("%s.json and %s.json have the same owner \"%s\" (one emblem per person)" % (owners[key], e["id"], e["owner"]))
        owners[key] = e["id"]
        key = e["no"].casefold()
        if key and key in numbers:
            warnings.append("%s.json and %s.json use the same unit number \"%s\"" % (numbers[key], e["id"], e["no"]))
        numbers[key] = e["id"]
    return free


def fit(path, side):
    """The picture, trimmed to its visible part and fitted inside side x side, centred."""
    with Image.open(path) as im:
        im = im.convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if box:
        im = im.crop(box)
    scale = min(side / im.width, side / im.height)
    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
    im = im.resize(size, Image.LANCZOS)
    cell = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    cell.paste(im, ((side - size[0]) // 2, (side - size[1]) // 2))
    return cell


def bake(cfg, order):
    cols, rows, cell, pad = cfg["cols"], cfg["rows"], cfg["cell"], cfg["pad"]
    atlas = Image.new("RGBA", (cols * cell, rows * cell), (0, 0, 0, 0))
    for i, e in enumerate(order):
        atlas.paste(fit(e["png"], cell - 2 * pad), ((i % cols) * cell + pad, (i // cols) * cell + pad))
    # colour under fully transparent pixels would bleed into edges when the world filters the texture: clear it
    r, g, b, a = atlas.split()
    hidden = a.point(lambda v: 255 if v == 0 else 0)
    black = Image.new("L", atlas.size, 0)
    atlas = Image.merge("RGBA", (Image.composite(black, r, hidden), Image.composite(black, g, hidden), Image.composite(black, b, hidden), a))
    slots = [{"no": e["no"], "name": e["name"], "owner": e["owner"], "lore": e["lore"], "group": e["group"]} for e in order]
    full = bool(cfg["closed"]) or len(order) >= cfg["capacity"]
    digest = hashlib.sha256(atlas.tobytes() + json.dumps([slots, full, cols, rows, cell, pad], ensure_ascii=False, sort_keys=True).encode("utf8")).hexdigest()
    rev = int(digest[:7], 16) + 1   # 1 .. 268435456: changes whenever the picture or the text changes, same input = same number
    data = {"rev": rev, "full": full, "cols": cols, "rows": rows, "cell": cell, "pad": pad, "slots": slots}
    os.makedirs(OUT, exist_ok=True)
    atlas.save(os.path.join(OUT, "atlas.png"), optimize=True)
    with open(os.path.join(OUT, "list.json"), "w", encoding="utf8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf8", newline="\n") as f:
        f.write(preview(data))
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    return data


def preview(data):
    cols, cell = data["cols"], data["cell"]
    cards = []
    for i, s in enumerate(data["slots"]):
        x, y = (i % cols) * cell, (i // cols) * cell
        cards.append('<figure><div class="e" style="background-position:-%dpx -%dpx"></div><figcaption><b>%s</b><br>%s<br><small>%s</small></figcaption></figure>'
                     % (x // 2, y // 2, html.escape(s["no"]), html.escape(s["name"]), html.escape(s["owner"])))
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>Squadron roster</title><style>body{background:#0c1226;color:#e8ecf5;font:14px/1.4 system-ui,sans-serif;margin:24px}"
            "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:18px}figure{margin:0;text-align:center}"
            ".e{width:%dpx;height:%dpx;margin:0 auto 6px;background:url(atlas.png) no-repeat;background-size:%dpx %dpx}small{opacity:.65}</style></head>"
            "<body><h1>Squadron roster</h1><p>%d emblems, revision %d%s. Files read by the world: <a href=\"atlas.png\">atlas.png</a>, <a href=\"list.json\">list.json</a></p><main>%s</main></body></html>\n"
            % (cell // 2, cell // 2, cols * cell // 2, data["rows"] * cell // 2, len(data["slots"]), data["rev"],
               ", submissions closed" if data["full"] else "", "".join(cards)))


def main():
    check = "--check" in sys.argv[1:]
    errors, warnings = [], []
    cfg = load_config()
    order = arrange(read_entries(errors, warnings), errors, warnings)
    room = min(cfg["cols"] * cfg["rows"], 64)   # the world shows 64 at most; "capacity" only decides when submissions close
    if len(order) > room:
        errors.append("%d emblems but the board holds %d" % (len(order), room))
    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("error:", e)
    if errors:
        print("%d error(s), nothing baked" % len(errors))
        return 1
    if check:
        print("ok: %d emblems, capacity %d" % (len(order), cfg["capacity"]))
        return 0
    data = bake(cfg, order)
    print("baked %d emblems, rev %d, full=%s, atlas %d KB" % (len(order), data["rev"], data["full"], os.path.getsize(os.path.join(OUT, "atlas.png")) // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
