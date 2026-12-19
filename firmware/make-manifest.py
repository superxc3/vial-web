#!/usr/bin/env python3
"""Regenerate firmware/manifest.json from the .uf2 files in this directory.

Each UF2 is placed under a *board* by the USB product string embedded in it (the
same string the keyboard announces over WebHID), so the manifest matches what the
web app will see. The naming rule is:

    <Family> [<TPS43|TPS65>] [Horizontal] [North] v<major>.<minor>[<letter>] [<batch words>] [Beta ...]

Release notes come from a sidecar text file next to the UF2 with the same stem
(`xcmkb_sofleplus2_tps65-510h.md` or `.txt`); without one, a `notes` value already in
manifest.json is kept. `summary` is the one line the Updates tab shows under "What's new":
from `<stem>.summary.txt` if present, else the value already in manifest.json (edit it there).
`date` is kept too; everything else is derived. A board's `latest`
is its highest non-beta version unless the existing entry carries `"latest_override"`.
Only this directory is scanned: park old files in `archive/` to drop them from the list.

Usage:  python firmware/make-manifest.py            (stdlib only)
"""
import datetime
import hashlib
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "manifest.json")
CHANGELOG_URL = "https://xcmkb-docs.gitbook.io/doc/firmware-changelog"
# per-family changelog pages; a family not listed uses the global CHANGELOG_URL
# per-batch pages win over the family page: (family, batch words) as in BATCHES. Only the
# batches whose GitHub readme is the client-facing changelog; the rest fall back to GitBook.
BATCH_CHANGELOG = {
    ("SoflePLUS2", ""): "https://github.com/superxc3/vial-qmk/tree/xcmkb/keyboards/xcmkb/sofleplus2",
}
FAMILY_CHANGELOG = {
    # the readme there is the client-facing changelog (keyboards/xcmkb/corneplus2/readme.md)
    "CornePLUS2": "https://github.com/superxc3/vial-qmk/tree/xcmkb/keyboards/xcmkb/corneplus2",
}

UF2_MAGIC0, UF2_MAGIC1, UF2_MAGIC_END = 0x0A324655, 0x9E5D5157, 0x0AB16F30
RP2040_FAMILY = 0xE48BFF56
FLASH_BASE, FLASH_MAX = 0x10000000, 0x10000000 + 16 * 1024 * 1024

# Keep in sync with vialgui/python/editor/updates.py
PRODUCT_RE = re.compile(
    r"^(?P<family>SoflePLUS2?|CornePLUS2?)"
    r"(?: (?P<year>\(2025\)))?"
    r"(?: (?P<trackpad>TPS43|TPS65))?"
    r"(?: (?P<horizontal>Horizontal))?"
    r"(?: (?P<north>North))?"
    r" v(?P<version>\d+\.\d+(?:\.\d+)?[a-z]*)"
    r"(?: (?P<batch>Legendary RGB|Legendary|Signature RGB))?"
    r"(?: (?P<beta>Beta.*))?$"
)

# (family, batch words) -> (firmware keyboard dir, PCB batch number for ordering, label the
# client recognises). Batches are PCB generations, not firmware history.
BATCHES = {
    ("SoflePLUS", ""): ("sofleplus1", 0, "Batch 0: SoflePLUS1"),
    ("SoflePLUS2", "Legendary"): ("sofleplus2ano", 1, "Batch 1: Legendary"),
    ("SoflePLUS2", "Legendary RGB"): ("sofleplus2legendaryrgb", 1, "Batch 1: Legendary RGB"),
    ("SoflePLUS2", "Signature RGB"): ("sofleplus2u", 2, "Batch 2: Signature RGB"),
    ("SoflePLUS2", ""): ("sofleplus2", 3, "Batch 3&4 (Latest)"),
    ("CornePLUS", ""): ("corneplus", 10, "CornePLUS"),
    # the 2025 PCB has no disc and the split TX on GP8; the product string says "(2025)"
    ("CornePLUS2", "2025"): ("corneplus2", 11, "CornePLUS2 (2025, no disc)"),
    ("CornePLUS2", ""): ("corneplus2", 12, "CornePLUS2 (current, with disc)"),
}

