# -*- coding: utf-8 -*-
"""Dịch chuỗi giao diện trong exefs/main của 白と黒のアリス: MG (0100a460141b8001) và FD Twilight line (…8002).

Chuỗi trong exe là UTF-8 nằm trong .rodata, code trỏ tới ĐẦU chuỗi (không trỏ vào giữa), nên ghi
đè tại chỗ: chữ Anh + NUL đệm cho đủ số byte của chữ Nhật. Không dời chuỗi nào, không sửa code.
Mỗi dòng exe_ui.csv (MG) / exe_ui_fd.csv (FD): addr (địa chỉ trong ảnh nạp, hex), kind, jp, en.
\\n trong ô = xuống dòng. Sau chuỗi, namekbd.py đổi màn nhập tên sang bàn phím A–Z a–z gõ thẳng và canh 3 nút.

  kind      giới hạn độ rộng (đo bằng bảng bước chữ trong dist/FONT/romfs/font.fnt)
  synopsis  tóm tắt chương: tự ngắt dòng theo từ, mỗi dòng <= SYN_PX điểm và <= SYN_COLS ký tự,
            tối đa số dòng của bản Nhật dài nhất (6). Ô en viết liền một đoạn.
  dialog    hộp thoại hỏi/báo: <= dòng Nhật dài nhất trong nhóm
  chapter / ending / title / label / name / prefix: <= dòng Nhật dài nhất trong nhóm
  button    nút màn nhập tên (hộp chữ 128x48, ô vàng namekbd.py nới theo chữ): <= BUTTON_PX điểm

KHÔNG dịch (code so sánh chuỗi hoặc là bảng): アリス, 女王 (khoá so sánh), bảng kana/kanji/ＡＢＣ
của màn nhập tên, 、 。 (cấm đầu dòng), 愛日梨 / ルナ (FONT.bat đổi theo names.csv).

Dùng
  python exe_ui.py            # đọc dist/FONT/exefs/<MG|FD>/main (chạy FONT.bat trước), ghi dist/UI/<MG|FD>/exefs/main
  python exe_ui.py --prog FD  # chỉ một chương trình
  python exe_ui.py --check    # kiểm tra lại dist/UI/*/exefs/main
Báo cáo: logs/exe_ui_<MG|FD>_report.txt
"""
import argparse, csv, os, sys

import fontfix as F
import namekbd

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, 'dist', 'FONT', 'romfs', 'font.fnt')
PROGS = {'MG': dict(csv='exe_ui.csv', module='AliceNX'),
         'FD': dict(csv='exe_ui_fd.csv', module='AliceFDNX')}
SYN_PX, SYN_COLS = 560, 36      # dòng Nhật dài nhất 576 điểm = 18 chữ = 36 cột
BUTTON_PX = 120                # hộp chữ nút màn nhập tên rộng 128


def src_main(prog):
    return os.path.join(HERE, 'dist', 'FONT', 'exefs', prog, 'main')


def out_main(prog):
    return os.path.join(HERE, 'dist', 'UI', prog, 'exefs', 'main')


def csv_path(prog):
    return os.path.join(HERE, PROGS[prog]['csv'])


def report_path(prog):
    return os.path.join(HERE, 'logs', 'exe_ui_%s_report.txt' % prog)


def say(*a):
    print(*a, flush=True)


def tables():
    if not os.path.isfile(FONT):
        raise SystemExit('Thiếu %s - chạy FONT.bat trước' % FONT)
    return F.read_tables(open(FONT, 'rb').read())


def width(t, s):
    return sum(F.advance(t[0], t[1], ord(c)) for c in s)


def wrap(t, text, px, cols):
    out, cur = [], ''
    for w in text.split(' '):
        cand = w if not cur else cur + ' ' + w
        if cur and (width(t, cand) > px or len(cand) > cols):
            out.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        out.append(cur)
    return out


