#!/usr/bin/env python3
"""Clip a (Geo)TIFF inside a zip to the Day 26 study area, with the Python standard library only (runs on a plain Mac).
Reads only the strips/tiles that touch the area. Handles no compression, Deflate, LZW, PackBits and predictors 1/2/3.
    python3 03_scripts/clip_tiff.py 01_raw_data/flurabstand_2020/Flurabstand_2020.zip
Writes <name>_studyarea.f32 (float32, north-up) + .json next to the zip."""
import sys, zipfile, struct, zlib, json, io, re
from pathlib import Path
BBOX = (395700, 5816300, 397700, 5818300)


def lzw(data):
    out = bytearray(); table = [bytes([i]) for i in range(256)] + [b"", b""]; bits = 9; prev = None; pos = 0; n = len(data) * 8
    while pos + bits <= n:
        v = int.from_bytes(data[pos // 8:pos // 8 + 3].ljust(3, b"\0"), "big") >> (24 - bits - pos % 8) & ((1 << bits) - 1); pos += bits
        if v == 256: table = table[:258]; bits = 9; prev = None; continue
        if v == 257: break
        if prev is None: e = table[v]
        elif v < len(table): e = table[v]; table.append(prev + e[:1])
        else: e = prev + prev[:1]; table.append(e)
        out += e; prev = e
        if len(table) + 1 >= (1 << bits) and bits < 12: bits += 1
    return bytes(out)


def packbits(d):
    o = bytearray(); i = 0
    while i < len(d):
        n = d[i]; i += 1
        if n < 128: o += d[i:i + n + 1]; i += n + 1
        elif n > 128: o += d[i:i + 1] * (257 - n); i += 1
    return bytes(o)


class Need(Exception):
    pass


class Stream:
    """reads a zip member through `unzip -p` in passes; each pass collects the byte ranges asked for so far, then stops early"""
    def __init__(self, zpath, member):
        self.z, self.m, self.cache, self.want = str(zpath), member, {}, set()

    def seek(self, a): self.pos = a

    def read(self, n):
        a = self.pos
        for (s0, n0), b in self.cache.items():
            if s0 <= a and a + n <= s0 + n0 and len(b) >= a - s0 + n: return b[a - s0:a - s0 + n]
            if s0 <= a < s0 + n0 and len(b) < n0 and a + n > s0 + len(b): return b[a - s0:]      # end of file
        self.want.add((a, max(n, 8 << 20) if n < (1 << 20) else n)); raise Need()      # small reads: take 8 MB around them, saves passes

    def missing(self, ranges):
        return [(a, n) for a, n in ranges if not any(s0 <= a and a + n <= s0 + n0 for s0, n0 in self.cache)]

    def fetch(self):
        import subprocess
        want = sorted(self.want); self.want = set()
        if not want: return
        print(f"  reading {len(want)} pieces from the zip (one pass through the file) ...", flush=True)
        p = subprocess.Popen(["unzip", "-p", self.z, self.m], stdout=subprocess.PIPE, bufsize=1 << 22)
        pos, i, buf = 0, 0, {}
        end = max(a + n for a, n in want)
        while pos < end:
            chunk = p.stdout.read(1 << 22)
            if not chunk: break
            c1 = pos + len(chunk)
            for a, n in want:
                if a < c1 and a + n > pos:
                    lo, hi = max(a, pos), min(a + n, c1)
                    buf.setdefault((a, n), bytearray()).extend(chunk[lo - pos:hi - pos])
            pos = c1
        p.kill()
        for k, v in buf.items(): self.cache[k] = bytes(v)


def main(path):
    path = Path(path); tmp = None
    if path.suffix.lower() in (".tif", ".tiff"):
        opener, names = (lambda n: open(path, "rb")), [path.name]
    else:
        z = zipfile.ZipFile(path); names = [m for m in z.namelist() if re.search(r"\.tiff?$", m, re.I)]
        try:
            z.open(names[0]).close(); opener = z.open
        except NotImplementedError:          # Deflate64 (big zips made on Windows): stream it through macOS unzip, nothing is written to disk
            opener = lambda n: Stream(path, n)
    print("tiffs:", names)
    for name in names:
        f = opener(name)
        if isinstance(f, Stream):
            while True:
                try:
                    clip_one(f, name, path); break
                except Need:
                    f.fetch()
        else:
            clip_one(f, name, path)


def clip_one(f, name, path):
    if True:

        class Lazy:      # reads only the bytes that are asked for, so a multi-GB TIFF never sits in memory
            def __getitem__(self, sl):
                a = sl.start or 0
                if sl.stop is None: f.seek(a); return f.read(1 << 20)
                f.seek(a); return f.read(sl.stop - a)
        raw = Lazy()
        bo = "<" if raw[:2] == b"II" else ">"
        big = struct.unpack(bo + "H", raw[2:4])[0] == 43
        off = struct.unpack(bo + ("Q" if big else "I"), raw[8:16] if big else raw[4:8])[0]
        n = struct.unpack(bo + ("Q" if big else "H"), raw[off:off + (8 if big else 2)])[0]; p = off + (8 if big else 2)
        T = {}; esz = 20 if big else 12
        sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 11: 4, 12: 8, 16: 8, 17: 1, 18: 8}
        fmts = {1: "B", 2: "c", 3: "H", 4: "I", 5: "II", 7: "B", 11: "f", 12: "d", 16: "Q", 17: "b", 18: "Q"}
        for k in range(n):
            e = raw[p + k * esz:p + (k + 1) * esz]
            tag, typ = struct.unpack(bo + "HH", e[:4]); cnt = struct.unpack(bo + ("Q" if big else "I"), e[4:12] if big else e[4:8])[0]
            vb = e[12:20] if big else e[8:12]; sz = sizes.get(typ, 1) * cnt
            o_ = struct.unpack(bo + ("Q" if big else "I"), vb)[0] if sz > len(vb) else 0
            data = vb[:sz] if sz <= len(vb) else raw[o_:o_ + sz]
            if typ == 2: T[tag] = data.rstrip(b"\0").decode("latin1"); continue
            fm = fmts.get(typ, "B"); T[tag] = list(struct.unpack(bo + fm * cnt, data[:struct.calcsize(bo + fm * cnt)]))
        W, H = T[256][0], T[257][0]; bps = T.get(258, [32])[0]; comp = T.get(259, [1])[0]; pred = T.get(317, [1])[0]; sf = T.get(339, [3])[0]
        scale = T[33550]; tie = T[33922]; sx, sy = scale[0], scale[1]; X0, Y0 = tie[3] - tie[0] * sx, tie[4] + tie[1] * sy
        nod = T.get(42113); nod = float(nod) if nod is not None else None
        print(f"{name}: {W}×{H} px, {sx} m, origin {X0},{Y0}, bits {bps}, compression {comp}, predictor {pred}, nodata {nod}")
        c0, c1 = int((BBOX[0] - X0) // sx), int(-(-(BBOX[2] - X0) // sx)); r0, r1 = int((Y0 - BBOX[3]) // sy), int(-(-(Y0 - BBOX[1]) // sy))
        c0, r0 = max(0, c0), max(0, r0); c1, r1 = min(W, c1), min(H, r1); OW, OH = c1 - c0, r1 - r0
        dt = {(3, 32): "f", (3, 64): "d", (1, 8): "B", (1, 16): "H", (1, 32): "I", (2, 16): "h", (2, 32): "i"}[(sf, bps)]; bpp = bps // 8
        dec = {1: lambda d: d, 8: zlib.decompress, 32946: zlib.decompress, 5: lzw, 32773: packbits}[comp]
        out = [nod if nod is not None else -9999.0] * (OW * OH)

        def unpred(b, w, rows):
            if pred == 1: return b
            b = bytearray(b)
            if pred == 2:      # horizontal differencing on whole samples
                it = {1: "B", 2: "H", 4: "I", 8: "Q"}[bpp]; m = (1 << (8 * bpp)) - 1
                v = list(struct.unpack(bo + it * (len(b) // bpp), bytes(b)))
                for r in range(rows):
                    for i in range(r * w + 1, (r + 1) * w): v[i] = (v[i] + v[i - 1]) & m
                return struct.pack(bo + it * len(v), *v)
            o = bytearray(len(b))      # predictor 3: byte-wise differencing, then bytes reordered by significance
            for r in range(rows):
                row = b[r * w * bpp:(r + 1) * w * bpp]
                for i in range(1, len(row)): row[i] = (row[i] + row[i - 1]) & 255
                for x in range(w):
                    for k in range(bpp):
                        o[r * w * bpp + x * bpp + (k if bo == ">" else bpp - 1 - k)] = row[k * w + x]
            return bytes(o)

        if isinstance(f, Stream):          # ask for every needed strip/tile in one pass
            if 322 in T:
                tw, th = T[322][0], T[323][0]; tx = -(-W // tw)
                idx = [ty_ * tx + tx_ for ty_ in range(r0 // th, (r1 - 1) // th + 1) for tx_ in range(c0 // tw, (c1 - 1) // tw + 1)]; offs, cnts = T[324], T[325]
            else:
                rps = T.get(278, [H])[0]; idx = list(range(r0 // rps, (r1 - 1) // rps + 1)); offs, cnts = T[273], T[279]
            miss = f.missing([(offs[i], cnts[i]) for i in idx])
            if miss: f.want.update(miss); raise Need()
        if 322 in T:      # tiled
            tw, th = T[322][0], T[323][0]; offs, cnts = T[324], T[325]; tx = -(-W // tw)
            for ty_ in range(r0 // th, (r1 - 1) // th + 1):
                for tx_ in range(c0 // tw, (c1 - 1) // tw + 1):
                    i = ty_ * tx + tx_; b = unpred(dec(raw[offs[i]:offs[i] + cnts[i]]), tw, th)
                    vals = struct.unpack(bo + dt * (tw * th), b[:tw * th * bpp])
                    for rr in range(th):
                        R = ty_ * th + rr
                        if not (r0 <= R < r1): continue
                        for cc in range(tw):
                            C = tx_ * tw + cc
                            if c0 <= C < c1: out[(R - r0) * OW + C - c0] = vals[rr * tw + cc]
        else:             # strips
            rps = T.get(278, [H])[0]; offs, cnts = T[273], T[279]
            for s in range(r0 // rps, (r1 - 1) // rps + 1):
                rows = min(rps, H - s * rps); b = unpred(dec(raw[offs[s]:offs[s] + cnts[s]]), W, rows)
                for rr in range(rows):
                    R = s * rps + rr
                    if not (r0 <= R < r1): continue
                    vals = struct.unpack(bo + dt * OW, b[(rr * W + c0) * bpp:(rr * W + c1) * bpp]); out[(R - r0) * OW:(R - r0 + 1) * OW] = vals
        stem = path.parent / (Path(name).stem + "_studyarea")
        open(str(stem) + ".f32", "wb").write(struct.pack("<%df" % len(out), *[float(v) for v in out]))
        json.dump({"width": OW, "height": OH, "res": sx, "x0": X0 + c0 * sx, "y1": Y0 - r0 * sy, "crs": "EPSG:25833 (from the GeoTIFF)", "nodata": nod,
                   "source": f"{path.name}/{name}", "tags": {k: (v if not isinstance(v, list) or len(v) < 20 else f"{len(v)} values") for k, v in T.items() if k not in (273, 279, 324, 325)}},
                  open(str(stem) + ".json", "w"), indent=1, default=str)
        print("→", str(stem) + ".f32", f"{OW}×{OH}")



if __name__ == "__main__":
    main(sys.argv[1])
