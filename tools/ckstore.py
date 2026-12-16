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
  DIFF        each region against what this checkout's make_pack_v2 builds
              from roms/*.zip, or - with no zip on this machine - against the
              built-in REF table of a known-good pack -> "DIFF" means the card
              was made from a different zip or an older/other pack tool.
              Rebuild it from a current checkout.
ckstore.py also runs copied out on its own (no merge_roms.py beside it):
--card then checks against REF only.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from merge_roms import GAME_SPECS, collect
except ImportError:          # ckstore.py copied out on its own: --card still
    GAME_SPECS, collect = {}, None   # works, against the REF table below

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

# Region CRC32s of a correct pack: what tools/make_pack_v2.py builds from
# the standard MAME zips at 3dd120e (mcr_pack_v2.img md5
# 3e0d5119e10ebdfaa2fae886156cf26a, the card that runs on the bench).
# CRCs, not ROM data. Used by --card when this machine has no zip.
# Regenerate if a ROM spec or the pack layout changes.
REF = {
    'kick':    {'cpu': 0x508027C1, 'snd': 0x321CD4E9, 'spr': 0x27CFBA5E, 'bg1': 0xB4D120F3, 'bg2': 0xC3BA4893},
    'solarfox':{'cpu': 0xCC77AC18, 'snd': 0x8B476F4F, 'spr': 0x4D2EF732, 'bg1': 0xBA019A60, 'bg2': 0x7FF0364E},
    'kickman': {'cpu': 0xE2A10AB1, 'snd': 0x321CD4E9, 'spr': 0x27CFBA5E, 'bg1': 0xB4D120F3, 'bg2': 0xC3BA4893},
    'shollow': {'cpu': 0x7968508C, 'snd': 0x31EC4161, 'spr': 0x3808EACF, 'bg1': 0x3E2B333C, 'bg2': 0xD1D70CC4},
    'tron':    {'cpu': 0x4AD0FFFA, 'snd': 0xB5D1A562, 'spr': 0xC2BBB286, 'bg1': 0x1A9ED2F5, 'bg2': 0x3220F974},
    'wacko':   {'cpu': 0xE1E582AE, 'snd': 0x0B5218FF, 'spr': 0x35E2F0AA, 'bg1': 0x33160EB1, 'bg2': 0xDAF37D7C},
    'kroozr':  {'cpu': 0xF54ABD1A, 'snd': 0x8A77D2BB, 'spr': 0xC32DB9CE, 'bg1': 0xEDA6ED2D, 'bg2': 0xDDDE894B},
    'twotiger':{'cpu': 0xB9AC2C23, 'snd': 0x111D4FBA, 'spr': 0x6ACEFDA9, 'bg1': 0x52F69068, 'bg2': 0x758D4F7D},
    'domino':  {'cpu': 0x55876D23, 'snd': 0xF0BEA00F, 'spr': 0x3E65D2B8, 'bg1': 0x9163007F, 'bg2': 0x28615C56},
    'tapper':  {'cpu': 0x1F4BC680, 'snd': 0x66633D68, 'bg1': 0x394AB576, 'bg2': 0x2A30238C, 'spr': 0x0CFE7F6F},
    'timber':  {'cpu': 0x136B6200, 'snd': 0x67FC998F, 'bg1': 0x2AE352C4, 'bg2': 0xB1CB2651, 'spr': 0xFC9AB23C},
    'dotron':  {'cpu': 0xFA0B3AF8, 'snd': 0xC1218762, 'bg1': 0x9724B2C4, 'bg2': 0xC14B4B71, 'spr': 0x254F8B9E},
    'journey': {'cpu': 0xD30CBEF5, 'snd': 0x4919843C, 'bg1': 0x65DBF8D1, 'bg2': 0xE10BE56B, 'spr': 0xDE5588C3},
    'crater':  {'cpu': 0xD7E2ADBB, 'snd': 0xA26C0356, 'bg1': 0x63EEA830, 'bg2': 0xF92DE6D1, 'spr': 0xFE69CE43, 'chr': 0x6FE53C8D, 'csd': 0x011FFCA6},
    'spyhunt': {'cpu': 0x12E8AB8D, 'snd': 0x91EA47F1, 'bg1': 0x84539424, 'bg2': 0x807476BE, 'spr': 0x47EDFF2E, 'chr': 0x936DC87F, 'csd': 0x186218EE},
    'turbotag':{'cpu': 0x77376CB3, 'snd': 0xAB54D286, 'bg1': 0x520268A5, 'bg2': 0xDEA01BFC, 'spr': 0xF974F803, 'chr': 0xAA0B1471, 'csd': 0x668F82ED},
    'dotrone': {'cpu': 0x74033F64, 'snd': 0x9270DD07, 'bg1': 0x9724B2C4, 'bg2': 0xC14B4B71, 'spr': 0x254F8B9E, 'snt': 0x3BF4C1E4},
}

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
        print("CRC32 per region; DIFF = vs this checkout's roms/*.zip, or vs the\n"
              "built-in REF table (a correct pack) when the zip is absent\n")
        bad = refd = 0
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
            if make_pack_v2 and spec and os.path.exists(spec["zip_path"]):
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
                elif game in REF and rname in REF[game]:
                    ok = REF[game][rname] == crc
                    mark = "" if ok else f" DIFF(ref {REF[game][rname]:08X})"
                    bad += not ok
                    refd += 1
                cols.append(f"{rname}={crc:08X}{mark}")
            size = ""
            if exp is not None and len(exp) != len(data):
                size = f"  SIZE {len(data)} != {len(exp)} expected"
                bad += 1
            bad += not dir_ok
            print(f"{game:9s} {fam:10s} slot {slot}  dir={'ok' if dir_ok else 'BAD'}"
                  f"{'' if exp is not None else '  (no zip: vs built-in REF)' if game in REF else '  (no zip, no REF: unchecked)'}{size}")
            print("    " + "  ".join(cols))
        if bad:
            print(f"\n{bad} problem(s) - see BAD / DIFF / SIZE above")
        else:
            print("\nALL REGIONS MATCH" + (" (some vs the built-in REF table)"
                                           if refd else ""))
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
