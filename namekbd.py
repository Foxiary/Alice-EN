# -*- coding: utf-8 -*-
"""Màn nhập tên (Name Entry) của 白と黒のアリス: bàn phím A–Z và 3 nút Reset / Delete / OK.

Gọi từ exe_ui.py (sau khi chuỗi đã dịch được ghi vào .rodata), cho cả MG (AliceNX) và FD (AliceFDNX).

Bảng phím trong .data: 55 phím + 4 nút + dòng kết (id -1), mỗi dòng 32 byte
  +0 u32 id   +8 char* nhãn   +16 u32 loại (0 phím, -1 ô trống, 6..9 nút)   +24 char* ứng viên
Hai con trỏ là reloc R_AARCH64_RELATIVE (ô trong ảnh = 0, địa chỉ thật nằm ở addend của RELA), nên đổi
chuỗi = đổi addend. Game xếp phím theo thứ tự vào lưới 17 cột, bỏ cột 5 và 11 và các hàng lẻ, nên 55
phím = 4 hàng 15/15/15/10. Chọn phím -> ô ứng viên hiện các ký tự của chuỗi ứng viên (UTF-8) -> chọn 1
ký tự -> về lưới. Tên tối đa 5 ký tự.

Bố cục mới (phím chữ: ứng viên = chữ hoa + chữ thường):
  A B C D E   F G H I J   K L M N O
  P Q R S T   U V W X Y   Z - ' .
  1 2 3 4 5   6 7 8 9 0   ! ?
Chuỗi mới ghi vào chỗ các chuỗi ứng viên kana cũ (chỉ bảng này trỏ tới, kiểm bằng RELA + ADRP/ADD/ADR).
Nhãn chữ hẹp (I, - ' . ! ?) có 1 dấu cách đầu cho cân giữa ô (nhãn chỉ để vẽ, không vào tên).

Ba nút hàng dưới là ô lưới 153/154/155, chữ canh trái tại x 129 / 341 / 538 (y 625), ô vàng (con trỏ)
vẽ tại x-2, y-3, rộng 72 cố định (hằng số trong code). Sửa: x của nút giữa để khoảng trống chữ
Reset–Delete = Delete–OK, ô vàng rộng theo chữ (lề PAD mỗi bên, tối thiểu 72) và canh giữa chữ.
"""
import struct

import fontfix as F

R_RELATIVE = 0x403
KANA0 = 'あぁアァ亜'.encode('utf-8')      # đầu chuỗi ứng viên của phím あ (dòng 0)
KEYS = 55
ROWS = ('ABCDEFGHIJKLMNO', "PQRSTUVWXYZ-'.", '1234567890!?', '')
ROW_LEN = (15, 15, 15, 10)
SPACE_BELOW = 16          # nhãn rộng dưới 16 điểm thì thêm 1 dấu cách đầu (dấu cách = 10 điểm)
BUTTON_Y = 625
BUTTON_CELLS = (153, 154, 155)    # Reset (và Back khi đang chọn ứng viên) / Delete / OK
BUTTON_IDS = ((92, 91), (93,), (94,))   # id dòng bảng có nhãn hiện ở ô đó
CURSOR_W, CURSOR_DX, CURSOR_DY = 72, -2, -3
BEARING = 3               # mực chữ Latin bắt đầu sau x khoảng 3 điểm (đo trên ảnh chụp game)
PAD = 7                   # lề ô vàng mỗi bên chữ
TEXT_BOX = 128            # hộp chữ của nút (init: 128x48)


def layout():
    """-> 55 x (chữ, ứng viên) hoặc None (ô trống)."""
    out = []
    for row, n in zip(ROWS, ROW_LEN):
        for c in row:
            out.append((c, c + c.lower() if c.isalpha() else c))
        out.extend([None] * (n - len(row)))
    assert len(out) == KEYS
    return out


# ---------------------------------------------------------------- ảnh nạp

