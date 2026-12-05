# -*- coding: utf-8 -*-
"""Ảnh giao diện tiếng Anh cho 白と黒のアリス (Switch): nút bấm, nhãn Option, hồ sơ Status, màn Caution...

Chữ trên nút (Ⓐ決定, Ⓑ戻る...), nhãn màn Option, dòng hướng dẫn Album, hồ sơ nhân vật ở màn Status,
màn Caution, trang hướng dẫn phím và dòng bản quyền là ẢNH (texture BNTX nén gzip trong romfs),
không nằm trong script hay sheet. Tool này đọc ảnh gốc, xoá chữ Nhật (nội suy nền), vẽ chữ Anh
(Times New Roman Bold, giống chữ "On/Off" có sẵn trong ảnh) rồi ghi lại đúng định dạng cũ.

Ảnh gốc (lấy từ NSP / Eden "Dump RomFS", ĐÚNG chương trình):
  source/ui/MG/romfs/{menu,sys,manual}/*.bntx.gz        chương trình 0100a460141b8001 (白と黒のアリス)
  source/ui/FD/romfs/{menu,sys,manual}/*.bntx.gz        chương trình 0100a460141b8002 (Twilight line)
  source/ui/LAUNCHER/romfs/menu/caution.bntx.gz          chương trình 0100a460141b8000 (màn chọn game)
Chữ tiếng Anh: ui_text.csv (cột file,item,jp,en,note). Sửa cột en rồi chạy lại. Dòng có file "FD:<tên>"
chỉ dùng cho ảnh FD cùng tên (chữ khác MG); không có thì FD dùng dòng chung.

Dùng
  python ui_tex.py                 # ghi dist/UI/{MG,FD,LAUNCHER}/romfs/... + logs/ui_preview/*.png
  python ui_tex.py --check         # đọc lại dist/UI: đúng kích thước/định dạng, header y hệt ảnh gốc
  python ui_tex.py --dump DIR      # xuất mọi ảnh gốc ra PNG để xem
Chép dist/UI/MG/romfs/* vào romfs của mod ...8001 (cùng chỗ với script/, font.fnt), dist/UI/FD/romfs/* vào ...8002,
dist/UI/LAUNCHER/romfs/* vào contents/0100a460141b8000/romfs (chỉ romfs, KHÔNG chép exe vào 8000).

Định dạng: BNTX một ảnh, R8G8B8A8_UNORM (0x0b01), tile mode 0 = block linear của Tegra X1
(GOB 64 byte x 8 hàng, block cao 2^(textureLayout & 7) GOB). Tool chỉ thay vùng dữ liệu điểm ảnh,
mọi byte header giữ nguyên.
Cần Pillow và numpy (pip install pillow numpy).
"""
import argparse, csv, gzip, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'source', 'ui')
OUT = os.path.join(HERE, 'dist', 'UI')
PREVIEW = os.path.join(HERE, 'logs', 'ui_preview')
TEXT_CSV = os.path.join(HERE, 'ui_text.csv')
PROG = 'MG'           # chương trình của ảnh đang làm (cmd_build đặt)

FONT_BOLD = ('C:/Windows/Fonts/timesbd.ttf',
             '/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf',
             '/Library/Fonts/Times New Roman Bold.ttf')
FONT_REG = ('C:/Windows/Fonts/times.ttf',
            '/System/Library/Fonts/Supplemental/Times New Roman.ttf',
            '/Library/Fonts/Times New Roman.ttf')


def say(*a):
    print(*a, flush=True)


try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:
    raise SystemExit('Cần Pillow và numpy: pip install pillow numpy')


def font_path(cands):
    for p in cands:
        if os.path.isfile(p):
            return p
    raise SystemExit('Không thấy font Times New Roman (%s)' % ', '.join(cands))


