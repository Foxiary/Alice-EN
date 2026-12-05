# -*- coding: utf-8 -*-
"""Màn nhập tên (Name Entry) của 白と黒のアリス: bàn phím A–Z a–z gõ thẳng và 3 nút Reset / Delete / OK.

Gọi từ exe_ui.py (sau khi chuỗi đã dịch được ghi vào .rodata), cho cả MG (AliceNX) và FD (AliceFDNX).

Bảng phím trong .data: 55 phím + 4 nút + dòng kết (id -1), mỗi dòng 32 byte
  +0 u32 id   +8 char* nhãn   +16 u32 loại (0 phím, -1 ô trống, 6..9 nút)   +24 char* ứng viên
Hai con trỏ là reloc R_AARCH64_RELATIVE (ô trong ảnh = 0, địa chỉ thật nằm ở addend của RELA), nên đổi
chuỗi = đổi addend. Game xếp phím theo thứ tự vào lưới 17 cột, bỏ cột 5 và 11 và các hàng lẻ, nên 55
phím = 4 hàng 15/15/15/10. Chọn phím -> ô ứng viên hiện các ký tự của chuỗi ứng viên (UTF-8) -> chọn 1
ký tự -> về lưới. Tên tối đa 5 ký tự.

Bố cục mới, giống Code:Realize (chữ hoa và chữ thường nằm sẵn trên lưới, bấm là vào tên):
  A B C D E F G H I J K L M
  N O P Q R S T U V W X Y Z
  a b c d e f g h i j k l m
  n o p q r s t u v w x y z
Ba lệnh sửa trong code (tìm bằng chuỗi lệnh gốc, cùng dạng ở MG và FD):
  GRID  hàm dựng lưới: bỏ cột 5 và 11 -> bỏ cột >= 13 (13 phím mỗi hàng, 52 chữ = 4 hàng, 3 dòng bảng
        còn lại là ô trống)
  CELL  khởi tạo màn: x ô = cột*36 + 90 -> cột*48 + 90 (13 cột trải đúng bề rộng 17 cột kana cũ, 90..666)
  KEY   bấm A trên phím: thay vì mở ô ứng viên, nhảy thẳng vào đoạn "chọn ứng viên" với ứng viên số 0
        (chuỗi ứng viên của phím = chính chữ đó): chữ vào tên, lưới dựng lại, con trỏ ở nguyên phím.
        Đủ 5 chữ thì con trỏ tự sang OK (như bản gốc). B vẫn xoá chữ cuối.
  WIDE  ô tên có 5 gạch cách 32 điểm (mỗi gạch một chữ, như kana), còn chữ Latin bước theo bề rộng riêng nên
        lệch khỏi gạch. 5 lệnh vẽ ô tên (mở màn, gõ chữ, B, Delete, Reset) chuyển qua một đoạn code mới ở cuối
        .text: chép tên sang bộ đệm trên stack, đổi ASCII ! .. ~ thành chữ toàn khổ Ｌｕｎａ (font có sẵn, cùng nét,
        canh giữa ô 32) rồi gọi hàm vẽ chữ của game. Tên lưu trong game vẫn là ASCII (thoại, save không đổi).
Chuỗi mới ghi vào chỗ các chuỗi ứng viên kana cũ (chỉ bảng này trỏ tới, kiểm bằng RELA + ADRP/ADD/ADR).
Nhãn chữ hẹp (i, l, j...) có 1 dấu cách đầu cho cân giữa ô (nhãn chỉ để vẽ, không vào tên).

Ba nút hàng dưới là ô lưới 153/154/155, chữ canh trái tại x 129 / 341 / 538 (y 625), ô vàng (con trỏ)
vẽ tại x-2, y-3, rộng 72 cố định (hằng số trong code). Sửa: x của nút giữa để khoảng trống chữ
Reset–Delete = Delete–OK, ô vàng rộng theo chữ (lề PAD mỗi bên, tối thiểu 72) và canh giữa chữ.
"""
import struct

import fontfix as F