class Image(object):
    """Ảnh nạp ghép từ các segment của fontfix.Nso; ghi thẳng vào segment."""

    def __init__(self, nso):
        self.nso = nso
        end = max(m + len(d) for m, d in nso.segs)
        self.img = bytearray(end)
        for m, d in nso.segs:
            self.img[m:m + len(d)] = d

    def seg(self, a, n=1):
        for k, (m, d) in enumerate(self.nso.segs):
            if m <= a and a + n <= m + len(d):
                return k, a - m
        raise ValueError('0x%x nằm ngoài các segment' % a)

    def write(self, a, b):
        k, o = self.seg(a, len(b))
        self.nso.segs[k][1][o:o + len(b)] = b
        self.img[a:a + len(b)] = b

    def u32(self, a):
        return struct.unpack_from('<I', self.img, a)[0]

    def cstr(self, a):
        return bytes(self.img[a:self.img.index(b'\0', a)])

    def text(self):
        m, d = self.nso.segs[0]
        if m != 0:
            raise ValueError('.text không bắt đầu ở 0')
        return d

    def rodata(self):
        m, d = self.nso.segs[1]
        return m, m + len(d)

    def relocs(self):
        """{place: (địa chỉ dòng RELA, addend)} của các reloc RELATIVE."""
        mod0 = self.u32(4)
        if self.img[mod0:mod0 + 4] != b'MOD0':
            raise ValueError('không thấy MOD0')
        p = mod0 + struct.unpack_from('<i', self.img, mod0 + 4)[0]
        tags = {}
        while True:
            t, v = struct.unpack_from('<qQ', self.img, p)
            p += 16
            if t == 0:
                break
            tags.setdefault(t, v)
        rela, size, ent = tags[7], tags[8], tags.get(9, 24) or 24
        out = {}
        for q in range(rela, rela + size, ent):
            off, info, add = struct.unpack_from('<QQq', self.img, q)
            if info & 0xffffffff == R_RELATIVE:
                out[off] = (q, add)
        return out


def _simm21(x):
    imm = ((x >> 29) & 3) | (((x >> 5) & 0x7ffff) << 2)
    return imm - (1 << 21) if imm & (1 << 20) else imm


def code_targets(text):
    """Địa chỉ code trỏ tới: ADR, và ADRP + mọi ADD/LDR/STR lấy thanh ghi đó làm gốc trong 32 lệnh sau,
    tới khi thanh ghi bị ghi đè. Chỉ dùng để loại chuỗi khỏi kho ghi đè."""
    n = len(text) // 4
    ins = struct.unpack_from('<%dI' % n, text)
    out = set()
    for i, x in enumerate(ins):
        top = x & 0x9f000000
        if top == 0x10000000:
            out.add(i * 4 + _simm21(x))
        elif top == 0x90000000:
            rd = x & 31
            page = ((i * 4) & ~0xfff) + (_simm21(x) << 12)
            for y in ins[i + 1:i + 33]:
                ldst = y & 0x3b000000 == 0x39000000
                if (y >> 5) & 31 == rd:
                    if y & 0xff800000 == 0x91000000:
                        out.add(page + ((y >> 10) & 0xfff))
                    elif ldst:
                        out.add(page + (((y >> 10) & 0xfff) << (y >> 30)))
                if y & 31 == rd and not (ldst and not y & (1 << 22)):
                    break           # thanh ghi bị ghi đè (lệnh ghi bộ nhớ thì Rt là nguồn)
    return out


# ---------------------------------------------------------------- bảng phím

def find_table(im, rel):
    lo, hi = im.rodata()
    a = im.img.find(KANA0, lo, hi)
    while a > 0 and im.img[a - 1] != 0:
        a = im.img.find(KANA0, a + 1, hi)
    if a < 0:
        raise ValueError('không thấy chuỗi ứng viên あぁアァ亜… (exe đã sửa bàn phím rồi?)')
    places = [p for p, (q, add) in rel.items() if add == a]
    if len(places) != 1:
        raise ValueError('chuỗi あぁアァ亜… có %d reloc, cần đúng 1' % len(places))
    e0 = places[0] - 24
    if im.u32(e0) != 0 or im.cstr(rel[e0 + 8][1]) != 'あ'.encode('utf-8'):
        raise ValueError('bảng phím không có dạng mong đợi tại 0x%x' % e0)
    rows, e = [], e0
    while True:
        i = im.u32(e)
        if i == 0xffffffff:
            break
        rows.append(dict(at=e, id=i, kind=im.u32(e + 16),
                         label=rel[e + 8][1], cands=rel[e + 24][1]))
        e += 32
        if len(rows) > 80:
            raise ValueError('bảng phím không có dòng kết')
    keys = [r for r in rows if r['id'] < 91]
    if [r['id'] for r in keys] != list(range(KEYS)):
        raise ValueError('bảng phím không phải 55 phím id 0..54')
    return rows


def blank_strings(im, rows):
    """Nhãn '　' và ứng viên '' của ô trống có sẵn trong bảng gốc."""
    for r in rows:
        if r['kind'] == 0xffffffff:
            if im.cstr(r['label']) == '　'.encode('utf-8') and im.cstr(r['cands']) == b'':
                return r['label'], r['cands']
    raise ValueError('không thấy ô trống trong bảng phím')