# ================================================================ BNTX
class Bntx(object):
    """Một ảnh RGBA8 block-linear trong file .bntx(.gz)."""

    def __init__(self, path):
        raw = open(path, 'rb').read()
        self.gz = raw[:2] == b'\x1f\x8b'
        self.d = bytearray(gzip.decompress(raw) if self.gz else raw)
        d = self.d
        if d[:4] != b'BNTX' or d.count(b'BRTI') != 1:
            raise SystemExit('%s: không phải BNTX một ảnh' % path)
        i = d.find(b'BRTI')
        self.tile = struct.unpack_from('<H', d, i + 0x12)[0]
        self.mips = struct.unpack_from('<H', d, i + 0x16)[0]
        self.fmt = struct.unpack_from('<I', d, i + 0x1c)[0]
        self.w, self.h = struct.unpack_from('<II', d, i + 0x24)
        self.bh = 1 << (struct.unpack_from('<I', d, i + 0x34)[0] & 7)
        self.size = struct.unpack_from('<I', d, i + 0x50)[0]
        ptrs = struct.unpack_from('<Q', d, i + 0x70)[0]
        self.off = struct.unpack_from('<Q', d, ptrs)[0]
        if self.fmt != 0x0b01 or self.tile != 0 or self.mips != 1:
            raise SystemExit('%s: định dạng 0x%x tile %d mip %d chưa hỗ trợ' % (path, self.fmt, self.tile, self.mips))
        self._idx = None

    def index(self):
        if self._idx is None:
            wb = self.w * 4
            ys, xs = np.mgrid[0:self.h, 0:wb]
            gobs_x = (wb + 63) // 64
            bh = 8 * self.bh
            base = ((ys // bh) * gobs_x + xs // 64) * 512 * self.bh + ((ys % bh) // 8) * 512
            xg, yg = xs % 64, ys % 8
            off = ((xg // 32) << 8) | ((yg // 2) << 6) | (((xg % 32) // 16) << 5) | ((yg % 2) << 4) | (xg % 16)
            self._idx = (base + off).astype(np.int64)
            if self._idx.max() >= self.size:
                raise SystemExit('BNTX: ảnh %dx%d không vừa vùng dữ liệu %d' % (self.w, self.h, self.size))
        return self._idx

    def image(self):
        buf = np.frombuffer(bytes(self.d[self.off:self.off + self.size]), np.uint8)
        return Image.frombytes('RGBA', (self.w, self.h), buf[self.index()].tobytes())

    def put(self, im):
        if im.size != (self.w, self.h):
            raise SystemExit('ảnh mới %s khác kích thước %dx%d' % (im.size, self.w, self.h))
        lin = np.frombuffer(im.convert('RGBA').tobytes(), np.uint8).reshape(self.h, self.w * 4)
        buf = np.frombuffer(bytes(self.d[self.off:self.off + self.size]), np.uint8).copy()
        buf[self.index()] = lin
        self.d[self.off:self.off + self.size] = buf.tobytes()

    def data(self):
        return gzip.compress(bytes(self.d), 9, mtime=0) if self.gz else bytes(self.d)


# ================================================================ helpers
def arr(im):
    return np.asarray(im.convert('RGBA')).astype(np.int32)


def to_im(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def blobs(flags, gap=2):
    """[(start, end)] runs of True, joined over gaps shorter than gap."""
    out, s, z, e = [], None, 0, 0
    for x, v in enumerate(flags):
        if v:
            if s is None:
                s = x
            z, e = 0, x
        elif s is not None:
            z += 1
            if z >= gap:
                out.append((s, e))
                s = None
    if s is not None:
        out.append((s, e))
    return out


def contrast(rgb, dark_text, k=9):
    """(how far each pixel stands out as text, background with the text closed away).
    Dark text on light: closing (max then min) removes strokes thinner than k; light text: opening."""
    im = to_im(rgb)
    if dark_text:
        clo = im.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))
        diff = arr(clo)[..., :3] - rgb
    else:
        clo = im.filter(ImageFilter.MinFilter(k)).filter(ImageFilter.MaxFilter(k))
        diff = rgb - arr(clo)[..., :3]
    return np.clip(diff, 0, None).max(2), arr(clo.filter(ImageFilter.GaussianBlur(1.5)))[..., :3]


def _blur(x, sigma):
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / float(sigma)) ** 2)
    k /= k.sum()
    pad = [(r, r), (r, r)] + [(0, 0)] * (x.ndim - 2)
    y = np.pad(x, pad, mode='edge')
    y = np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), 0, y)
    return np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), 1, y)


def inpaint(rgb, mask, sigma=4.0):
    """Fill mask from the pixels around it (normalised Gaussian), wider each pass until all is filled."""
    out = rgb.astype(float).copy()
    left = mask.copy()
    while left.any():
        w = (~left).astype(float)
        num = _blur(out * w[..., None], sigma)
        den = _blur(w, sigma)
        ok = left & (den > 0.05)
        out[ok] = num[ok] / den[ok][:, None]
        left &= ~ok
        sigma *= 1.6
    return out


def grow(mask, px):
    if px <= 0:
        return mask
    return np.asarray(to_im(mask.astype(np.int32) * 255).convert('L').filter(ImageFilter.MaxFilter(2 * px + 1))) > 0