R_RELATIVE = 0x403
KANA0 = 'あぁアァ亜'.encode('utf-8')      # đầu chuỗi ứng viên của phím あ (dòng 0)
KEYS = 55
ROWS = ('ABCDEFGHIJKLM', 'NOPQRSTUVWXYZ', 'abcdefghijklm', 'nopqrstuvwxyz')
COLS = 13                 # phím mỗi hàng (lưới gốc 15: 3 nhóm 5)
PITCH, ORIGIN_X = 48, 90  # khoảng cách cột (gốc 36) và x cột đầu
SPACE_BELOW = 16          # nhãn rộng dưới 16 điểm thì thêm 1 dấu cách đầu (dấu cách = 10 điểm)
BUTTON_Y = 625
BUTTON_CELLS = (153, 154, 155)    # Reset (và Back khi đang chọn ứng viên) / Delete / OK
BUTTON_IDS = ((92, 91), (93,), (94,))   # id dòng bảng có nhãn hiện ở ô đó
CURSOR_W, CURSOR_DX, CURSOR_DY = 72, -2, -3
BEARING = 3               # mực chữ Latin bắt đầu sau x khoảng 3 điểm (đo trên ảnh chụp game)
PAD = 7                   # lề ô vàng mỗi bên chữ
TEXT_BOX = 128            # hộp chữ của nút (init: 128x48)


def layout():
    """-> 55 x (chữ, ứng viên) hoặc None (ô trống). Ứng viên = chính chữ đó (KEY chèn ứng viên số 0)."""
    out = []
    for row in ROWS:
        assert len(row) == COLS
        out.extend((c, c) for c in row)
    out.extend([None] * (KEYS - len(out)))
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


# ---------------------------------------------------------------- gõ thẳng (code)

BCOND = (0xff000010, 0x54000000)      # b.<cond> bất kỳ
NOP = 0xd503201f
GRID = [0x331c0d6b,                   # bfi  w11, w11, #4, #4      (hàng*17)
        0x4b0b02cb,                   # sub  w11, w22, w11         (cột)
        0x12001d6b,                   # and  w11, w11, #0xff
        0x7100157f,                   # cmp  w11, #5
        0x7a4b1964,                   # ccmp w11, #11, #4, ne
        BCOND]                        # b.eq <bỏ ô>
GRID_NEW = {3: 0x7100357f,            # cmp  w11, #13
            4: NOP}                   # b.eq -> b.hs (cột >= 13 thì bỏ ô)
CELL = [0x331c0d08,                   # bfi  w8, w8, #4, #4
        0x4b0802c8,                   # sub  w8, w22, w8           (cột)
        0x910006d6,                   # add  x22, x22, #1
        0x12001d08,                   # and  w8, w8, #0xff
        0x1b187d08,                   # mul  w8, w8, w24           (cột*36)
        0x11046129,                   # add  w9, w9, #280
        0xb9053a69,                   # str  w9, [x19, #1336]      (y ô)
        0xf10266df,                   # cmp  x22, #153
        0x11016908]                   # add  w8, w8, #90           (x ô)
CELL_NEW = {3: 0x0b080508,            # add  w8, w8, w8, lsl #1    (cột*3)
            4: 0x531c6d08}            # lsl  w8, w8, #4            (cột*48)
KEY = [0x1000008b,                    # adr  x11, #16              (bảng nhảy theo loại ô)
       0x3868694c,                    # ldrb w12, [x10, x8]
       0x8b0c096b,                    # add  x11, x11, x12, lsl #2
       0xd61f0160,                    # br   x11
       0x93407d28,                    # sxtw x8, w9                <- loại 0 (phím) bắt đầu ở đây
       0x5280a809,                    # mov  w9, #1344
       0x9b094d08,                    # madd x8, x8, x9, x19       (ô)
       0xb9883109,                    # ldrsw x9, [x8, #2096]      (id phím)
       0xf94006ca,                    # ldr  x10, [x22, #8]        (con trỏ)
       0x3100053f,                    # cmn  w9, #1
       0xa9007eca,                    # stp  x10, xzr, [x22]       (lưu con trỏ, con trỏ về 0,0)
       0x29037ec9,                    # stp  w9, wzr, [x22, #24]   (chế độ = id, trang 0)
       BCOND]                         # b.eq ...