def pool_regions(im, rows, rel, reserved):
    """Chuỗi ứng viên kana của các phím: [(đầu, cuối gồm NUL)] chỉ bảng trỏ tới."""
    targets = code_targets(im.text())
    addends = {}
    for p, (q, add) in rel.items():
        addends.setdefault(add, []).append(p)
    out = []
    for r in rows:
        if r['id'] >= 91 or r['kind'] != 0:
            continue
        a = r['cands']
        e = im.img.index(b'\0', a)
        if im.img[a - 1] != 0 or not im.img[a:e].decode('utf-8', 'replace').startswith(
                im.cstr(r['label']).decode('utf-8', 'replace')[:1]):
            continue
        refs = [p for x in range(a, e + 1) for p in addends.get(x, [])]
        if refs != [r['at'] + 24]:
            continue
        if any(x in targets for x in range(a, e + 1)):
            continue
        if any(lo < e + 1 and a < hi for lo, hi in reserved):
            continue
        out.append((a, e + 1))
    return out


def label_text(t, c):
    w = F.advance(t[0], t[1], ord(c))
    return (' ' + c) if w < SPACE_BELOW else c


def plan_keys(t):
    """-> 55 x (nhãn bytes, ứng viên bytes) hoặc None."""
    out = []
    for k in layout():
        if k is None:
            out.append(None)
        else:
            c, cands = k
            out.append((label_text(t, c).encode('ascii'), cands.encode('ascii')))
    return out


# ---------------------------------------------------------------- nút

def movz_w(rd, imm):
    return 0x52800000 | (imm << 5) | rd


def movn_w(rd, imm):
    return 0x12800000 | (imm << 5) | rd


def movz_x(rd, imm):
    return 0xD2800000 | (imm << 5) | rd


def movk_x32(rd, imm):
    return 0xF2C00000 | (imm << 5) | rd


def mov_w(rd, v):
    return movz_w(rd, v) if v >= 0 else movn_w(rd, -v - 1)


STR_W8_X20_32 = 0xB9000000 | (8 << 10) | (20 << 5) | 8


def find_words(text, words, start=0):
    pat = struct.pack('<%dI' % len(words), *words)
    hits, a = [], text.find(pat, start)
    while a >= 0:
        if a % 4 == 0:
            hits.append(a)
        a = text.find(pat, a + 1)
    return hits


def find_button_x(text, x0):
    """Lệnh MOVZ x9,#x0 có MOVK x9,#625,lsl#32 trong 4 lệnh sau -> địa chỉ MOVZ."""
    hits = []
    for a in find_words(text, [movz_x(9, x0)]):
        nxt = struct.unpack_from('<4I', text, a + 4)
        if movk_x32(9, BUTTON_Y) in nxt:
            hits.append(a)
    if len(hits) != 1:
        raise ValueError('vị trí nút x=%d: %d chỗ khớp, cần 1' % (x0, len(hits)))
    return hits[0]


def find_cursor(text, cell, w=CURSOR_W, dx=CURSOR_DX):
    hits = find_words(text, [movz_w(8, w), mov_w(9, CURSOR_DY), STR_W8_X20_32, mov_w(10, dx), movz_w(8, cell)])
    if len(hits) != 1:
        raise ValueError('con trỏ ô %d: %d chỗ khớp, cần 1' % (cell, len(hits)))
    return hits[0]


def plan_buttons(t, labels):
    """labels: [[nhãn ô 153...], [ô 154], [ô 155]] (str) -> [(x, rộng ô vàng, lệch x ô vàng)]."""
    adv = [max(sum(F.advance(t[0], t[1], ord(c)) for c in s) for s in g) for g in labels]
    first = [sum(F.advance(t[0], t[1], ord(c)) for c in g[0]) for g in labels]
    x = [129, None, 538]
    # khoảng trống mực chữ: (x1 + B) - (x0 + a0) = (x2 + B) - (x1 + a1)
    x[1] = int((x[0] + first[0] + x[2] - first[1]) / 2.0 + 0.5)
    out = []
    for xi, a in zip(x, adv):
        l, r = xi + BEARING - PAD, xi + a + PAD
        if r - l < CURSOR_W:
            c = (l + r) / 2.0
            l = int(c - CURSOR_W / 2.0 + 0.5)
            r = l + CURSOR_W
        out.append((xi, r - l, l - xi))
    return out, adv


# ---------------------------------------------------------------- áp