# Short badge shown with a board in the Updates tab (and on its picture), by board id.
NOTES = {
    "corneplus2/tps43n": "If cursor reversed",   # was "Integrated-plate 3D case frame only"
}

# Versions offered only to clients whose trackpad cursor moves the wrong way round, by board id: never the
# board's `latest`, hidden in the Updates tab until the client says the cursor is reversed.
REVERSE_FIX = {
    "corneplus2/tps43": "5.14a",   # Mounting switch; regular boards stay on 5.14 (decided 2026-12-19)
}


def read_uf2(path):
    """Return (flash image bytes, base address) after validating every block."""
    data = open(path, "rb").read()
    if len(data) % 512 or not data:
        raise ValueError("size is not a multiple of 512")
    blocks = {}
    for i in range(len(data) // 512):
        b = data[i * 512:(i + 1) * 512]
        m0, m1, flags, addr, size, _, _, family = struct.unpack("<8I", b[:32])
        if (m0, m1, struct.unpack("<I", b[508:512])[0]) != (UF2_MAGIC0, UF2_MAGIC1, UF2_MAGIC_END):
            raise ValueError("bad UF2 magic in block {}".format(i))
        if family != RP2040_FAMILY:
            raise ValueError("block {} family 0x{:08X} is not RP2040".format(i, family))
        if not FLASH_BASE <= addr < FLASH_MAX or size > 476:
            raise ValueError("block {} target 0x{:08X} outside RP2040 flash".format(i, addr))
        blocks[addr] = b[32:32 + size]
    base, end = min(blocks), max(blocks) + 256
    image = bytearray(b"\xff" * (end - base))
    for addr, payload in blocks.items():
        image[addr - base:addr - base + len(payload)] = payload
    return bytes(image), base


def product_string(image):
    """The USB product string descriptor is UTF-16LE; return the one matching the naming rule."""
    hits = set()
    for m in re.finditer(rb"(?:[\x20-\x7e]\x00){6,}", image):
        s = m.group().decode("utf-16-le")
        if PRODUCT_RE.match(s):
            hits.add(s)
    if len(hits) != 1:
        raise ValueError("expected exactly one product string, found {}".format(sorted(hits)))
    return hits.pop()


def version_key(version):
    """'5.10h' -> (5, 10, 0, 'h'); '5.4.2' -> (5, 4, 2, '')"""
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?([a-z]*)$", version)
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4)


