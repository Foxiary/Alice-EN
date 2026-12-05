# -*- coding: utf-8 -*-
"""Chữ Latin có độ rộng riêng cho 白と黒のアリス (Switch): vá font.fnt, font_b.fnt và exefs/main.

Vì sao chữ bị dính / hở
  Font game là bitmap: mỗi chữ một ô 36x36 điểm, 4 bit mỗi điểm. File không có bảng độ rộng.
  Hàm 0x51d6c trong exefs/main trả về khoảng bước sang chữ kế: 18 cho mọi chữ ASCII, 32 cho
  mọi mã khác. W rộng ~33 điểm nên đè lên chữ sau, còn i, l, . rộng ~10 điểm nên hở.

Cách vá (giống ý tưởng của Collar x Malice: mỗi chữ bước đúng bề rộng của nó, cộng một chút
khoảng hở; engine này khác nên làm bằng bảng nhỏ chứ không sửa .ffu)
  1. font.fnt / font_b.fnt: ô số 0 của plane 0 (mã NUL, không bao giờ vẽ) giữ bảng độ rộng:
       byte   0..255  bước cho mã 0x00xx (ASCII)
       byte 256..511  bước cho mã 0x20xx (nháy cong ‘ ’ “ ” và gạch ngang ―)
     Mỗi chữ = mép phải của nét vẽ + --track (mặc định -1: khoảng hở giữa hai chữ khoảng 1-3 điểm). Dấu cách = --space (10). Ô nào ghi 0 thì giữ 32 như cũ.
     Chữ i của font gốc có 3 điểm rác ở mép phải ô (x = 35): xoá đi.
  2. exefs/main: hàm bước chữ (nhận ra bằng 10 lệnh gốc, nằm ở 0x5108c trong MG, 0x51d6c trong FD)
     nhảy sang một đoạn 15 lệnh đặt ở khoảng trống cuối .text, đoạn đó đọc bảng trong font thay vì
     trả 18.

NSP này có BA chương trình (multi-program), mỗi chương trình một exefs/main và một romfs riêng:
     0100a460141b8000  AliceMPA   trình chọn game (màn hình hai game) - KHÔNG vá
     0100a460141b8001  AliceNX    白と黒のアリス gốc = bản MG, sheet "alice 1"  -> mod đặt ở contents/0100a460141b8001
     0100a460141b8002  AliceFDNX  Twilight line = bản FD, sheet "alice 2"       -> mod đặt ở contents/0100a460141b8002
  Mod đặt sai thư mục chương trình (hoặc exe của chương trình này đè lên chương trình kia) thì game
  chỉ hiện màn hình đen, không có dòng lỗi nào trong log.
  3. Tên mặc định của nữ chính (rodata: 愛日梨, ルナ) đổi theo names.csv (nếu có dòng).

Dùng
  python fontfix.py                  # đọc source/game, ghi dist/FONT/{romfs,exefs/MG,exefs/FD}
  python fontfix.py --track 0 --space 11   # hở hơn một chút
  python fontfix.py --check          # đọc lại dist/FONT và kiểm tra
  python fontfix.py --preview        # thêm logs/font_preview.png (cần Pillow)
Chép dist/FONT/romfs/* vào romfs của mod và dist/FONT/exefs/MG/main vào exefs của mod
(contents/0100a460141b8001/exefs/main); FD tương tự với dist/FONT/exefs/FD/main và ...8002.
File gốc lấy từ NSP: source/game/romfs/font.fnt, font_b.fnt (giống nhau ở cả hai chương trình),
source/game/exefs/MG/main (chương trình ...8001) và source/game/exefs/FD/main (chương trình ...8002).
"""
import argparse, csv, hashlib, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'source', 'game')
OUT = os.path.join(HERE, 'dist', 'FONT')

# ---- font.fnt: u32 plane size, then per plane [u8 plane id][plane size bytes]
CELL, W, H, STRIDE = 648, 36, 36, 18
PLANE_CELLS = 256
INK = 2                       # điểm có độ đậm >= 2 (trên 15) tính là nét vẽ
DEFAULT_TRACK, DEFAULT_SPACE = -1, 10     # chữ sát hơn: track 1 / dấu cách 11 bị chê "hơi xa" khi thử trong game
DEFAULT_SQUEEZE = 1.0         # 1 = chữ rộng như gốc. Thu hẹp chữ cái (0.85) không giúp được gì: engine tự xuống dòng theo cột (50 ký tự/dòng), không theo độ rộng chữ
STRAY_GAP = 8                 # cụm nét cách nét chính >= 8 cột trống là rác
QUOTES = (0x2018, 0x2019, 0x201C, 0x201D)
BAR_ADV = 34                  # ― U+2015 dùng làm gạch ngang dài (font không có — U+2014)

