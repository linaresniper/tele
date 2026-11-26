#!/usr/bin/env python3
"""Lee minSdkVersion / targetSdkVersion / package de un AndroidManifest.xml binario dentro de un APK.
Uso: python3 minsdk.py archivo.apk [archivo2.apk ...]
"""
import sys, zipfile, struct

def parse_axml(data):
    # Cabecera
    if len(data) < 8 or data[0:2] != b'\x03\x00':
        return {}
    # String pool
    idx = 8
    def u16(o): return struct.unpack_from('<H', data, o)[0]
    def u32(o): return struct.unpack_from('<I', data, o)[0]

    # Chunk: string pool
    sp_type = u16(idx); sp_hdr = u16(idx+2); sp_size = u32(idx+4)
    str_count = u32(idx+8)
    style_count = u32(idx+12)
    flags = u32(idx+16)
    strings_start = u32(idx+20)
    utf8 = bool(flags & (1 << 8))
    offsets = [u32(idx+28+4*i) for i in range(str_count)]
    base = idx + strings_start
    strings = []
    for off in offsets:
        p = base + off
        if utf8:
            # longitud en bytes (1 o 2 bytes), luego en chars (1 o 2)
            n = data[p]; p += 1
            if n & 0x80:
                n = ((n & 0x7f) << 8) | data[p]; p += 1
            m = data[p]; p += 1
            if m & 0x80:
                m = ((m & 0x7f) << 8) | data[p]; p += 1
            strings.append(data[p:p+m].decode('utf-8', 'replace'))
        else:
            n = u16(p); p += 2
            if n & 0x8000:
                n = ((n & 0x7fff) << 16) | u16(p); p += 2
            strings.append(data[p:p+n*2].decode('utf-16-le', 'replace'))
    idx += sp_size

    res = {}
    android_ns = 'http://schemas.android.com/apk/res/android'
    while idx < len(data):
        ctype = u16(idx); chdr = u16(idx+2); csize = u32(idx+4)
        if ctype == 0x0102:  # START_ELEMENT
            name = strings[u32(idx+20)] if u32(idx+20) < len(strings) else ''
            attr_count = u16(idx+28)
            if name in ('manifest', 'uses-sdk'):
                for i in range(attr_count):
                    aoff = idx + 36 + i*20
                    a_ns = u32(aoff)
                    a_name = u32(aoff+4)
                    a_raw = u32(aoff+8)
                    a_val = u32(aoff+16)
                    aname = strings[a_name] if a_name < len(strings) else ''
                    sval = strings[a_val] if (a_val < len(strings) and a_val != 0xFFFFFFFF) else str(a_val)
                    if name == 'manifest' and aname == 'package':
                        res['package'] = sval
                    if name == 'uses-sdk':
                        if aname == 'minSdkVersion':
                            res['minSdk'] = a_val
                        elif aname == 'targetSdkVersion':
                            res['targetSdk'] = a_val
        if csize == 0:
            break
        idx += csize
    return res

for apk in sys.argv[1:]:
    try:
        with zipfile.ZipFile(apk) as z:
            data = z.read('AndroidManifest.xml')
        info = parse_axml(data)
        print(f"{apk}: pkg={info.get('package')} minSdk={info.get('minSdk')} targetSdk={info.get('targetSdk')}")
    except Exception as e:
        print(f"{apk}: ERROR {e}")