def text_img(text, path, size, color, condense=1.0):
    """Text drawn tight: (RGBA image, x of the ink start, y of the cap-height centre)."""
    f = ImageFont.truetype(path, size)
    l, t, r, b = f.getbbox(text)
    pad = 4
    im = Image.new('RGBA', (r - l + 2 * pad, size * 2 + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad - l, pad + size // 2), text, font=f, fill=color)
    hb = f.getbbox('H')
    cy = pad + size // 2 + (hb[1] + hb[3]) / 2.0
    if condense < 1.0:
        im = im.resize((max(1, int(round(im.width * condense))), im.height), Image.LANCZOS)
    return im, pad * condense, cy


def text_width(text, path, size):
    l, t, r, b = ImageFont.truetype(path, size).getbbox(text)
    return r - l


def fit(text, path, size, width, min_size):
    """Largest size <= size whose ink fits width; below min_size the text is condensed instead."""
    s = size
    while s > min_size and text_width(text, path, s) > width:
        s -= 1
    w = text_width(text, path, s)
    return s, (min(1.0, float(width) / w) if w else 1.0)


def place(dst, text, path, size, color, x=None, cx=None, cy=0, width=None, min_size=14, shadow=None):
    """Draw text on dst (RGBA Image): left at x or centred on cx, cap-height centre on cy."""
    s, cond = fit(text, path, size, width, min_size) if width else (size, 1.0)
    im, ink_x, ccy = text_img(text, path, s, color, cond)
    left = x if x is not None else cx - (im.width - 2 * ink_x) / 2.0
    pos = (int(round(left - ink_x)), int(round(cy - ccy)))
    if shadow:
        sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
        a = np.asarray(im)[..., 3]
        rad, col = shadow
        sa = to_im(np.dstack([np.full(a.shape, c) for c in col[:3]] + [a])).filter(ImageFilter.MaxFilter(2 * rad + 1)).filter(ImageFilter.GaussianBlur(rad))
        sa = np.asarray(sa).astype(np.int32)
        sa[..., 3] = (sa[..., 3] * (col[3] / 255.0)).astype(np.int32)
        sh = to_im(sa)
        dst.alpha_composite(sh, pos)
    dst.alpha_composite(im, pos)
    return im.width - 2 * ink_x


def wrap(text, path, size, width):
    lines = []
    for para in text.split('\n'):
        cur = ''
        for word in para.split(' '):
            t = (cur + ' ' + word).strip()
            if cur and text_width(t, path, size) > width:
                lines.append(cur)
                cur = word
            else:
                cur = t
        lines.append(cur)
    return lines


def ink_color(rgb, sel):
    return tuple(int(v) for v in np.median(rgb[sel], 0))


# ================================================================ texts
class Texts(object):
    def __init__(self, path):
        if not os.path.isfile(path):
            raise SystemExit('Thiếu %s' % path)
        self.rows = {}
        with open(path, encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                key = (r['file'].strip(), r['item'].strip())
                self.rows[key] = r['en'].replace('\\n', '\n')
        self.used = set()

    def get(self, file, item):
        key = (file, item)
        if ('%s:%s' % (PROG, file), item) in self.rows:
            key = ('%s:%s' % (PROG, file), item)
        if key not in self.rows or not self.rows[key].strip():
            raise SystemExit('ui_text.csv thiếu dòng %s / %s' % key)
        self.used.add(key)
        return self.rows[key]


# ================================================================ recipes
BANDS4 = ((4, 47), (58, 101), (111, 154), (164, 208))      # 4 trạng thái của nút 170x214
ICON_W, ICON_GAP = 26, 4


def r_button(im, T, file, icon=True):
    """Nút giấy 4 trạng thái: [biểu tượng Ⓐ/Ⓑ...] + chữ. Cả cụm đặt lại sát nhau, căn giữa chỗ cụm cũ,
    tâm chữ hoa thẳng tâm biểu tượng."""
    label = T.get(file, 'label')
    a = arr(im)
    out = im.copy()
    for k, (y0, y1) in enumerate(BANDS4):
        sub = a[y0:y1]
        h = y1 - y0
        cols = np.where(sub[h // 2, :, 3] == 255)[0]
        pl, pr = cols.min(), cols.max()
        d, bg = contrast(sub[..., :3], k != 2)
        area = np.zeros(d.shape, bool)
        area[5:h - 5, pl + 8:pr - 10] = True
        m = (d > 22) & area
        bl = [q for q in blobs(m.sum(0) > 0) if q[1] - q[0] > 3]
        gx0, gx1 = bl[0][0], bl[-1][1]
        strong = m & (d > d[m].max() * 0.6)
        col = ink_color(sub[..., :3], strong)
        dmax = np.percentile(d[strong], 90)
        icon_im = None
        if icon:
            ix0, ix1 = gx0, gx0 + ICON_W - 1
            iy = np.where(m[:, ix0:ix1 + 1].any(1))[0]
            iy0, iy1 = iy.min(), iy.max()
            cy = (iy0 + iy1) / 2.0
            ia = np.clip(d[iy0 - 1:iy1 + 2, ix0 - 1:ix1 + 2] / dmax, 0, 1)
            ic = np.zeros(ia.shape + (4,), np.int32)
            ic[..., :3] = col
            ic[..., 3] = (ia * 255).astype(np.int32)
            icon_im = to_im(ic)
        else:
            ys = np.where(m.any(1))[0]
            cy = (ys.min() + ys.max()) / 2.0
        mm = grow(m, 2) & area
        fixed = sub.copy()
        fixed[..., :3] = np.where(mm[..., None], bg, sub[..., :3])
        band = to_im(fixed)
        lim0, lim1 = pl + 10, pr - 14
        iw = icon_im.width - 2 + ICON_GAP if icon_im else 0
        s, cond = fit(label, FONT_B, 30, lim1 - lim0 - iw, 18)
        tw = text_width(label, FONT_B, s) * cond
        gw = iw + tw
        x = int(round((gx0 + gx1) / 2.0 - gw / 2.0))
        x = max(lim0, min(x, int(lim1 - gw)))
        if icon_im:
            band.alpha_composite(icon_im, (x - 1, iy0 - 1))
        place(band, label, FONT_B, s, col + (255,), x=x + iw, cy=cy, width=lim1 - lim0 - iw, min_size=18)
        out.paste(band, (0, y0))
    return out


# nhãn Option: mỗi dòng có bản đậm + bản mờ (2 dải liền nhau). 'keep' = giữ chữ gốc.
# BGM, SE vẽ lại cùng cỡ với các nhãn mới (chữ gốc to hơn cỡ vừa dải Nhật).
OPT_ROWS = {
    'opt_label1': ['label'] * 5,
    'opt_label2': ['label', 'label', 'label', 'label', 'label'],
    'opt_label3': ['label'] * 8,
    'opt_label4': ['label'] * 7,
    ('FD', 'opt_label3'): ['label'] * 7,      # FD: Voice 1 = 音声音量 + 6 nhân vật
    ('FD', 'opt_label4'): ['label'] * 4,      # FD: Voice 2 = カルミア / ステラ / 琉唯 / その他
    ('FD', 'opt_label5'): ['label'] * 7,      # FD: Key (= opt_label4 của MG)
}
OPT_SLIDER = (445, 896)                     # thanh trượt
OPT_ENDS = ((400, 440), (902, 942))         # 小/大, 遅/速, 薄/濃 ở hai đầu thanh trượt
OPT_CHOICE_X = 500     # hai chữ chọn bên phải dòng không có thanh trượt: 既読/強制 (opt_label2 dòng 4) và On/Off
                       # (có sẵn trong ảnh gốc, cỡ và nét khác) - vẽ lại cả hai cặp cùng cỡ, cùng nét với nhãn
OPT_SIZE = 30         # cỡ lớn nhất mà chữ cao + đuôi chữ (26 px) vừa dải Nhật thấp nhất (27 px); cả 4 tab cùng cỡ


def opt_metrics(size):
    """(top of ascenders, bottom of descenders, cap-height centre), y from the text origin."""
    f = ImageFont.truetype(FONT_B, size)
    hb = f.getbbox('H')
    return f.getbbox('Hdklf')[1], f.getbbox('gjpqy')[3], (hb[1] + hb[3]) / 2.0


def r_opt_label(im, T, file):
    """Game cắt mỗi dải theo đúng khung của chữ Nhật cũ: chữ Anh (cả đuôi g/y/p) phải nằm trong các hàng
    chữ Nhật đã chiếm, nếu không đuôi chữ của dải đậm hiện thành vạch lạ ở đầu dải mờ bên dưới."""
    a = arr(im)
    bands = blobs(a[..., 3].max(1) > 40, gap=3)
    ext = blobs(a[..., 3].max(1) > 0, gap=1)          # mọi hàng có nét chữ Nhật (kể cả viền mờ)
    rows = OPT_ROWS.get((PROG, file)) or OPT_ROWS[file]
    if len(bands) != 2 * len(rows) or len(ext) != len(bands):
        raise SystemExit('%s: %d dải chữ (%d theo alpha>0), mong %d' % (file, len(bands), len(ext), 2 * len(rows)))
    # một cỡ chữ cho cả ảnh: từ đỉnh chữ cao tới đáy đuôi chữ vừa dải Nhật thấp nhất
    room = min(e[1] - e[0] + 1 for i, e in enumerate(ext) if rows[i // 2] == 'label')
    size = OPT_SIZE
    while size > 24 and opt_metrics(size)[1] - opt_metrics(size)[0] > room:
        size -= 1
    top, bot, cap = opt_metrics(size)
    wide = im.width > 900
    out = a.copy()
    layer = Image.new('RGBA', im.size, (0, 0, 0, 0))
    for i, ((y0, y1), (e0, e1)) in enumerate(zip(bands, ext)):
        r = i // 2
        sub = a[y0:y1 + 1]
        amax = int(sub[..., 3].max())
        col = ink_color(sub[..., :3], sub[..., 3] >= amax * 0.9) + (amax,)
        cy = e0 + ((e1 - e0 + 1) - (bot - top)) / 2.0 + cap - top
        ys = slice(e0, e1 + 1)
        bl = Image.new('RGBA', im.size, (0, 0, 0, 0))
        # có thanh trượt = có chữ 小/遅/薄 ở đầu trái (dòng On/Off thì trống chỗ đó)
        slider = wide and (sub[..., 3][:, OPT_ENDS[0][0]:OPT_ENDS[0][1]] > 40).any()
        if rows[r] == 'label':
            right = (OPT_ENDS[0][0] - 8) if slider else (530 if wide else im.width - 6)
            out[ys, 0:right + 4, 3] = 0
            place(bl, T.get(file, 'row%d' % (r + 1)), FONT_B, size, col, x=21, cy=cy, width=right - 21, min_size=22)
        if slider:
            for (x0, x1), it in zip(OPT_ENDS, ('min', 'max')):
                out[ys, x0:x1, 3] = 0
                place(bl, T.get('opt_label', it), FONT_B, size, col, cx=(x0 + x1) / 2.0, cy=cy)
        if wide and not slider:
            words = [c for c in blobs(sub[..., 3].max(0) > 0, gap=12) if c[0] >= OPT_CHOICE_X]
            keys = ((file, 'read'), (file, 'all')) if (file == 'opt_label2' and r == 3) else (('opt_label', 'on'), ('opt_label', 'off'))
            if len(words) != 2:
                raise SystemExit('%s dải %d: %d chữ chọn, mong 2' % (file, i, len(words)))
            for (x0, x1), k in zip(words, keys):
                out[ys, x0 - 2:x1 + 3, 3] = 0
                place(bl, T.get(*k), FONT_B, size, col, cx=(x0 + x1) / 2.0, cy=cy, width=x1 - x0 + 60)
        b = arr(bl)
        b[:e0, :, 3] = 0                                # chặn cứng: không điểm nào ra ngoài hàng của dải
        b[e1 + 1:, :, 3] = 0
        layer.alpha_composite(to_im(b))
    res = to_im(out)
    res.alpha_composite(layer)
    return res


def paste_mark(dst, src_a, box, d, dmax, at):
    """Copy a mark (icon) of the source picture to (x, y) of dst, alpha from its contrast, grown 2 px for the outline."""
    x0, y0, x1, y1 = box
    al = np.clip(d[y0:y1, x0:x1] / float(dmax), 0, 1)
    al = np.maximum(al, np.asarray(to_im(al * 255).convert('L').filter(ImageFilter.MaxFilter(5))) / 255.0 * 0.9)
    blk = src_a[y0:y1, x0:x1].copy()
    blk[..., 3] = (al * blk[..., 3]).astype(np.int32)
    dst.alpha_composite(to_im(blk), (int(round(at[0])), int(round(at[1]))))


ALBUM_LINES = ((40, 64), (66, 91), (93, 118))    # ba dòng của album_bar (744x128)
# cột của biểu tượng nút (phần sáng): Ⓛ / Ⓡ / [L][R] Ⓐ Ⓑ Ⓧ
ALBUM_ICONS = (((57, 80),), ((58, 81),), ((58, 111), (254, 279), (422, 446), (540, 565)))
ALBUM_BAND = (34, 121, 55, 711)     # lòng dải tối (hàng, cột); hai mép răng cưa x<55, x>711
ALBUM_PERIOD = 28                   # hoa văn ô thoi mờ ở hai đầu dải lặp mỗi 28 px (dọc và ngang)


def album_text_mask(a, px=3):
    """Chữ trắng + bóng đen của chữ: trắng (lum > 180; hoa văn sáng nhất ~121) hoặc đậm hơn nền/hoa văn (alpha > 203; hoa văn tối đa 201)."""
    yb0, yb1, xb0, xb1 = ALBUM_BAND
    lum = a[..., :3].mean(2)
    m = np.zeros(lum.shape, bool)
    m[yb0:yb1 + 1, xb0:xb1 + 1] = True
    return grow(m & (((lum > 180) & (a[..., 3] > 150)) | (a[..., 3] > 203)), px) & m


def r_album_bar(im, T, file):
    """Thanh hướng dẫn xem CG: chữ trắng viền tối trên dải tối có hoa văn ô thoi mờ.
    Chỗ chữ vá bằng điểm ảnh cùng cột cách 28 px (hoa văn chỉ nhạt dần theo chiều ngang),
    biểu tượng nút chép riêng phần nét của nó sang chỗ mới."""
    a = arr(im)
    yb0, yb1, xb0, xb1 = ALBUM_BAND
    P = ALBUM_PERIOD
    m = album_text_mask(a)
    mi = album_text_mask(a, 1)          # nét biểu tượng: nở ít để không dính bóng chữ Nhật kế bên
    out = a.copy()
    # cùng cột trước (đúng tuyệt đối), rồi lệch ngang ít nhất có thể
    tries = sorted(((dy * P, dx * P) for dy in range(-3, 4) for dx in range(-6, 7) if dy or dx),
                   key=lambda t: (abs(t[1]), abs(t[0])))
    left = m.copy()
    for dy, dx in tries:
        ys, xs = np.where(left)
        sy, sx = ys + dy, xs + dx
        ok = (sy >= yb0) & (sy <= yb1) & (sx >= 0) & (sx < a.shape[1])
        ok[ok] &= ~m[sy[ok], sx[ok]]
        out[ys[ok], xs[ok]] = a[sy[ok], sx[ok]]
        left[ys[ok], xs[ok]] = False
    if left.any():
        raise SystemExit('album_bar: %d điểm không vá được' % left.sum())
    col = (250, 250, 250, 255)
    shadow = (1, (0, 0, 0, 230))
    size = 22
    lay = Image.new('RGBA', im.size, (0, 0, 0, 0))
    for li, ((y0, y1), icons) in enumerate(zip(ALBUM_LINES, ALBUM_ICONS)):
        cy = (y0 + y1) / 2.0 + 1
        parts = T.get(file, 'line%d' % (li + 1)).split('|')
        if len(parts) != len(icons):
            raise SystemExit('album_bar line%d: %d phần, cần %d' % (li + 1, len(parts), len(icons)))
        x = icons[0][0]
        for (ix0, ix1), text in zip(icons, parts):
            w = ix1 - ix0 + 4
            src = (slice(y0 - 1, y1 + 2), slice(ix0 - 2, ix0 - 2 + w))
            dst = (slice(y0 - 1, y1 + 2), slice(x - 2, x - 2 + w))
            sel = mi[src]
            out[dst][sel] = a[src][sel]
            x += ix1 - ix0 + 2
            x = int(round(x + place(lay, text, FONT_B, size, col, x=x, cy=cy, shadow=shadow) + 18))
        if x - 18 > xb1 - 4:
            raise SystemExit('album_bar line%d: chữ tràn dải (%d > %d)' % (li + 1, x - 18, xb1 - 4))
    res = to_im(out)
    res.alpha_composite(lay)
    return res


STATE_AREA = (95, 385, 666, 605)


def r_state(im, T, file):
    a = arr(im)
    x0, y0, x1, y1 = STATE_AREA
    sub = a[y0:y1, x0:x1]
    d, bg = contrast(sub[..., :3], True, k=11)
    m = d > 45
    lines = [q for q in blobs(m.any(1), 4) if q[1] - q[0] > 12]
    cols = np.where(m.any(0))[0]
    tx0, tx1 = cols.min(), cols.max()
    col = ink_color(sub[..., :3], m & (d > np.percentile(d[m], 70)))
    mm = grow(m, 4)                     # lấp cả khe giữa các nét (chữ đặc như 意), không thì vá ra đốm xám
    fixed = sub.copy()
    fixed[..., :3] = np.clip(inpaint(sub[..., :3], mm, 3.0), 0, 255)
    out = im.copy()
    out.paste(to_im(fixed), (x0, y0))
    text = T.get(file, 'text')
    pitch = (lines[-1][0] + lines[-1][1] - lines[0][0] - lines[0][1]) / 2.0 / max(1, len(lines) - 1)
    width = 655 - (x0 + tx0)
    size = 25
    while True:
        ls = wrap(text, FONT_B, size, width)
        if len(ls) <= len(lines) or size <= 19:
            break
        size -= 1
    if len(ls) > len(lines) + 1:
        raise SystemExit('%s: hồ sơ quá dài (%d dòng)' % (file, len(ls)))
    cy0 = (lines[0][0] + lines[0][1]) / 2.0 + y0
    for i, line in enumerate(ls):
        place(out, line, FONT_B, size, col + (255,), x=x0 + tx0, cy=cy0 + i * pitch, width=width)
    return out


CAUTION_AREA = (90, 120, 1190, 560)


def r_caution(im, T, file):
    """Màn Caution: tiêu đề + đoạn văn chữ trắng có bóng tối, nền ô cờ."""
    a = arr(im)
    x0, y0, x1, y1 = CAUTION_AREA
    sub = a[y0:y1, x0:x1]
    d, bg = contrast(sub[..., :3], False, k=11)
    m = d > 50
    lines = [q for q in blobs(m.any(1), 6) if q[1] - q[0] > 10]
    mm = grow(m, 4)                     # cả bóng tối lệch 2 px của chữ
    fixed = sub.copy()
    fixed[..., :3] = np.clip(inpaint(sub[..., :3], mm), 0, 255)
    out = im.copy()
    out.paste(to_im(fixed), (x0, y0))
    col = (245, 245, 245, 255)
    shadow = (2, (0, 0, 0, 200))
    title_jp = y0 + (lines[0][0] + lines[0][1]) / 2.0
    body = lines[1:]
    last_jp = y0 + (body[-1][0] + body[-1][1]) / 2.0
    gap = (body[0][0] + body[0][1]) / 2.0 + y0 - title_jp       # tiêu đề -> dòng đầu như bản Nhật
    size = 30
    while True:
        ls = wrap(T.get(file, 'body'), FONT_B, size, 1020)
        if len(ls) <= len(body) or size <= 22:
            break
        size -= 1
    pitch = round(size * 1.6)
    # cả khối (tiêu đề + đoạn văn, ít dòng hơn bản Nhật) đặt giữa khoảng chữ Nhật cũ
    span = gap + pitch * (len(ls) - 1)
    title_cy = (title_jp + last_jp - span) / 2.0
    place(out, T.get(file, 'title'), FONT_B, 44, col, cx=640, cy=title_cy, shadow=shadow)
    for i, line in enumerate(ls):
        place(out, line, FONT_B, size, col, cx=640, cy=title_cy + gap + i * pitch, shadow=shadow)
    return out


def box_at(lum, x, y, dark=True, lim=60):
    """Rectangle of the dark (or light) box holding (x, y), found along its top-left area."""
    test = (lambda v: v < lim) if dark else (lambda v: v > 255 - lim)
    ys = y
    while ys > 0 and test(lum[ys - 1, x]):
        ys -= 1
    ye = y
    while ye < lum.shape[0] - 1 and test(lum[ye + 1, x]):
        ye += 1
    row = ys + 2
    xs = x
    while xs > 0 and test(lum[row, xs - 1]):
        xs -= 1
    xe = x
    while xe < lum.shape[1] - 1 and test(lum[row, xe + 1]):
        xe += 1
    return xs, ys, xe, ye


MANUAL_LEFT = ((110, 118, 'zl'), (110, 153, 'l'), (110, 261, 'minus'), (110, 333, 'lstick'), (110, 441, 'dpad'))
MANUAL_RIGHT = ((690, 118, 'zr'), (690, 153, 'r'), (690, 261, 'plus'), (690, 297, 'x'), (690, 333, 'a'),
                (690, 369, 'b'), (690, 405, 'y'), (690, 441, 'rstick'))
MANUAL_TABLE = ((118, 'dpad'), (154, 'a'), (190, 'b'), (226, 'x'), (262, 'y'), (298, 'l'), (334, 'r'),
                (370, 'plus'), (406, 'minus'), (442, 'lstick'), (478, 'rstick'), (521, 'touch'))
MANUAL_NOTES = (558, 596)
MANUAL_DARK = {'MG': 60, 'FD': 80}    # ngưỡng tối của viền trong nhãn (FD: viền trong sáng hơn, 67)


def r_manual(im, T, file):
    """Trang hướng dẫn phím (Joy-Con): nhãn nền đen chữ trắng, bảng nhãn đen + ô trắng chữ đen, hai dòng ghi chú đỏ."""
    a = arr(im)
    lum0 = a[..., :3].mean(2)
    L = Image.fromarray(lum0.astype(np.uint8))
    # khung đen: mở (min rồi max) xoá nét chữ trắng; khung trắng: đóng xoá nét chữ đen
    lum_dark = np.asarray(L.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(7))).astype(float)

    def dark_box(x, y):
        # chiều dọc trên ảnh đã xoá nét chữ; chiều ngang trên ảnh gốc ở hàng sát mép trên (chưa có chữ),
        # vì viền vàng mảnh giữa nhãn và ô mô tả bị phép mở nuốt mất
        _, ys, _, ye = box_at(lum_dark, x, y)
        r = ys + 3
        xs, xe = x, x
        dk = MANUAL_DARK.get(PROG, 60)
        while xs > 0 and lum0[r, xs - 1] < dk:
            xs -= 1
        while xe < lum0.shape[1] - 1 and lum0[r, xe + 1] < dk:
            xe += 1
        return xs, ys, xe, ye

    def light_run(r, x):
        # ô mô tả: đoạn trắng dài đầu tiên bên phải x trên hàng r (khe trắng giữa hai khung chỉ 3 px)
        row = lum0[r]
        while x < len(row) - 100 and not (row[x:x + 100] > 230).all():
            x += 1
        xe = x
        while xe < len(row) - 1 and row[xe + 1] > 200:
            xe += 1
        return x, xe
    out = im.copy()
    W = (250, 250, 250, 255)

    def clean(box, dark_text, k=7):
        x0, y0, x1, y1 = box
        sub = a[y0:y1, x0:x1]
        d, bg = contrast(sub[..., :3], dark_text, k)
        m = d > 40
        fixed = sub.copy()
        mm = grow(m, 1)
        fixed[..., :3] = np.where(mm[..., None], bg, sub[..., :3])
        out.paste(to_im(fixed), (x0, y0))
        return m, sub

    def flat_fill(x0, y0, x1, y1):
        # lòng khung là một màu đặc: co từng cạnh tới khi hàng/cột đa số là màu đó, rồi tô phẳng
        blk = a[y0:y1 + 1, x0:x1 + 1, :3].reshape(-1, 3)
        vals, cnt = np.unique(blk, axis=0, return_counts=True)
        mode = vals[cnt.argmax()]
        same = (a[..., :3] == mode).all(2)

        def frac_c(x):
            return same[y0:y1 + 1, x].mean()

        def frac_r(y):
            return same[y, x0:x1 + 1].mean()
        while frac_c(x0) < 0.5: x0 += 1
        while frac_c(x1) < 0.5: x1 -= 1
        while frac_r(y0) < 0.5: y0 += 1
        while frac_r(y1) < 0.5: y1 -= 1
        o = arr(out)
        o[y0:y1 + 1, x0:x1 + 1, :3] = mode
        out.paste(to_im(o), (0, 0))
        return x0, y0, x1, y1

    def label(x, y, key, size=17):
        bx0, by0, bx1, by1 = dark_box(x, y)
        if bx1 - bx0 < 60 or by1 - by0 < 20:
            raise SystemExit('manual: khung nhãn %s ở (%d,%d) quá nhỏ: %r' % (key, x, y, (bx0, by0, bx1, by1)))
        flat_fill(bx0, by0, bx1, by1)
        text = T.get(file, 'key_' + key)
        lines = text.split('\n')
        cy = (by0 + by1) / 2.0
        step = 15
        for i, ln in enumerate(lines):
            place(out, ln, FONT_B, size, W, cx=(bx0 + bx1) / 2.0 + 0.5, cy=cy + (i - (len(lines) - 1) / 2.0) * step,
                  width=bx1 - bx0 - 8, min_size=12)
        return bx0, by0, bx1, by1

    for x, y, key in MANUAL_LEFT + MANUAL_RIGHT:
        label(x, y, key)
    for y, key in MANUAL_TABLE:
        bx0, by0, bx1, by1 = label(726, y - 6 if key != 'touch' else y - 12, key)
        for r in range(by0 + 2, by0 + 8):
            cx0, cx1 = light_run(r, bx1 + 1)
            if cx0 < bx1 + 40:
                break
        if cx1 - cx0 < 200:
            raise SystemExit('manual: ô mô tả %s quá nhỏ: %r' % (key, (cx0, by0, cx1, by1)))
        cx0, cy0, cx1, cy1 = flat_fill(cx0, by0 + 2, cx1, by1 - 2)
        col = (20, 20, 20, 255)
        place(out, T.get(file, "do_" + key), FONT_B, 18, col, x=cx0 + 8, cy=(cy0 + cy1) / 2.0,
              width=cx1 - cx0 - 14, min_size=13)
    ny0, ny1 = MANUAL_NOTES
    nbox = (718, ny0, 1200, ny1)
    m, sub = clean(nbox, True, k=9)
    red = ink_color(sub[..., :3], m & (sub[..., 0] > sub[..., 1] + 60)) + (255,)
    rows = [q for q in blobs(m.any(1), 2) if q[1] - q[0] > 6]
    for i, (q0, q1) in enumerate(rows[:2]):
        place(out, T.get(file, 'note%d' % (i + 1)), FONT_B, 16, red, x=725, cy=ny0 + (q0 + q1) / 2.0,
              width=470, min_size=12)
    return out


def r_copyright(im, T, file):
    """Dòng bản quyền: chữ sáng viền tối trên nền trong suốt, vẽ lại cả dòng."""
    a = arr(im)
    al = a[..., 3]
    cols = np.where(al.max(0) > 40)[0]
    rows = np.where(al.max(1) > 40)[0]
    x0, x1, y0, y1 = cols.min(), cols.max(), rows.min(), rows.max()
    lum = a[..., :3].mean(2)
    solid = al > 200
    fill = ink_color(a[..., :3], solid & (lum > np.percentile(lum[solid], 80)))
    dark = (al > 40) & (lum < 100)          # viền đặc (title_c) hoặc quầng mờ (title_c_b/_w, sys)
    edge = ink_color(a[..., :3], dark) if dark.any() else (0, 0, 0)
    edge_a = int(np.median(al[dark])) if dark.any() else 160
    thick = 2 if file == 'title_c' else 1
    text = T.get('copyright', 'sys' if file == 'copyright' else 'text')
    # cỡ chữ: chữ hoa cao bằng "IDEA" gốc
    lit = solid & (lum > 128)
    ys = np.where(lit.any(1))[0]
    cap_h = ys.max() - ys.min()
    size = 10
    while True:
        f = ImageFont.truetype(FONT_B, size + 1)
        hb = f.getbbox('H')
        if hb[3] - hb[1] > cap_h:
            break
        size += 1
    # mực Anh (cả viền mờ) phải nằm trong các hàng có mực của bản Nhật và cách mép ảnh 2 điểm,
    # không thì lọc ảnh của GPU kéo vệt ra mép
    ink = np.where(al.max(1) > 0)[0]
    ry0, ry1 = ink.min(), ink.max()
    cx0, cx1 = 2, im.width - 3
    for s in range(size, size - 6, -1):
        out = Image.new('RGBA', im.size, (0, 0, 0, 0))
        place(out, text, FONT_B, s, fill + (255,), cx=(x0 + x1) / 2.0, cy=(ys.min() + ys.max()) / 2.0,
              width=cx1 - cx0 - 2 * thick - 4, min_size=s - 4, shadow=(thick, edge + (edge_a,)))
        oa = np.asarray(out)[..., 3]
        r, c = np.where(oa.max(1) > 0)[0], np.where(oa.max(0) > 0)[0]
        if r.min() >= ry0 and r.max() <= ry1 and c.min() >= cx0 and c.max() <= cx1:
            break
    b = arr(out)
    b[:ry0, :, 3] = 0
    b[ry1 + 1:, :, 3] = 0
    b[:, :cx0, 3] = 0
    b[:, cx1 + 1:, 3] = 0
    return to_im(b)


# file -> (công thức, thư mục romfs, tham số)
RECIPES = [
    ('MG', 'menu/bt_back', r_button, {}), ('MG', 'menu/bt_delete', r_button, {}),
    ('MG', 'menu/bt_logjump', r_button, {}), ('MG', 'menu/bt_no', r_button, {'icon': False}),
    ('MG', 'menu/bt_ok', r_button, {}), ('MG', 'menu/bt_reset', r_button, {}),
    ('MG', 'menu/bt_stop', r_button, {}), ('MG', 'menu/bt_test', r_button, {}),
    ('MG', 'menu/bt_voice', r_button, {}), ('MG', 'menu/bt_yes', r_button, {'icon': False}),
    ('MG', 'menu/album_bt_ok', r_button, {}), ('MG', 'menu/album_bt_start', r_button, {}),
    ('MG', 'menu/sound_start', r_button, {}),
    ('MG', 'menu/opt_label1', r_opt_label, {}), ('MG', 'menu/opt_label2', r_opt_label, {}),
    ('MG', 'menu/opt_label3', r_opt_label, {}), ('MG', 'menu/opt_label4', r_opt_label, {}),
    ('MG', 'menu/album_bar', r_album_bar, {}),
    ('MG', 'menu/state_bg0', r_state, {}), ('MG', 'menu/state_bg1', r_state, {}),
    ('MG', 'menu/state_bg2', r_state, {}), ('MG', 'menu/state_bg3', r_state, {}),
    ('MG', 'menu/state_bg4', r_state, {}), ('MG', 'menu/state_bg5', r_state, {}),
    ('MG', 'menu/caution', r_caution, {}), ('LAUNCHER', 'menu/caution', r_caution, {}),
    ('MG', 'manual/001', r_manual, {}),
    ('MG', 'menu/title_c', r_copyright, {}), ('MG', 'menu/title_c_b', r_copyright, {}),
    ('MG', 'menu/title_c_w', r_copyright, {}), ('MG', 'sys/copyright', r_copyright, {}),
]
# FD (Twilight line): ảnh giống hệt MG làm y như MG; ảnh khác (chữ khác) lấy chữ ở dòng "FD:<tên>".
FD_SAME = ('menu/bt_back', 'menu/bt_delete', 'menu/bt_logjump', 'menu/bt_no', 'menu/bt_ok', 'menu/bt_reset',
           'menu/bt_stop', 'menu/bt_test', 'menu/bt_voice', 'menu/bt_yes', 'menu/album_bt_ok',
           'menu/album_bt_start', 'menu/sound_start', 'menu/opt_label2', 'menu/album_bar',
           'menu/title_c', 'menu/title_c_b', 'menu/title_c_w')
RECIPES += [('FD', rel, fn, kw) for prog, rel, fn, kw in RECIPES if prog == 'MG' and rel in FD_SAME]
RECIPES += [
    ('FD', 'menu/opt_label1', r_opt_label, {}), ('FD', 'menu/opt_label3', r_opt_label, {}),
    ('FD', 'menu/opt_label4', r_opt_label, {}), ('FD', 'menu/opt_label5', r_opt_label, {}),
    ('FD', 'menu/state_bg0', r_state, {}), ('FD', 'menu/state_bg1', r_state, {}),
    ('FD', 'menu/state_bg2', r_state, {}), ('FD', 'menu/state_bg3', r_state, {}),
    ('FD', 'menu/state_bg4', r_state, {}), ('FD', 'menu/state_bg5', r_state, {}),
    ('FD', 'menu/caution', r_caution, {}), ('FD', 'manual/001', r_manual, {}),
    ('FD', 'menu/copyright', r_copyright, {}), ('FD', 'sys/copyright', r_copyright, {}),
]


# ================================================================ commands
def src_path(prog, rel):
    return os.path.join(SRC, prog, 'romfs', rel + '.bntx.gz')


def out_path(prog, rel):
    return os.path.join(OUT, prog, 'romfs', rel + '.bntx.gz')


def side_by_side(before, after, path):
    w, h = before.size
    s = Image.new('RGBA', (w, h * 2 + 6), (90, 110, 90, 255))
    for i, im in enumerate((before, after)):
        bgd = Image.new('RGBA', im.size, (90, 110, 90, 255))
        bgd.alpha_composite(im.convert('RGBA'))
        s.paste(bgd, (0, i * (h + 6)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    s.convert('RGB').save(path)


def cmd_build(a):
    global FONT_B, FONT_R, PROG
    FONT_B, FONT_R = font_path(FONT_BOLD), font_path(FONT_REG)
    T = Texts(a.text)
    n = 0
    for prog, rel, fn, kw in RECIPES:
        if a.only and not any(o in prog + '/' + rel for o in a.only):
            continue
        sp = src_path(prog, rel)
        if not os.path.isfile(sp):
            raise SystemExit('Thiếu ảnh gốc %s (xem đầu file)' % sp)
        PROG = prog
        b = Bntx(sp)
        before = b.image()
        file = os.path.basename(rel)
        after = fn(before, T, file, **kw)
        b.put(after)
        op = out_path(prog, rel)
        os.makedirs(os.path.dirname(op), exist_ok=True)
        with open(op, 'wb') as f:
            f.write(b.data())
        side_by_side(before, after, os.path.join(PREVIEW, '%s_%s.png' % (prog, rel.replace('/', '_'))))
        n += 1
        say('%-9s %-22s %4dx%-4d' % (prog, rel, b.w, b.h))
    unused = sorted(k for k in T.rows if k not in T.used and not a.only)
    for k in unused:
        say('ui_text.csv: dòng không dùng %s / %s' % k)
    say('Đã ghi %d ảnh vào %s (xem trước: %s)' % (n, OUT, PREVIEW))
    return cmd_check(a) if not a.only else 0


def cmd_check(a):
    bad = 0
    for prog, rel, fn, kw in RECIPES:
        sp, op = src_path(prog, rel), out_path(prog, rel)
        if not os.path.isfile(op):
            say('THIẾU', op)
            bad += 1
            continue
        s, o = Bntx(sp), Bntx(op)
        same_head = s.d[:s.off] == o.d[:o.off] and s.d[s.off + s.size:] == o.d[o.off + o.size:]
        if not same_head or (s.w, s.h, s.size) != (o.w, o.h, o.size):
            say('LỖI header/kích thước:', op)
            bad += 1
            continue
        if bytes(s.d) == bytes(o.d):
            say('CHƯA ĐỔI:', op)
            bad += 1
    say('Kiểm tra dist/UI: %s' % ('OK (%d ảnh)' % len(RECIPES) if not bad else '%d lỗi' % bad))
    return 1 if bad else 0


def cmd_dump(a):
    n = 0
    for root, _, files in os.walk(SRC):
        for fn in files:
            if fn.endswith('.bntx.gz'):
                p = os.path.join(root, fn)
                rel = os.path.relpath(p, SRC)[:-len('.bntx.gz')] + '.png'
                dst = os.path.join(a.dump, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                Bntx(p).image().save(dst)
                n += 1
    say('Đã xuất %d ảnh vào %s' % (n, a.dump))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--check', action='store_true', help='chỉ kiểm tra dist/UI')
    ap.add_argument('--dump', metavar='DIR', help='xuất ảnh gốc ra PNG')
    ap.add_argument('--text', default=TEXT_CSV, help='file chữ (mặc định ui_text.csv)')
    ap.add_argument('--only', nargs='*', help='chỉ làm các ảnh có tên chứa chuỗi này (thử nhanh)')
    a = ap.parse_args()
    if a.dump:
        return cmd_dump(a)
    if a.check:
        return cmd_check(a)
    return cmd_build(a)


if __name__ == '__main__':
    sys.exit(main())