CAND = [0xb9401ec9,                   # ldr  w9, [x22, #28]        (trang)
        0x0b0a0129,                   # add  w9, w9, w10           (+ hàng)
        (0x9f00001f, 0x9000000a),     # adrp x10, ...              <- KEY nhảy vào đây, w9 = w8 = 0
        (0xffc003ff, 0xf940014a),     # ldr  x10, [x10, #GOT bảng phím]
        0x0b091129,                   # add  w9, w9, w9, lsl #4
        0x0b080121,                   # add  w1, w9, w8            (số thứ tự ứng viên)
        0x8b0b1548,                   # add  x8, x10, x11, lsl #5  (dòng bảng của phím x11)
        0xf9400d00]                   # ldr  x0, [x8, #24]         (chuỗi ứng viên)


def _ins(text):
    n = len(text) // 4
    return struct.unpack_from('<%dI' % n, text)


def find_seq(ins, pats, start=0, end=None):
    """-> địa chỉ các chỗ khớp chuỗi lệnh (int = đúng từng bit, (mask, value) = khớp theo mask)."""
    end = len(ins) - len(pats) if end is None else min(end, len(ins) - len(pats))
    hits = []
    for i in range(start, end + 1):
        for k, p in enumerate(pats):
            m, v = p if isinstance(p, tuple) else (0xffffffff, p)
            if ins[i + k] & m != v:
                break
        else:
            hits.append(i * 4)
    return hits


def _one(hits, what):
    if len(hits) != 1:
        raise ValueError('%s: %d chỗ khớp, cần 1' % (what, len(hits)))
    return hits[0]


def b_cond(pc, target, cond):
    return 0x54000000 | ((((target - pc) >> 2) & 0x7ffff) << 5) | cond


def b_cond_target(pc, w):
    off = (w >> 5) & 0x7ffff
    if off & 0x40000:
        off -= 0x80000
    return pc + off * 4


def b_imm(pc, target):
    return 0x14000000 | (((target - pc) >> 2) & 0x3ffffff)


WIDE = [0xd10243ff,                   # sub   sp, sp, #0x90
        0xa9087bfd,                   # stp   x29, x30, [sp, #0x80]
        0x910203fd,                   # add   x29, sp, #0x80
        0x910003e9,                   # mov   x9, sp               (bộ đệm 128 byte trên stack)
        0xaa0303ea,                   # mov   x10, x3              (tên ASCII)
        0x9101f3eb,                   # add   x11, sp, #0x7c       (giới hạn: còn chỗ 3 byte + NUL)
        0x3840154c,                   # 1: ldrb w12, [x10], #1
        0x3400024c,                   #    cbz  w12, 3f
        0xeb0b013f,                   #    cmp  x9, x11
        0x54000202,                   #    b.hs 3f
        0x5100858d,                   #    sub  w13, w12, #0x21
        0x710175bf,                   #    cmp  w13, #0x5d
        0x54000168,                   #    b.hi 2f              (không phải ! .. ~: chép nguyên)
        0x52801dee,                   #    mov  w14, #0xef
        0x3800152e,                   #    strb w14, [x9], #1
        0x5100818d,                   #    sub  w13, w12, #0x20 (U+FF00 + v)
        0x53067dae,                   #    lsr  w14, w13, #6
        0x1102f1ce,                   #    add  w14, w14, #0xbc
        0x3800152e,                   #    strb w14, [x9], #1
        0x120015ae,                   #    and  w14, w13, #0x3f
        0x321901ce,                   #    orr  w14, w14, #0x80
        0x3800152e,                   #    strb w14, [x9], #1
        0x17fffff0,                   #    b    1b
        0x3800152c,                   # 2: strb w12, [x9], #1
        0x17ffffee,                   #    b    1b
        0x3900013f,                   # 3: strb wzr, [x9]
        0x910003e3,                   #    mov  x3, sp
        None,                         #    bl   <hàm vẽ chữ của game>
        0xa9487bfd,                   #    ldp  x29, x30, [sp, #0x80]
        0x910243ff,                   #    add  sp, sp, #0x90
        0xd65f03c0]                   #    ret
WIDE_BL = WIDE.index(None)
MOV_X3_X20 = 0xaa1403e3
NAME_INIT = [0x52880f08,              # mov  w8, #0x4078
             0x72a00068,              # movk w8, #3, lsl #16     (bộ đệm tên +0x34078)
             0x8b080323,              # add  x3, x25, x8
             0xaa1403e0,              # mov  x0, x20             (ô tên)
             0x2a1f03e1,              # mov  w1, wzr
             0x2a1f03e2]              # mov  w2, wzr             ; bl <hàm vẽ chữ>