def read_rows(prog):
    rows = []
    with open(csv_path(prog), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            rows.append(dict(addr=int(r['addr'], 16), kind=r['kind'].strip(),
                             jp=r['jp'].replace('\\n', '\n'), en=r['en'].replace('\\n', '\n')))
    return rows


def plan(t, rows):
    """-> [(row, final english, problems)] ; limits per kind from the Japanese of that kind, in MG and FD
    together (same screens, same layout code)."""
    group = {}
    every = list(rows)
    for prog in PROGS:
        if os.path.isfile(csv_path(prog)):
            every += read_rows(prog)
    for r in every:
        if r['kind'] not in ('synopsis', 'button'):
            g = max(width(t, l) for l in r['jp'].split('\n'))
            group[r['kind']] = max(group.get(r['kind'], 0), g)
    syn_lines = max((r['jp'].count('\n') + 1 for r in rows if r['kind'] == 'synopsis'), default=6)
    out = []
    for r in rows:
        bad = []
        en = r['en']
        if r['kind'] == 'synopsis':
            if '\n' in en:
                lines = en.split('\n')
            else:
                lines = wrap(t, en, SYN_PX, SYN_COLS)
            en = '\n'.join(lines)
            if len(lines) > syn_lines:
                bad.append('%d dòng > %d' % (len(lines), syn_lines))
            for l in lines:
                if width(t, l) > SYN_PX or len(l) > SYN_COLS:
                    bad.append('dòng dài %d px / %d ký tự: %s' % (width(t, l), len(l), l))
        else:
            lim = BUTTON_PX if r['kind'] == 'button' else group[r['kind']]
            for l in en.split('\n'):
                if width(t, l) > lim:
                    bad.append('rộng %d px > %d' % (width(t, l), lim))
            if en.count('\n') > r['jp'].count('\n'):
                bad.append('nhiều dòng hơn bản Nhật')
            if r['jp'].count('%s') != en.count('%s') or en.count('%') != r['jp'].count('%'):
                bad.append('số %s khác bản Nhật')
        nb, room = len(en.encode('utf-8')), len(r['jp'].encode('utf-8'))
        if nb > room:
            bad.append('%d byte > %d byte của bản Nhật' % (nb, room))
        if not en.strip():
            bad.append('ô en trống')
        out.append((r, en, bad))
    return out, group


def ro_seg(nso):
    moff, data = nso.segs[1]
    return moff, data


def build(prog, t):
    """-> (nso đã sửa, items, group, dòng báo cáo, số lỗi)."""
    src = src_main(prog)
    if not os.path.isfile(src):
        raise SystemExit('Thiếu %s - chạy FONT.bat trước' % src)
    nso = F.Nso(open(src, 'rb').read())
    moff, ro = ro_seg(nso)
    items, group = plan(t, read_rows(prog))
    errors = 0
    lines = ['exe_ui %s: %d chuỗi, giới hạn nhóm (px): %s' % (prog, len(items), ', '.join(
        '%s %d' % kv for kv in sorted(group.items())))]
    reserved = []
    for r, en, bad in items:
        off = r['addr'] - moff
        jb = r['jp'].encode('utf-8')
        if not 0 <= off < len(ro) or bytes(ro[off:off + len(jb) + 1]) != jb + b'\0' or (off and ro[off - 1] != 0):
            bad = bad + ['địa chỉ 0x%x không chứa đúng chuỗi Nhật này (exe khác bản JP 1.0.0?)' % r['addr']]
        if bad:
            errors += 1
        else:
            eb = en.encode('utf-8')
            ro[off:off + len(jb)] = eb + bytes(len(jb) - len(eb))
            reserved.append((r['addr'], r['addr'] + len(jb) + 1))
        lines.append('%s %06x %-8s %s -> %s%s' % ('LỖI' if bad else 'ok ', r['addr'], r['kind'],
                     r['jp'].replace('\n', '/'), en.replace('\n', '/'), ('   [' + '; '.join(bad) + ']') if bad else ''))
    if not errors:
        try:
            lines += namekbd.apply(nso, t, reserved)
        except ValueError as ex:
            lines.append('LỖI namekbd: %s' % ex)
            errors += 1
    return nso, items, group, lines, errors


def cmd_build(a):
    t = tables()
    rc = 0
    for prog in a.progs:
        nso, items, group, lines, errors = build(prog, t)
        rep = report_path(prog)
        os.makedirs(os.path.dirname(rep), exist_ok=True)
        with open(rep, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
        for l in lines:
            if l.startswith('LỖI'):
                say(l)
        if errors:
            say('%s: %d lỗi - không ghi exe. Xem %s' % (prog, errors, rep))
            rc = 1
            continue
        out = out_main(prog)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'wb') as f:
            f.write(nso.write())
        say('Đã ghi %s (%d chuỗi + bàn phím A–Z a–z). Báo cáo: %s' % (out, len(items), rep))
    return rc or cmd_check(a)


def cmd_check(a):
    t = tables()
    rc = 0
    for prog in a.progs:
        bad = 0
        out = out_main(prog)
        if not os.path.isfile(out):
            say('LỖI: thiếu %s' % out); rc = 1
            continue
        new = F.Nso(open(out, 'rb').read())
        moff, _ro = ro_seg(new)
        ro1 = new.segs[1][1]
        items, _ = plan(t, read_rows(prog))
        for r, en, _b in items:
            off = r['addr'] - moff
            n = len(r['jp'].encode('utf-8'))
            got = bytes(ro1[off:off + n + 1])
            want = en.encode('utf-8')
            if got[:len(want)] != want or any(got[len(want):]):
                say('LỖI: chuỗi 0x%x không đúng bản dịch' % r['addr']); bad += 1
        for e in namekbd.verify(new, t):
            say('LỖI bàn phím: ' + e); bad += 1
        # dựng lại từ exe FONT: phải ra đúng từng byte (không có chỗ sửa nào khác)
        exp, _i, _g, _l, errs = build(prog, t)
        for k, name in enumerate(('.text', '.rodata', '.data')):
            if errs or exp.segs[k][1] != new.segs[k][1]:
                say('LỖI: %s khác bản dựng lại từ exe FONT' % name); bad += 1
        if F.ro_module(ro1) != PROGS[prog]['module']:
            say('LỖI: exe không phải của chương trình %s (%s)' % (PROGS[prog]['module'], prog)); bad += 1
        say('KIỂM TRA exe_ui %s: ' % prog + ('đạt (%d chuỗi + bàn phím)' % len(items) if not bad else '%d lỗi' % bad))
        rc = rc or (1 if bad else 0)
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--prog', choices=sorted(PROGS), help='chỉ một chương trình (mặc định: mọi chương trình có file csv)')
    a = ap.parse_args()
    a.progs = [a.prog] if a.prog else [p for p in ('MG', 'FD') if os.path.isfile(csv_path(p))]
    return cmd_check(a) if a.check else cmd_build(a)


if __name__ == '__main__':
    sys.exit(main())