def main():
    previous = {}
    if os.path.exists(MANIFEST):
        with open(MANIFEST, encoding="utf-8") as f:
            previous = json.load(f)
    prev_entries = {fw["file"]: fw for b in previous.get("boards", []) for fw in b["firmware"]}
    prev_boards = {b["id"]: b for b in previous.get("boards", [])}

    boards = {}
    problems = []
    for name in sorted(os.listdir(HERE)):
        if not name.lower().endswith(".uf2"):
            continue
        path = os.path.join(HERE, name)
        try:
            image, _ = read_uf2(path)
            product = product_string(image)
        except ValueError as e:
            problems.append("{}: {}".format(name, e))
            continue
        p = PRODUCT_RE.match(product).groupdict()
        family, batch = p["family"], p["batch"] or ("2025" if p["year"] else "")
        if (family, batch) not in BATCHES:
            problems.append("{}: no batch mapping for {!r} {!r}".format(name, family, batch))
            continue
        kb_dir, batch_no, batch_label = BATCHES[(family, batch)]
        # the file name QMK produces is xcmkb_<keyboard dir>_<keymap>.uf2; warn if it disagrees
        if not name.startswith("xcmkb_{}_".format(kb_dir)) and name != "xcmkb_{}.uf2".format(kb_dir):
            problems.append("{}: product string {!r} says {} but the file name does not".format(name, product, kb_dir))
        trackpad = (p["trackpad"] or "").lower()
        # North: same PCB, trackpad turned round for the Integrated case. A board of its own, so that
        # neither case is ever offered the other one's file.
        variant = ("h" if p["horizontal"] else "") + ("n" if p["north"] else "")
        board_id = kb_dir + ("-2025" if batch == "2025" else "") + ("/" + trackpad + variant if trackpad else "")
        hardware = " ".join(x for x in [p["trackpad"], p["horizontal"], p["north"]] if x)
        board = boards.setdefault(board_id, {
            "id": board_id,
            # what the client sees, batch first: "Batch 1: Legendary RGB - TPS65 Horizontal"
            "name": batch_label + (" - " + hardware if hardware else ""),
            "family": family,
            "trackpad": p["trackpad"] or "",
            "horizontal": bool(p["horizontal"]),
            "north": bool(p["north"]),
            "batch": batch,
            "batch_no": batch_no,
            "batch_label": batch_label,
            "latest": "",
            "firmware": [],
        })
        if board_id in NOTES:
            board["note"] = NOTES[board_id]
        if board_id in REVERSE_FIX:
            board["reverse_fix"] = REVERSE_FIX[board_id]
        if (family, batch) in BATCH_CHANGELOG:
            board["changelog_url"] = BATCH_CHANGELOG[(family, batch)]
        elif family in FAMILY_CHANGELOG:
            board["changelog_url"] = FAMILY_CHANGELOG[family]
        with open(path, "rb") as f:
            data = f.read()
        old = prev_entries.get(name, {})
        notes = old.get("notes", "")
        for ext in (".md", ".txt"):
            sidecar = os.path.join(HERE, os.path.splitext(name)[0] + ext)
            if os.path.exists(sidecar):
                with open(sidecar, encoding="utf-8") as f:
                    notes = f.read().strip()
                break
        summary = old.get("summary", "")
        sidecar = os.path.join(HERE, os.path.splitext(name)[0] + ".summary.txt")
        if os.path.exists(sidecar):
            with open(sidecar, encoding="utf-8") as f:
                summary = " ".join(f.read().split())
        board["firmware"].append({
            "version": p["version"],
            "beta": bool(p["beta"]),
            "product": product,
            "file": name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "date": old.get("date") or datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat(),
            "notes": notes,
            "summary": summary,
        })

    for board_id, version in REVERSE_FIX.items():
        if board_id in boards and not any(fw["version"] == version for fw in boards[board_id]["firmware"]):
            problems.append("{}: reverse_fix {!r} matches no file".format(board_id, version))
    for board in boards.values():
        board["firmware"].sort(key=lambda fw: version_key(fw["version"]), reverse=True)
        release = [fw for fw in board["firmware"] if not fw["beta"] and fw["version"] != board.get("reverse_fix")] \
            or board["firmware"]
        board["latest"] = release[0]["version"]
        override = prev_boards.get(board["id"], {}).get("latest_override")
        if override:
            if any(fw["version"] == override for fw in board["firmware"]):
                board["latest"] = override
                board["latest_override"] = override
            else:
                problems.append("{}: latest_override {!r} matches no file".format(board["id"], override))

    manifest = {
        "schema": 1,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "changelog_url": previous.get("changelog_url", CHANGELOG_URL),
        "boards": sorted(boards.values(), key=lambda b: (b["batch_no"], b["trackpad"], b["horizontal"], b["north"])),
    }
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")

    for board in manifest["boards"]:
        print("{:<32} {:<40} latest {:<8} {}".format(board["id"], board["name"], board["latest"],
              ", ".join(fw["version"] + (" (beta)" if fw["beta"] else "") for fw in board["firmware"])))
    for line in problems:
        print("WARNING:", line, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