def bl_word(pc, target):
    return 0x94000000 | (((target - pc) >> 2) & 0x3ffffff)


def branch_target(pc, w):
    off = w & 0x3ffffff
    if off & 0x2000000:
        off -= 0x4000000
    return pc + off * 4


def name_draw_sites(ins, cand, key):
    """-> (hàm vẽ chữ, [5 lệnh bl vẽ ô tên]). Hàm vẽ chữ = bl ngay sau đoạn chọn ứng viên (cand + 0xa8)."""
    at = cand + 0xa8
    if ins[at // 4] >> 26 != 0x25 or ins[at // 4 - 1] != MOV_X3_X20:
        raise ValueError('vẽ ô tên: không thấy bl hàm vẽ chữ sau đoạn chọn ứng viên (0x%x)' % at)
    fn = branch_target(at, ins[at // 4])
    lo, hi = max(0, key - 0x400) // 4, min(len(ins), (key + 0x1800) // 4)
    sites = []
    for i in range(lo, hi):
        w = ins[i]
        if w >> 26 != 0x25 or branch_target(i * 4, w) != fn:
            continue
        if ins[i - 1] == MOV_X3_X20 or list(ins[i - len(NAME_INIT):i]) == NAME_INIT:
            sites.append(i * 4)
    if len(sites) != 5:
        raise ValueError('vẽ ô tên: %d lệnh, cần 5 (mở màn, gõ, B, Delete, Reset)' % len(sites))
    return fn, sites


def wide_place(ins, n):
    """Chỗ trống cuối .text cho n lệnh: sau lệnh khác 0 cuối cùng (đoạn của fontfix), cách 16 byte."""
    last = max(i for i, w in enumerate(ins) if w)
    a = ((last + 1) * 4 + 15) // 16 * 4 * 4 + 16
    if a // 4 + n > len(ins) or any(ins[a // 4:a // 4 + n]):
        raise ValueError('không còn chỗ trống cuối .text cho %d lệnh' % n)
    return a


def direct_plan(im):
    """Tìm 3 chỗ trong code gốc -> {địa chỉ: lệnh mới}."""
    text = im.text()
    ins = _ins(text)
    out = {}
    g = _one(find_seq(ins, GRID), 'lưới phím (bỏ cột 5/11)')
    for k, w in GRID_NEW.items():
        out[g + 4 * k] = w
    out[g + 20] = (ins[g // 4 + 5] & ~0xf) | 0x2              # b.eq -> b.hs, cùng đích
    c = _one(find_seq(ins, CELL), 'vị trí ô (cột*36 + 90)')
    for k, w in CELL_NEW.items():
        out[c + 4 * k] = w
    k0 = _one(find_seq(ins, KEY), 'bấm phím (mở ô ứng viên)')
    a = k0 + 16
    # bảng nhảy (adrp + add ngay trước adr): loại 0 phải tới đúng a
    adrp, add = ins[k0 // 4 - 2], ins[k0 // 4 - 1]
    if adrp & 0x9f000000 != 0x90000000 or add & 0xff800000 != 0x91000000:
        raise ValueError('bấm phím: không thấy adrp/add của bảng nhảy')
    imm = ((adrp >> 29) & 3) | (((adrp >> 5) & 0x7ffff) << 2)
    if imm & (1 << 20):
        imm -= 1 << 21
    jt = ((k0 - 8) & ~0xfff) + (imm << 12) + ((add >> 10) & 0xfff)
    if im.img[jt] != 0:
        raise ValueError('bấm phím: bảng nhảy loại 0 không trỏ tới 0x%x' % a)
    cand = _one(find_seq(ins, CAND, a // 4, a // 4 + 64), 'chọn ứng viên')
    old_eq = b_cond_target(a + 32, ins[a // 4 + 8])
    new = [0x93407d28,                # sxtw  x8, w9
           0x5280a809,                # mov   w9, #1344
           0x9b094d08,                # madd  x8, x8, x9, x19
           0xb988310b,                # ldrsw x11, [x8, #2096]   (id phím -> x11, như chế độ ứng viên)
           0xf94006ca,                # ldr   x10, [x22, #8]
           0x3100057f,                # cmn   w11, #1
           None,                      # b.eq  <đích cũ>
           0xf90002ca,                # str   x10, [x22]         (lưu con trỏ: dựng lưới xong trả về đây)
           0x2a1f03e9,                # mov   w9, wzr            (trang + hàng = 0)
           0x2a1f03e8,                # mov   w8, wzr            (cột = 0 -> ứng viên số 0)
           None]                      # b     <chọn ứng viên + 8>
    new[6] = b_cond(a + 24, old_eq, 0)
    new[10] = b_imm(a + 40, cand + 8)
    for k, w in enumerate(new):
        out[a + 4 * k] = w
    # WIDE: ô tên vẽ chữ toàn khổ
    fn, sites = name_draw_sites(ins, cand, a)
    wa = wide_place(ins, len(WIDE))
    for k, w in enumerate(WIDE):
        out[wa + 4 * k] = bl_word(wa + 4 * k, fn) if w is None else w
    for site in sites:
        out[site] = bl_word(site, wa)
    return out, dict(grid=g, cell=c, key=a, cand=cand, wide=wa, draw=fn, sites=sites)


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
    patch, at = direct_plan(im)
    for a, w in sorted(patch.items()):
        im.write(a, struct.pack('<I', w))
    report.append('namekbd: gõ thẳng: lưới 0x%x (13 cột), ô 0x%x (cột*%d + %d), phím 0x%x -> chọn ứng viên 0x%x' % (
        at['grid'], at['cell'], PITCH, ORIGIN_X, at['key'], at['cand']))
    report.append('namekbd: ô tên chữ toàn khổ: đoạn 0x%x (%d lệnh) -> hàm vẽ chữ 0x%x, 5 lệnh vẽ ô tên %s' % (
        at['wide'], len(WIDE), at['draw'], ' '.join('0x%x' % x for x in at['sites'])))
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
    ins = _ins(text)
    grid = [GRID_NEW.get(k, p) for k, p in enumerate(GRID)]
    grid[5] = (0xff00001f, 0x54000002)                       # b.hs
    cell = [CELL_NEW.get(k, p) for k, p in enumerate(CELL)]
    key = KEY[:4] + [0x93407d28, 0x5280a809, 0x9b094d08, 0xb988310b, 0xf94006ca, 0x3100057f,
                     (0xff00001f, 0x54000000), 0xf90002ca, 0x2a1f03e9, 0x2a1f03e8, (0xfc000000, 0x14000000)]
    for what, pats in (('lưới 13 cột', grid), ('vị trí ô cột*48', cell), ('bấm phím gõ thẳng', key)):
        hits = find_seq(ins, pats)
        if len(hits) != 1:
            bad.append('code %s: %d chỗ khớp, cần 1' % (what, len(hits)))
        elif what == 'bấm phím gõ thẳng':
            a = hits[0] + 16
            off = ins[a // 4 + 10] & 0x3ffffff
            if off & 0x2000000:
                off -= 0x4000000
            tgt = a + 40 + off * 4
            if find_seq(ins, CAND, (tgt - 8) // 4, (tgt - 8) // 4) != [tgt - 8]:
                bad.append('code bấm phím: lệnh b không nhảy tới đoạn chọn ứng viên')
    wide = [(0xfc000000, 0x94000000) if w is None else w for w in WIDE]
    hits = find_seq(ins, wide)
    if len(hits) != 1:
        bad.append('code ô tên toàn khổ: %d chỗ khớp, cần 1' % len(hits))
    else:
        wa = hits[0]
        callers = [i * 4 for i, w in enumerate(ins) if w >> 26 == 0x25 and branch_target(i * 4, w) == wa]
        if len(callers) != 5:
            bad.append('code ô tên toàn khổ: %d lệnh bl gọi đoạn này, cần 5' % len(callers))
        for c in callers:
            if not (ins[c // 4 - 1] == MOV_X3_X20 or list(ins[c // 4 - len(NAME_INIT):c // 4]) == NAME_INIT):
                bad.append('code ô tên toàn khổ: lệnh gọi 0x%x không phải chỗ vẽ ô tên' % c)
    return bad
