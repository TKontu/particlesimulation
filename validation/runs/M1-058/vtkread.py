"""Minimal reader for the binary legacy VTK point files that the DualSPHysics tools write. LLM-built."""
import numpy as np

TYPES = {"float": ">f4", "double": ">f8", "unsigned_int": ">u4", "int": ">i4", "unsigned_short": ">u2", "unsigned_char": ">u1", "short": ">i2", "char": ">i1"}


def read(path):
    """dict of arrays: 'points' (n, 3) and every point-data field"""
    b, i, n, out = open(path, "rb").read(), 0, 0, {}

    def line():
        nonlocal i
        j = b.index(b"\n", i)
        s, i = b[i:j].decode("latin1").split(), j + 1
        return s

    def take(name, count, t):
        nonlocal i
        d = np.dtype(TYPES[t])
        a = np.frombuffer(b, d, count, i)
        i += count * d.itemsize
        out[name] = a.astype(d.newbyteorder("="))

    line(), line()
    assert line() == ["BINARY"], path
    while i < len(b):
        s = line()
        if not s or s[0] in ("DATASET", "LOOKUP_TABLE", "METADATA"):
            continue
        if s[0] == "POINTS":
            n = int(s[1])
            take("points", 3 * n, s[2])
            out["points"] = out["points"].reshape(n, 3)
        elif s[0] in ("VERTICES", "LINES", "POLYGONS"):
            i += 4 * int(s[2])
        elif s[0] == "POINT_DATA":
            assert int(s[1]) == n
        elif s[0] == "SCALARS":
            name, t = s[1], s[2]
            assert line()[0] == "LOOKUP_TABLE"
            take(name, n, t)
        elif s[0] in ("VECTORS", "NORMALS"):
            take(s[1], 3 * n, s[2])
            out[s[1]] = out[s[1]].reshape(n, 3)
        elif s[0] == "FIELD":
            for _ in range(int(s[2])):
                name, c, m, t = line() or line()
                take(name, int(c) * int(m), t)
                if int(c) > 1:
                    out[name] = out[name].reshape(int(m), int(c))
        else:
            raise ValueError(f"{path}: {s[:4]}")
    return out
