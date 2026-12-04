"""Read-only UE4 save-property helpers, adapted from the local lysave tool.

The client validates and decompresses the save before calling these helpers.
"""
import struct

def rstr(d, o):
    n = struct.unpack_from('<i', d, o)[0]; o += 4
    if n == 0: return '', o
    if n < 0: return d[o:o-2*n].decode('utf-16-le')[:-1], o - 2*n
    return d[o:o+n-1].decode('latin-1'), o + n

def wstr(s):
    b = s.encode('latin-1') + b'\0'; return struct.pack('<i', len(b)) + b

def header_end(d):
    o = 4 + 4 + 4 + 6 + 4; _, o = rstr(d, o)
    o += 4; n = struct.unpack_from('<i', d, o)[0]; o += 4 + n * 20
    _, o = rstr(d, o); return o

def prop_head(d, o):
    typ, o = rstr(d, o); size_off = o; o += 8; extra = None
    if typ == 'StructProperty': extra, o = rstr(d, o); o += 17
    elif typ in ('ArrayProperty', 'SetProperty', 'EnumProperty', 'ByteProperty'): extra, o = rstr(d, o); o += 1
    elif typ == 'MapProperty':
        k, o = rstr(d, o); v, o = rstr(d, o); extra = (k, v); o += 1
    elif typ == 'BoolProperty': o += 2
    else: o += 1
    return typ, size_off, o, extra

def skip_props(d, p):
    while True:
        name, p = rstr(d, p)
        if name == 'None': return p
        typ, so, data, _ = prop_head(d, p)
        p = data + struct.unpack_from('<q', d, so)[0]

def find_arrays(d, name):
    key = wstr(name) + wstr('ArrayProperty'); out = []; o = d.find(key)
    while o >= 0: out.append(o); o = d.find(key, o + 1)
    return out

def name_array(d, name):
    offs = find_arrays(d, name); assert len(offs) == 1, (name, len(offs))
    _, o = rstr(d, offs[0]); typ, so, data, extra = prop_head(d, o); assert extra == 'NameProperty'
    cnt = struct.unpack_from('<i', d, data)[0]; p = data + 4; names = []
    for _ in range(cnt): n, p = rstr(d, p); names.append(n)
    return dict(data=data, end=p, names=names)

def top_prop(d, name):
    """Offset of a top-level property's name FString."""
    o = header_end(d)
    while True:
        n, p = rstr(d, o); assert n != 'None', name
        typ, so, data, _ = prop_head(d, p)
        if n == name: return o
        o = data + struct.unpack_from('<q', d, so)[0]

def struct_array(d, start):
    """Element byte ranges of an ArrayProperty<StructProperty> whose name FString starts at `start`."""
    _, o = rstr(d, start); typ, so, data, extra = prop_head(d, o)
    assert typ == 'ArrayProperty' and extra == 'StructProperty'
    cnt = struct.unpack_from('<i', d, data)[0]; p = data + 4
    _, p = rstr(d, p); _, p = rstr(d, p); p += 8; _, p = rstr(d, p); p += 17
    elems = []
    for _ in range(cnt): q = skip_props(d, p); elems.append((p, q)); p = q
    assert p == data + struct.unpack_from('<q', d, so)[0]
    return data, elems
