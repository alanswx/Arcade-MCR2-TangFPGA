#!/usr/bin/env python3
r"""Expected STORED-ROM checksums for the merged core's read-back audit.

    python3 tools/ckstore.py tapper                  # 15-game core (default)
    python3 tools/ckstore.py --cpu64 --snd tapper    # older 9/12-game cores

WHICH CORE YOU ARE COMPARING AGAINST MATTERS (changed 2026-07-30):
  * mcr123s_console60k (15 games) trims the shared CPU ROM to 0xE000 - the
    largest real program in the roster - so the audit sweeps 0xE000 bytes, not
    64K. It also runs the sound ROM from SDRAM, which has no port B to sweep,
    so **beacon E4 reads 0000 BY DESIGN** and carries no information.
  * mcr23_console60k / mcr23s_console60k sweep the full 64K CPU ROM and do have
    a real E4. Pass --cpu64 --snd for those.

The audit in mcr23_console60k_top.sv sweeps each ROM RAM through its idle
port B after a load and accumulates a rotate-then-XOR checksum IN ADDRESS
ORDER. That is deliberately different from the old stream checksums, which
measured what the loader delivered and were blind to three separate
"delivered correctly, stored wrongly" bugs.

    python3 tools/ckstore.py tapper timber shollow

Beacon slots: E5 cpu, E4 snd, E6 bg1, E7 bg2.

CHECKING AN SD CARD (added 2026-12-15)
--------------------------------------
The beacon audit cannot see two MCR3Scroll-only regions: `chr` (Spy Hunter's
text/alpha character set, pack offset 0x3C000) and `csd` (the Cheap Squeak
Deluxe 68000 program, 0x40000). A bad copy of either one gives "sound board
interface error" and garbage on the text layer while everything else looks
right. --card reads a card (or an image file) and checksums EVERY region of
every game, so the card can be checked on any PC, nowhere near the console:

    sudo python3 tools/ckstore.py --card /dev/rdisk4        # macOS
    sudo python3 tools/ckstore.py --card /dev/sdb           # Linux
    python tools/ckstore.py --card \\.\PhysicalDrive2       # Windows, admin
    python3 tools/ckstore.py --card mcr_pack_v2.img         # an image file

It only READS. Each line shows a CRC32 per region, and:
  dir=ok/BAD  the payload against the CRC make_pack_v2 stored in the
              directory -> "BAD" means the card no longer holds what was
              written to it (a bad write, or a failing card)
  OK/DIFF     each region against what this checkout's make_pack_v2 builds
              from roms/*.zip (shown only when the zip is present) -> "DIFF"
              means the card was made from a different zip or an older tool
The CRC columns can be compared between two machines by eye, with no zips.
"""
import sys
sys.path.insert(0, 'tools')
from merge_roms import GAME_SPECS, collect

def ck(data):
    v = 0
    for b in data:
        v = ((v << 1) | (v >> 15)) & 0xFFFF
        v ^= b
    return v

def main(games, cpu_len=0xE000, want_snd=False):
    for g in games:
        spec = GAME_SPECS.get(g)
        if not spec:
            print(f"{g}: unknown"); continue
        r = collect(g, quiet=True)
        if not r:
            continue
        fam = spec.get("family", "mcr2")
        pad = lambda b, n: bytes(b) + b"\x00" * (n - len(b))
        # The RAMs are MCR-3-sized; MCR-2's bg planes are 8K in a 16K RAM, so
        # the upper half reads back as the zeros it was left as.
        bgsz = 0x4000 if fam in ("mcr3", "mcr3scroll") else \
               0x1000 if fam == "mcr1" else 0x2000
        cpu = pad(r["main"], 0x10000)[:cpu_len]
        bg1 = pad(pad(r["gfx1_1"], bgsz), 0x4000)
        bg2 = pad(pad(r["gfx1_2"], bgsz), 0x4000)
        snd_txt = (f"E4 snd={ck(pad(r['snd'], 0x4000)):04X}  " if want_snd
                   else "E4 snd=0000(SDRAM)  ")
        print(f"{g:9s} ({fam})  E5 cpu={ck(cpu):04X}  {snd_txt}"
              f"E6 bg1={ck(bg1):04X}  E7 bg2={ck(bg2):04X}")

