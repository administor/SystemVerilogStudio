"""Check that the published exe embeds an icon + version resource.

Minimal PE resource-directory walker (no third-party deps):
counts RT_ICON / RT_GROUP_ICON / RT_VERSION entries in dist exe.
Usage: .venv/Scripts/python.exe scripts/check_exe_resources.py [exe]
"""
import struct
import sys

RT_ICON = 3
RT_GROUP_ICON = 14
RT_VERSION = 16


def count_resources(path):
    data = open(path, "rb").read()
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[e_lfanew:e_lfanew + 4] == b"PE\0\0", "not a PE file"
    coff = e_lfanew + 4
    _machine, nsec, _ts, _sym, _nsym, optsize, _chars = struct.unpack_from(
        "<HHIIIHH", data, coff)
    opt = coff + 20
    magic = struct.unpack_from("<H", data, opt)[0]
    dd_off = opt + (0x60 if magic == 0x10B else 0x70)
    rva, _size = struct.unpack_from("<II", data, dd_off + 8 * 2)  # dir index 2
    sec = opt + optsize

    def rva2off(r):
        for i in range(nsec):
            vs, va, rs, ro = struct.unpack_from("<IIII", data, sec + i * 40 + 8)
            if va <= r < va + max(vs, rs):
                return ro + (r - va)
        raise ValueError("bad rva 0x%x" % r)

    types = {}

    seen_types = set()

    def walk(off, level, cur_type=None):
        # Dir header: Characteristics(4) TimeDateStamp(4) Major(2) Minor(2)
        #            NumberOfNamedEntries(2) NumberOfIdEntries(2)
        n_named, n_id = struct.unpack_from("<HH", data, off + 12)
        for i in range(n_named + n_id):
            name_rva, entry_rva = struct.unpack_from(
                "<II", data, off + 16 + i * 8)
            # name_rva = integer id, or (high bit set) offset to a name string.
            ident = None if (name_rva & 0x80000000) else name_rva
            nxt = cur_type if cur_type is not None else ident
            if entry_rva & 0x80000000:
                # RVAs inside the resource directory are relative to the
                # resource SECTION base (res_rva), not absolute image RVAs.
                walk(rva2off(rva + (entry_rva & 0x7FFFFFFF)), level + 1, nxt)
            elif nxt is not None:
                seen_types.add(nxt)

    walk(rva2off(rva), 0)
    return (len(seen_types & {RT_ICON}), len(seen_types & {RT_GROUP_ICON}),
            len(seen_types & {RT_VERSION}))


if __name__ == "__main__":
    exe = sys.argv[1] if len(sys.argv) > 1 else "dist/SystemVerilogStudio.exe"
    n_icon, n_group, n_ver = count_resources(exe)
    print("%s: RT_ICON=%d RT_GROUP_ICON=%d RT_VERSION=%d" % (exe, n_icon, n_group, n_ver))
    ok = n_icon > 0 and n_group > 0 and n_ver > 0
    print("OK" if ok else "MISSING RESOURCES")
    sys.exit(0 if ok else 1)