def apply(nso, t, reserved=()):
    """Sửa nso tại chỗ. reserved: [(đầu, cuối)] vùng chuỗi đã dịch, không được dùng làm kho.
    -> các dòng báo cáo."""
    im = Image(nso)
    rel = im.relocs()
    rows = find_table(im, rel)
    blank_label, blank_cands = blank_strings(im, rows)
    regions = pool_regions(im, rows, rel, reserved)
    keys = plan_keys(t)
    report = ['namekbd: bảng phím 0x%x, %d chuỗi kana làm kho (%d byte)' % (
        rows[0]['at'], len(regions), sum(b - a for a, b in regions))]

    # cấp chỗ cho chuỗi mới
    want = []
    for k in keys:
        if k:
            for s in k:
                if s not in want:
                    want.append(s)
    free = [[a, b] for a, b in regions]
    where = {}
    for s in sorted(want, key=len, reverse=True):
        need = len(s) + 1
        for f in free:
            if f[1] - f[0] >= need:
                where[s] = f[0]
                f[0] += need
                break
        else:
            raise ValueError('hết chỗ trong kho chuỗi cho %r' % s)
    for a, b in regions:
        im.write(a, bytes(b - a))
    for s, a in where.items():
        im.write(a, s + b'\0')

    keyrows = [r for r in rows if r['id'] < 91]
    for r, k in zip(keyrows, keys):
        if k:
            lab, cand, kind = where[k[0]], where[k[1]], 0
        else:
            lab, cand, kind = blank_label, blank_cands, 0xffffffff
        for place, add in ((r['at'] + 8, lab), (r['at'] + 24, cand)):
            q = rel[place][0]
            im.write(q + 16, struct.pack('<q', add))
        im.write(r['at'] + 16, struct.pack('<I', kind))

    # nút
    byid = dict((r['id'], r) for r in rows)
    labels = [[im.cstr(byid[i]['label']).decode('utf-8') for i in ids] for ids in BUTTON_IDS]
    for g in labels:
        for s in g:
            if any(ord(c) > 0x7e for c in s):
                raise ValueError('nhãn nút %r chưa dịch (exe_ui.csv)' % s)
    buttons, adv = plan_buttons(t, labels)
    text = im.text()
    for x0, cell, (x, w, dx), g, a in zip((129, 341, 538), BUTTON_CELLS, buttons, labels, adv):
        if a > TEXT_BOX:
            raise ValueError('nhãn nút %r rộng %d > hộp chữ %d' % (g, a, TEXT_BOX))
        pa = find_button_x(text, x0)
        pc = find_cursor(text, cell)
        im.write(pa, struct.pack('<I', movz_x(9, x)))
        im.write(pc, struct.pack('<I', movz_w(8, w)))
        im.write(pc + 12, struct.pack('<I', mov_w(10, dx)))
        report.append('namekbd: nút %s x %d -> %d, ô vàng %d..%d (rộng %d)' % (
            '/'.join(g), x0, x, x + dx, x + dx + w, w))
    report.append('namekbd: phím ' + ' '.join(
        (k[0].decode().strip() if k else '_') for k in keys))
    return report


def verify(nso, t):
    """Đọc lại exe đã sửa: bảng phím đúng bố cục, nút đúng vị trí. -> [lỗi]."""
    bad = []
    im = Image(nso)
    rel = im.relocs()
    lo, hi = im.rodata()
    # tìm bảng qua GOT? dùng lại cách tìm: dòng có id 0..54 liền nhau với nhãn 'A'
    keys = plan_keys(t)
    want0 = keys[0]
    cand = [p - 8 for p, (q, add) in rel.items()
            if lo <= add < hi and im.cstr(add) == want0[0] and im.u32(p - 8) == 0
            and (p + 16) in rel and im.cstr(rel[p + 16][1]) == want0[1]]
    if len(cand) != 1:
        return ['không thấy bảng phím đã sửa (%d chỗ)' % len(cand)]
    e = cand[0]
    for i, k in enumerate(keys):
        at = e + 32 * i
        if im.u32(at) != i:
            bad.append('phím %d: id %d' % (i, im.u32(at)))
            continue
        lab, cnd, kind = im.cstr(rel[at + 8][1]), im.cstr(rel[at + 24][1]), im.u32(at + 16)
        if k:
            if (lab, cnd, kind) != (k[0], k[1], 0):
                bad.append('phím %d: %r %r %d' % (i, lab, cnd, kind))
        elif kind != 0xffffffff or cnd != b'':
            bad.append('ô trống %d: loại %d, ứng viên %r' % (i, kind, cnd))
    rows = []
    at = e
    while im.u32(at) != 0xffffffff and len(rows) < 80:
        rows.append(dict(id=im.u32(at), label=rel[at + 8][1]))
        at += 32
    byid = dict((r['id'], r) for r in rows)
    labels = [[im.cstr(byid[i]['label']).decode('utf-8') for i in ids] for ids in BUTTON_IDS]
    buttons, _adv = plan_buttons(t, labels)
    text = im.text()
    for cell, (x, w, dx) in zip(BUTTON_CELLS, buttons):
        try:
            find_button_x(text, x)
            find_cursor(text, cell, w, dx)
        except ValueError as ex:
            bad.append(str(ex))
    return bad