# ---- exefs/main (JP 1.0.0): MG = chương trình 0100a460141b8001, FD = 0100a460141b8002
PROGRAMS = (('MG', '0100a460141b8001', 'AliceNX'), ('FD', '0100a460141b8002', 'AliceFDNX'))
# hàm trả khoảng bước: x0 = font, w1 = mã -> w0. Tìm bằng 10 lệnh gốc này (MG 0x5108c, FD 0x51d6c)
SITE_OLD = (0x12001C29, 0x53083C28, 0xB9080008, 0x7102013F, 0xB9080409,
            0x52800249, 0x7A403900, 0x52800408, 0x1A880120, 0xD65F03C0)
# đoạn mới đặt ngay sau .text (MG 0x9e4c0, FD 0x9f1a0), trong phần đệm tới đầu rodata
CAVE_WORDS = (0x12001C29,     # and   w9, w1, #0xff        ; byte thấp
              0x53083C28,     # ubfx  w8, w1, #8, #8       ; plane
              0xB9080008,     # str   w8, [x0, #2048]      ; (như bản gốc)
              0xB9080409,     # str   w9, [x0, #2052]
              0xF940000A,     # ldr   x10, [x0]            ; buffer plane 0
              0x52800400,     # mov   w0, #32
              0xB400010A,     # cbz   x10, ret
              0x34000088,     # cbz   w8, plane0
              0x7100811F,     # cmp   w8, #0x20
              0x540000A1,     # b.ne  ret
              0x9104014A,     # add   x10, x10, #256       ; bảng cho plane 0x20
              0x38696948,     # plane0: ldrb w8, [x10, x9]
              0x7100011F,     # cmp   w8, #0
              0x1A880000,     # csel  w0, w0, w8, eq       ; 0 -> 32
              0xD65F03C0)     # ret
HEAD = 0x100
NAMES = (('愛日梨', 'default_white'), ('ルナ', 'default_black'))


def say(*a):
    print(*a, flush=True)