# ---- --card: checksum every region of a pack on a card or image ----------
SECTOR, PACK_LBA = 512, 2048
# (name, offset, length) within each family's payload - make_pack_v2.blob()'s
# layout, which is each top's dl address map.
REGIONS = {
    "mcr1": [("cpu", 0x00000, 0x8000), ("snd", 0x08000, 0x8000),
             ("spr", 0x10000, 0x8000), ("bg1", 0x18000, 0x1000),
             ("bg2", 0x19000, 0x1000)],
    "mcr2": [("cpu", 0x00000, 0x10000), ("snd", 0x10000, 0x4000),
             ("spr", 0x14000, 0x8000), ("bg1", 0x1C000, 0x2000),
             ("bg2", 0x1E000, 0x2000)],
    "mcr3": [("cpu", 0x00000, 0x10000), ("snd", 0x10000, 0x4000),
             ("bg1", 0x14000, 0x4000), ("bg2", 0x18000, 0x4000),
             ("spr", 0x1C000, 0x20000), ("snt", 0x3C000, 0x4000)],
    "mcr3scroll": [("cpu", 0x00000, 0x10000), ("snd", 0x10000, 0x4000),
                   ("bg1", 0x14000, 0x4000), ("bg2", 0x18000, 0x4000),
                   ("spr", 0x1C000, 0x20000), ("chr", 0x3C000, 0x1000),
                   ("csd", 0x40000, 0x8000)],
}
FAMS = ["mcr1", "mcr2", "mcr3", "mcr3scroll"]

def read_at(f, off, n):
    """Sector-aligned read: Windows raw disks refuse anything else."""
    a = off - off % SECTOR
    end = off + n
    end += (-end) % SECTOR
    f.seek(a)
    buf = b""
    while len(buf) < end - a:
        chunk = f.read(min(1 << 20, end - a - len(buf)))
        if not chunk:
            break
        buf += chunk
    return buf[off - a: off - a + n]

def card(path):
    import struct, zlib
    try:
        f = open(path, "rb")
    except PermissionError:
        sys.exit(f"{path}: permission denied - run with sudo (macOS/Linux) "
                 "or as Administrator (Windows).")
    with f:
        # A pack image starts with the superblock; a card or whole-card
        # image has it at sector 2048.
        base = None
        for b in (0, PACK_LBA * SECTOR):
            if read_at(f, b, 8) == b"MCRPACK2":
                base = b; break
        if base is None:
            sys.exit(f"{path}: no MCRPACK2 superblock at sector 0 or 2048 - "
                     "not a pack, or the wrong disk.")
        sb = read_at(f, base, SECTOR)
        n = sb[9]
        rich = read_at(f, base + SECTOR, 64 * n)
        try:
            import make_pack_v2
        except Exception:
            make_pack_v2 = None
        print(f"{path}: pack v{sb[8]}, {n} games "
              f"(pack at byte {base}, i.e. sector {base // SECTOR})")
        if base:
            pref = read_at(f, base - SECTOR, 16)
            print("prefs sector: " + ("MCRPREF1 set" if pref[:8] == b"MCRPREF1"
                                       else "empty (boots the default game)"))
        print("CRC32 per region; OK/DIFF = vs this checkout's roms/*.zip\n")
        bad = 0
        for i in range(n):
            fam_id, _t, slot, _p, lba, nsec = struct.unpack_from(
                "<BBBBII", sb, 16 + 16 * i)
            _f, _t2, name, rlba, rnsec, dcrc = struct.unpack_from(
                "<BB8sIII", rich, 64 * i)
            game = name.rstrip(b"\0").decode(errors="replace")
            fam = FAMS[fam_id] if fam_id < 4 else f"fam{fam_id}"
            data = read_at(f, base + (lba - PACK_LBA) * SECTOR, nsec * SECTOR)
            dir_ok = (zlib.crc32(data) & 0xFFFFFFFF) == dcrc and rlba == lba
            exp = None
            spec = GAME_SPECS.get(game)
            if make_pack_v2 and spec:
                r = collect(game, quiet=True)
                if r:
                    e = make_pack_v2.blob(game, spec, r)
                    exp = e + b"\0" * ((-len(e)) % SECTOR)
            cols = []
            for rname, off, ln in REGIONS.get(fam, []):
                if off >= len(data):
                    continue          # e.g. mcr3 games with no speech ROM
                crc = zlib.crc32(data[off:off + ln]) & 0xFFFFFFFF
                mark = ""
                if exp is not None:
                    ok = exp[off:off + ln] == data[off:off + ln]
                    mark = "" if ok else " DIFF"
                    bad += not ok
                cols.append(f"{rname}={crc:08X}{mark}")
            size = ""
            if exp is not None and len(exp) != len(data):
                size = f"  SIZE {len(data)} != {len(exp)} expected"
                bad += 1
            bad += not dir_ok
            print(f"{game:9s} {fam:10s} slot {slot}  dir={'ok' if dir_ok else 'BAD'}"
                  f"{'' if exp is not None else '  (no zip here)'}{size}")
            print("    " + "  ".join(cols))
        print("\nALL REGIONS MATCH" if bad == 0 else
              f"\n{bad} problem(s) - see BAD / DIFF / SIZE above")
        return bad

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--card" in args:
        i = args.index("--card")
        if i + 1 >= len(args):
            sys.exit("--card needs a device or image path")
        sys.exit(1 if card(args[i + 1]) else 0)
    cpu_len = 0x10000 if "--cpu64" in args else 0xE000
    want_snd = "--snd" in args
    games = [a for a in args if not a.startswith("--")]
    main(games or ["tapper", "timber", "dotron", "shollow", "crater",
                   "spyhunt", "turbotag", "kick"], cpu_len, want_snd)
