"""Count the POS groups and messages in a POS recording (LV_1_*.000, .001 ...).

Use it to check that Capture's POS recording (SurveyorPOS_<date time>\\) holds the same groups
as the trucks' USB logs, so POSPac MMS can process it too:

    uv run python tools/pos_groups.py "F:\\SurveyorPOS_<date time>"

The truck set (ARAN69 sample, 2026-12-07): groups 1, 2, 3, 4, 5, 9, 10, 11, 99, 10001, 10006,
10009 and 25 setup messages (20 to 93).  Group 5 is an event group: it only appears when an
event fires, so it may be missing from a short parked recording even when it is ticked.
The groups on the Ethernet logging port are picked in POSView (Logging > Ethernet Logging).
Reads only; changes nothing.
"""
from __future__ import annotations

import collections
import struct
import sys
from pathlib import Path

TRUCK_GROUPS = {1, 2, 3, 4, 5, 9, 10, 11, 99, 10001, 10006, 10009}
EVENT_GROUPS = {5}


def count(files: list[Path]) -> tuple[collections.Counter, collections.Counter]:
    """Count $GRP and $MSG records (header: tag, uint16 id, uint16 byte count; ends with $#)."""
    grp: collections.Counter = collections.Counter()
    msg: collections.Counter = collections.Counter()
    for f in files:
        b = f.read_bytes()
        i = 0
        while True:
            i = b.find(b"$", i)
            if i < 0 or i + 8 > len(b):
                break
            tag = b[i:i + 4]
            if tag in (b"$GRP", b"$MSG"):
                gid, n = struct.unpack_from("<HH", b, i + 4)
                end = i + 8 + n
                if end <= len(b) and b[end - 2:end] == b"$#":
                    (grp if tag == b"$GRP" else msg)[gid] += 1
                    i = end
                    continue
            i += 1
    return grp, msg


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    p = Path(argv[0])
    files = sorted(p.glob("LV_1_*.0*")) if p.is_dir() else [p]
    if not files:
        print(f"No LV_1_*.0* files in {p}")
        return 1
    grp, msg = count(files)
    print(f"{len(files)} file(s) in {p}")
    print("groups:  ", ", ".join(f"{g} ({n})" for g, n in sorted(grp.items())))
    print("messages:", ", ".join(str(m) for m in sorted(msg)) or "none")
    missing = sorted(TRUCK_GROUPS - set(grp) - EVENT_GROUPS)
    extra = sorted(set(grp) - TRUCK_GROUPS)
    if missing:
        print("MISSING vs the truck logs:", ", ".join(map(str, missing)),
              "(tick them in POSView, Logging > Ethernet Logging)")
    else:
        print("All the truck groups are there (group 5 only shows when an event fires).")
    if extra:
        print("Extra groups:", ", ".join(map(str, extra)))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