# ================================================================ font
class Font(object):
    def __init__(self, raw):
        self.d = bytearray(raw)
        self.psize = struct.unpack_from('<I', raw, 0)[0]
        if self.psize != PLANE_CELLS * CELL:
            raise SystemExit('font.fnt: plane %d byte, lẽ ra %d' % (self.psize, PLANE_CELLS * CELL))
        self.planes, pos = {}, 4
        while pos < len(raw):
            self.planes[raw[pos]] = pos + 1
            pos += 1 + self.psize
        if pos != len(raw) or 0 not in self.planes:
            raise SystemExit('font.fnt: không đọc được các plane')

    def cell_at(self, cp):
        p = self.planes.get(cp >> 8)
        return None if p is None else p + (cp & 255) * CELL

    def pixels(self, cp):
        o = self.cell_at(cp)
        if o is None:
            return None
        b = self.d
        return [[(b[o + y * STRIDE + x // 2] >> (4 * (x & 1))) & 15 for x in range(W)] for y in range(H)]

    def put_pixels(self, cp, px):
        o = self.cell_at(cp)
        for y in range(H):
            for x in range(0, W, 2):
                self.d[o + y * STRIDE + x // 2] = px[y][x] | (px[y][x + 1] << 4)


def ink_cols(px):
    return [any(px[y][x] >= INK for y in range(H)) for x in range(W)]


def stray_clean(px):
    """px without the ink groups far from the main body (and whether it changed)."""
    cols = ink_cols(px)
    groups, x = [], 0
    while x < W:
        if cols[x]:
            s = x
            while x < W and cols[x]:
                x += 1
            groups.append([s, x])
        else:
            x += 1
    merged = []
    for g in groups:
        if merged and g[0] - merged[-1][1] < STRAY_GAP:
            merged[-1][1] = g[1]
        else:
            merged.append(g)
    if len(merged) <= 1:
        return px, False
    weight = [sum(px[y][x] for y in range(H) for x in range(g[0], g[1])) for g in merged]
    keep = merged[weight.index(max(weight))]
    return [[v if keep[0] <= x < keep[1] else 0 for x, v in enumerate(row)] for row in px], True


def ink_right(px):
    cols = ink_cols(px)
    return max((x + 1 for x in range(W) if cols[x]), default=0)


def squeeze_px(px, s):
    """Thu hẹp ô chữ theo chiều ngang với hệ số s < 1 (chiều cao giữ nguyên): mỗi cột mới là trung bình
    theo diện tích của đoạn 1/s cột cũ, gốc ở cột 0 nên lề trái cũng co theo."""
    if s >= 0.999:
        return px
    inv, out = 1.0 / s, []
    for row in px:
        new = []
        for xd in range(W):
            a, b = xd * inv, (xd + 1) * inv
            acc, x = 0.0, int(a)
            while x < b and x < W:
                lo, hi = max(a, x), min(b, x + 1)
                if hi > lo:
                    acc += row[x] * (hi - lo)
                x += 1
            new.append(min(15, int(acc * s + 0.5)))
        out.append(new)
    return out


LETTERS = tuple(range(0x41, 0x5B)) + tuple(range(0x61, 0x7B))     # A-Z a-z: chỉ các chữ này bị thu hẹp


def patch_font(raw, track, space, squeeze=1.0):
    """-> (new bytes, table0, table20, cleaned glyphs). squeeze < 1: chỉ chữ cái A-Z a-z hẹp lại theo chiều ngang;
    chữ số, dấu câu, nháy cong và gạch ngang giữ nguyên hình và độ rộng."""
    f = Font(raw)
    cleaned = []
    for cp in range(0x21, 0x7F):
        px = f.pixels(cp)
        new, was = stray_clean(px)
        if was:
            cleaned.append(chr(cp))
        squeezed = cp in LETTERS and squeeze < 0.999
        if was or squeezed:
            f.put_pixels(cp, squeeze_px(new, squeeze) if squeezed else new)
    if squeeze < 0.999:
        space = max(4, int(round(space * squeeze)))      # dấu cách giữa các chữ hẹp theo
    t0, t20 = bytearray(256), bytearray(256)
    for cp in range(0x21, 0x7F):
        t0[cp] = max(1, min(255, ink_right(f.pixels(cp)) + track))
    t0[0x20] = space
    for cp in QUOTES:
        px = f.pixels(cp)
        if px is not None and ink_right(px):
            t20[cp & 255] = max(1, min(255, ink_right(px) + track))
    if f.pixels(0x2015) is not None and ink_right(f.pixels(0x2015)):
        t20[0x15] = BAR_ADV
    o = f.cell_at(0)
    old = bytes(f.d[o:o + 512])
    if any(old) and old != bytes(t0) + bytes(t20):
        raise SystemExit('font.fnt: ô 0 của plane 0 không trống, không ghi bảng vào đó')
    f.d[o:o + 512] = bytes(t0) + bytes(t20)
    return bytes(f.d), bytes(t0), bytes(t20), cleaned


def read_tables(raw):
    f = Font(raw)
    o = f.cell_at(0)
    return bytes(f.d[o:o + 256]), bytes(f.d[o + 256:o + 512])


# ================================================================ exefs/main (NSO)
def lz4_block(src, out_size):
    dst, i, n = bytearray(), 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        dst += src[i:i + lit]
        i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        mlen = token & 15
        if mlen == 15:
            while True:
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        start = len(dst) - off
        for k in range(mlen + 4):
            dst.append(dst[start + k])
    if len(dst) != out_size:
        raise ValueError('LZ4: %d byte, header ghi %d' % (len(dst), out_size))
    return bytes(dst)


class Nso(object):
    def __init__(self, raw):
        if raw[:4] != b'NSO0':
            raise SystemExit('main không phải NSO')
        flags = struct.unpack_from('<I', raw, 0x0C)[0]
        self.header, self.segs = bytes(raw[:HEAD]), []
        for k in range(3):
            foff, moff, size = struct.unpack_from('<3I', raw, 0x10 + 0x10 * k)
            packed = struct.unpack_from('<I', raw, 0x60 + 4 * k)[0]
            data = raw[foff:foff + packed]
            if flags & (1 << k):
                data = lz4_block(data, size)
            self.segs.append([moff, bytearray(data)])
        no, ns = struct.unpack_from('<I', raw, 0x1C)[0], struct.unpack_from('<I', raw, 0x2C)[0]
        self.name = bytes(raw[no:no + ns]) if no >= HEAD else b''
        self.bss = struct.unpack_from('<I', raw, 0x3C)[0]

    def write(self):
        h = bytearray(self.header)
        struct.pack_into('<I', h, 0x0C, struct.unpack_from('<I', h, 0x0C)[0] & ~7)   # không nén
        struct.pack_into('<I', h, 0x1C, HEAD)
        struct.pack_into('<I', h, 0x2C, len(self.name))
        pos = HEAD + len(self.name)
        for k, (moff, data) in enumerate(self.segs):
            struct.pack_into('<3I', h, 0x10 + 0x10 * k, pos, moff, len(data))
            struct.pack_into('<I', h, 0x60 + 4 * k, len(data))
            h[0xA0 + 0x20 * k:0xC0 + 0x20 * k] = hashlib.sha256(bytes(data)).digest()
            pos += len(data)
        return bytes(h) + self.name + b''.join(bytes(d) for _, d in self.segs)


def b_word(pc, target):
    imm = (target - pc) // 4
    if not -(1 << 25) <= imm < (1 << 25):
        raise ValueError('B quá xa')
    return 0x14000000 | (imm & 0x3FFFFFF)


def read_names(path):
    """{jp: en} from names.csv (columns jp,en,note), '' lines and # lines skipped."""
    out = {}
    if not os.path.isfile(path):
        return out
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.reader(f):
            if len(row) >= 2 and row[0].strip() and not row[0].startswith('#') and row[0].strip() != 'jp' and row[1].strip():
                out[row[0].strip()] = row[1].strip()
    return out


def find_site(text):
    """Offset of the advance routine: the 10 original instructions, exactly once."""
    pat = struct.pack('<10I', *SITE_OLD)
    blob = bytes(text)
    at = blob.find(pat)
    if at < 0 or at % 4 or blob.find(pat, at + 4) >= 0:
        raise SystemExit('main: không thấy đúng một hàm bước chữ gốc (đã vá rồi? dùng main gốc từ NSP)')
    return at


def patch_main(raw, names):
    """-> (new NSO bytes, notes). Refuses a main whose advance routine is not the JP 1.0.0 one."""
    nso = Nso(raw)
    text, ro = nso.segs[0][1], nso.segs[1][1]
    site, cave, text_end = find_site(text), len(text), nso.segs[1][0]
    if cave % 4 or text_end - cave < 4 * len(CAVE_WORDS):
        raise SystemExit('main: .text 0x%x, .rodata 0x%x - không đủ chỗ trống cho đoạn %d lệnh'
                         % (cave, text_end, len(CAVE_WORDS)))
    notes = []
    text.extend(bytes(text_end - len(text)))                       # đệm trống tới đầu rodata
    struct.pack_into('<%dI' % len(CAVE_WORDS), text, cave, *CAVE_WORDS)
    struct.pack_into('<I', text, site, b_word(site, cave))
    notes.append('hàm bước chữ 0x%x -> đoạn 0x%x (%d lệnh)' % (site, cave, len(CAVE_WORDS)))
    for jp, why in NAMES:
        new = names.get(jp)
        if not new:
            continue
        old = b'\0' + jp.encode('utf-8') + b'\0'
        at = bytes(ro).find(old)
        if at < 0 or bytes(ro).find(old, at + 1) >= 0:
            raise SystemExit('main: chuỗi %s không có đúng một chỗ trong rodata' % jp)
        room, nb = len(old) - 2, new.encode('utf-8')
        if len(nb) > room:
            raise SystemExit('tên mặc định %s -> %s: %d byte, chỗ chỉ có %d' % (jp, new, len(nb), room))
        ro[at + 1:at + 1 + room] = nb + bytes(room - len(nb))
        notes.append('tên mặc định %s -> %s' % (jp, new))
    return nso.write(), notes


def ro_module(ro):
    """Name of the program from the .nss path stored in rodata (AliceNX, AliceFDNX, AliceMPA)."""
    blob = bytes(ro)
    end = blob.find(b'.nss')
    start = blob.rfind(b'\\', 0, end) + 1
    return blob[start:end].decode('ascii', 'replace') if end > 0 else ''


# ================================================================ model of the patched routine
def advance(t0, t20, cp):
    """What the patched game returns for code cp (the original: 18 for ASCII, 32 else)."""
    plane, low = cp >> 8, cp & 255
    a = 32
    if plane == 0:
        a = t0[low] or 32
    elif plane == 0x20:
        a = t20[low] or 32
    return a


def preview(src_font, new_font, path):
    try:
        from PIL import Image
    except ImportError:
        say('Chưa có Pillow, bỏ qua ảnh xem trước (pip install pillow)')
        return
    fo, fn = Font(src_font), Font(new_font)
    t0, t20 = read_tables(new_font)
    lines = ['I ask myself in the mirror.', '──Who are you?',
             '“Hello, Snow,” said Airi.', 'WWW mmm iii lll The quick brown fox',
             'No―wait. 1,234.56 (ok)?!']
    rows = []
    for font, adv in ((fo, lambda cp: 18 if cp < 128 else 32), (fn, lambda cp: advance(t0, t20, cp))):
        for ln in lines:
            x, cells = 6, []
            for ch in ln:
                cp = ord(ch)
                if ch != ' ':
                    px = font.pixels(cp)
                    if px is not None:
                        cells.append((x, px))
                x += adv(cp)
            im = Image.new('L', (max(x, 40) + 40, 44), 20)
            for x0, px in cells:
                for y in range(H):
                    for xx in range(W):
                        v = px[y][xx]
                        if v and x0 + xx < im.width:
                            im.putpixel((x0 + xx, y + 4), max(im.getpixel((x0 + xx, y + 4)), v * 17))
            rows.append(im)
    w = max(r.width for r in rows)
    out = Image.new('L', (w, sum(r.height for r in rows) + 12), 0)
    y = 0
    for i, r in enumerate(rows):
        out.paste(r, (0, y))
        y += r.height + (12 if i == len(lines) - 1 else 0)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out.save(path)
    say('Ảnh xem trước (trên: gốc, dưới: đã vá):', path)


# ================================================================ commands
def read(path):
    if not os.path.isfile(path):
        raise SystemExit('Thiếu %s (lấy từ NSP, xem đầu file fontfix.py)' % path)
    with open(path, 'rb') as f:
        return f.read()


def cmd_build(a):
    names = read_names(os.path.join(HERE, a.names))
    os.makedirs(os.path.join(a.out, 'romfs'), exist_ok=True)
    src_first = None
    for name in ('font.fnt', 'font_b.fnt'):
        raw = read(os.path.join(SRC, 'romfs', name))
        new, t0, t20, cleaned = patch_font(raw, a.track, a.space, a.squeeze)
        with open(os.path.join(a.out, 'romfs', name), 'wb') as f:
            f.write(new)
        say('%-11s bảng độ rộng (track %d, dấu cách %d, hẹp x%.2f), xoá điểm rác ở: %s' % (
            name, a.track, t0[0x20], a.squeeze, ' '.join(cleaned) or '-'))
        if src_first is None:
            src_first = (raw, new)
    built = 0
    for tag, tid, module in PROGRAMS:
        src = os.path.join(SRC, 'exefs', tag, 'main')
        if not os.path.isfile(src):
            say('%s: không có %s, bỏ qua exe của %s (%s)' % (tag, src, module, tid))
            continue
        new, notes = patch_main(read(src), names)
        os.makedirs(os.path.join(a.out, 'exefs', tag), exist_ok=True)
        with open(os.path.join(a.out, 'exefs', tag, 'main'), 'wb') as f:
            f.write(new)
        built += 1
        for n in notes:
            say('main %-4s   %s' % (tag, n))
    if not built:
        raise SystemExit('Không có exe nào để vá: cần source/game/exefs/MG/main hoặc FD/main (xem đầu file)')
    say('Đã ghi', a.out)
    if a.preview:
        preview(src_first[0], src_first[1], os.path.join(HERE, 'logs', 'font_preview.png'))
    return cmd_check(a)


def cmd_check(a):
    bad = 0
    tabs = []
    for name in ('font.fnt', 'font_b.fnt'):
        orig, new = read(os.path.join(SRC, 'romfs', name)), read(os.path.join(a.out, 'romfs', name))
        if len(orig) != len(new):
            say('LỖI %s: dài %d, gốc %d' % (name, len(new), len(orig)))
            bad += 1
            continue
        fo, fn = Font(orig), Font(new)
        diff = [i for i in range(len(orig)) if orig[i] != new[i]]
        o0 = fo.cell_at(0)
        outside = [i for i in diff if not (o0 <= i < o0 + 512)]
        cells = sorted({(i - 5) % (fo.psize + 1) // CELL for i in outside})   # plane 0 first block only matters
        t0, t20 = read_tables(new)
        tabs.append((t0, t20))
        say('%-11s khác gốc %d byte: bảng 512 byte + %d byte trong ô chữ %s' % (
            name, len(diff), len(outside), ' '.join(chr(c) for c in cells if 0x20 < c < 0x7f)))
        if any(i < 5 or i >= 5 + fo.psize for i in outside):
            say('LỖI %s: có byte đổi ngoài plane 0' % name)
            bad += 1
        small = [c for c in range(0x21, 0x7F) if not 3 <= t0[c] <= 40]
        if small:
            say('LỖI %s: bước lạ ở %s' % (name, small))
            bad += 1
    for tag, tid, module in PROGRAMS:
        src, dst = os.path.join(SRC, 'exefs', tag, 'main'), os.path.join(a.out, 'exefs', tag, 'main')
        if not os.path.isfile(src):
            continue
        n0, n1 = Nso(read(src)), Nso(read(dst))
        t0_, t1_ = n0.segs[0][1], n1.segs[0][1]
        site, cave = find_site(t0_), len(t0_)
        changed = [i for i in range(len(t0_)) if t0_[i] != t1_[i]]
        ok_site = all(site <= i < site + 4 for i in changed)
        cave_ok = struct.unpack_from('<%dI' % len(CAVE_WORDS), t1_, cave) == CAVE_WORDS
        say('main %-4s   .text khác gốc %d byte (chỉ tại 0x%x: %s), đoạn mới ở 0x%x %s, .rodata khác %d byte' % (
            tag, len(changed), site, 'đúng' if ok_site else 'SAI', cave, 'đúng' if cave_ok else 'SAI',
            sum(1 for x, y in zip(n0.segs[1][1], n1.segs[1][1]) if x != y)))
        if not ok_site or not cave_ok or struct.unpack_from('<I', t1_, site)[0] != b_word(site, cave):
            bad += 1
        if n0.segs[2][1] != n1.segs[2][1]:
            say('LỖI main %s: .data đổi' % tag)
            bad += 1
        if ro_module(n1.segs[1][1]) != module:
            say('LỖI main %s: module trong rodata là %s, cần %s' % (tag, ro_module(n1.segs[1][1]), module))
            bad += 1
    if tabs:
        t0, t20 = tabs[0]
        say('Ví dụ bước: I=%d W=%d m=%d i=%d .=%d dấu cách=%d “=%d' % (
            advance(t0, t20, ord('I')), advance(t0, t20, ord('W')), advance(t0, t20, ord('m')),
            advance(t0, t20, ord('i')), advance(t0, t20, ord('.')), advance(t0, t20, 32), advance(t0, t20, 0x201C)))
    say('KIỂM TRA: ' + ('đạt' if not bad else '%d lỗi' % bad))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--track', type=int, default=DEFAULT_TRACK, help='khoảng hở thêm sau mép phải mỗi chữ (điểm)')
    ap.add_argument('--space', type=int, default=DEFAULT_SPACE, help='bước của dấu cách (trước khi nhân với --squeeze)')
    ap.add_argument('--squeeze', type=float, default=DEFAULT_SQUEEZE,
                    help='thu hẹp chữ cái A-Z a-z theo chiều ngang, chữ số và dấu câu giữ nguyên (1 = không thu; 0.85 = hẹp 15%%)')
    ap.add_argument('--names', default='names.csv', help='bảng tên (chỉ dùng cho tên mặc định của nữ chính)')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--preview', action='store_true')
    ap.add_argument('--check', action='store_true', help='chỉ đọc lại dist/FONT')
    a = ap.parse_args()
    return cmd_check(a) if a.check else cmd_build(a)


if __name__ == '__main__':
    sys.exit(main())
