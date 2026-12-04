"""Tạo Alice_EN.xlsx: TOC, Xung_ho, Huong_dan, rồi các sheet dịch.
Mỗi nhóm (alice 1, alice 2) là MỘT sheet (rows_per_sheet = 0 trong config).
Nếu đặt rows_per_sheet = 2000 thì nhóm được chia thành alice 1 01, alice 1 02, ... (mỗi sheet ~2000 dòng).
Dùng:  python make_workbook.py                 tạo mới (bảng tên lấy từ xung_ho.csv)
       python make_workbook.py --merge cu.xlsx giữ bản dịch, ghi chú và sheet Xung_ho đã sửa trong cu.xlsx
Dòng 'speaker' (tên người nói) nằm ngay trước dòng thoại, không bao giờ bị tách sang sheet khác."""
import argparse, json, os, sys
import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
import sheetdata
import xungho

HERE = os.path.dirname(os.path.abspath(__file__))
YELLOW = PatternFill('solid', fgColor='FFF2CC')
RED = PatternFill('solid', fgColor='FADBD8')
HEAD = PatternFill('solid', fgColor='D9E1F2')
COLS = ['ID', 'Tiếng Nhật / gốc', 'Bản dịch tiếng Anh', 'Loại text', 'Ngữ cảnh', 'Ghi chú của người dịch',
        'Mã loại (kỹ thuật)', 'Người nói (JP)', 'Người nói (EN, tham khảo)', 'Vị trí đầu tiên', 'Số chỗ dùng (MG / raw / FD)']
GUIDE = [
    ('Mục', 'Cách dùng'),
    ('Bản dịch', 'Chỉ sửa cột C (ô vàng). Giữ nguyên cột A (ID) và B (gốc). Cột F để ghi chú.'),
    ('Tiến độ', 'TOC chỉ đếm dòng có ID. Dòng speaker chỉ để xem người nói: không dịch, không chèn vào game.'),
    ('Sheet', 'alice 1 xx: bản MG (script1) và raw (script). alice 2 xx: bản FD (script2, Twilight line). Mỗi sheet khoảng 2.000 dòng.'),
    ('Xung_ho', 'Bảng tên chuẩn. Sửa tên EN, giới tính, hoặc thêm cách viết sai vào cột D (cách nhau bằng ;) rồi bấm FIX_NAMES để sửa ở mọi chỗ.'),
    ('Thẻ', 'Giữ nguyên [name-w], [name-b] (tên người chơi) và \\n (xuống dòng).'),
    ('Giới tính', 'Model nhận giới tính người nói để chọn he/she. Dòng KT đại từ được tô đỏ để kiểm tra tay.'),
    ('Tô đỏ', 'Ô tô đỏ: còn ghi chú cần kiểm tra (thiếu tên, lỗi thẻ, KT đại từ).'),
]


def make_blocks(rows):
    """Mỗi khối = [dòng speaker (nếu có)] + [dòng thoại]. Không tách khối."""
    blocks, last_spk = [], None
    for row in rows:
        blk = []
        if row['kind'] == 'message_speaker' and row['speaker']:
            blk.append(('speaker', row))
        blk.append(('text', row))
        blocks.append(blk)
    return blocks


def write_chunks(wb, base, rows, prev, per_sheet):
    """Ghi các dòng vào sheet. per_sheet = 0: một sheet duy nhất (tên đúng là base).
    per_sheet > 0: nhiều sheet base 01, base 02, ... Trả về danh sách sheet."""
    single = per_sheet <= 0
    limit = float('inf') if single else per_sheet
    out, blocks, idx = [], make_blocks(rows), 0
    st = {'ws': None, 'n': 0, 'sheet_no': 0}

    def new_sheet():
        st['sheet_no'] += 1
        ws = wb.create_sheet(base if single else sheetdata.chunk_name(base, st['sheet_no']))
        ws.append(COLS)
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = HEAD
        ws.freeze_panes = 'C2'
        for i, w in enumerate([18, 40, 50, 16, 36, 30, 16, 14, 18, 30, 18], start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        st.update(ws=ws, n=1)          # n = số dòng đã có (kể cả dòng tiêu đề)
        out.append(ws)

    for blk in blocks:
        if st['ws'] is None or (st['n'] > 1 and st['n'] + len(blk) > limit):
            new_sheet()
        ws = st['ws']
        for kind, row in blk:
            if kind == 'speaker':
                ws.append(['speaker', row['speaker'], row['spk_en'], 'Người nói', '', '', 'speaker',
                           row['speaker'], row['spk_en'], '', ''])
                st['n'] += 1
            else:
                idx += 1
                old = prev.get((row['kind'], row['speaker'], row['jp']), {})
                ws.append(['%s|%06d' % (ws.title, idx), row['jp'], old.get('en', ''), sheetdata.LABEL[row['kind']],
                           row['where'], old.get('note', ''), row['kind'], row['speaker'], row['spk_en'],
                           row['where'], row['count']])
                st['n'] += 1
                ws.cell(st['n'], 3).fill = YELLOW
                if old.get('flag'):
                    ws.cell(st['n'], 6).fill = RED
    return out


def read_prev(wb):
    out = {}
    for name in wb.sheetnames:
        if name in ('TOC', 'Huong_dan', xungho.SHEET):
            continue
        ws = wb[name]
        it = ws.iter_rows(values_only=True)
        hdr = next(it, None)
        if not hdr or hdr[0] != 'ID' or 'Mã loại (kỹ thuật)' not in hdr:
            continue
        h = {x: i for i, x in enumerate(hdr) if x}
        for row in it:
            if not row or not row[0] or row[0] == 'speaker':
                continue
            kind = row[h['Mã loại (kỹ thuật)']]
            spk = row[h['Người nói (JP)']] or ''
            jp = row[1]
            if kind and jp:
                out[(kind, spk, jp)] = {'en': row[2] or '', 'note': row[5] or ''}
    return out


def main():
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    ap = argparse.ArgumentParser()
    ap.add_argument('--merge')
    ap.add_argument('--out', default=cfg['workbook'])
    a = ap.parse_args()
    old = openpyxl.load_workbook(a.merge) if a.merge and os.path.exists(a.merge) else None
    prev = read_prev(old) if old else {}
    if old and xungho.SHEET in old.sheetnames:
        names_ws = old[xungho.SHEET]
        table = xungho.Names.from_sheet(names_ws)
        names_rows = [tuple(r) for r in names_ws.iter_rows(min_row=2, values_only=True) if r and r[0]]
    else:
        table = xungho.Names.from_csv(os.path.join(HERE, cfg.get('names_table', 'xung_ho.csv')))
        names_rows = [(j, e, g, '', '') for j, e, g in table.rows]
    per_sheet = cfg.get('rows_per_sheet', 0)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    toc = wb.create_sheet('TOC')
    guide = wb.create_sheet('Huong_dan')
    for r in GUIDE:
        guide.append(list(r))
    guide.column_dimensions['A'].width = 18
    guide.column_dimensions['B'].width = 110
    xungho.write_sheet(wb, names_rows)
    groups, missing = [], []
    for g in cfg['groups']:
        targets = []
        for t in g['targets']:
            folder = os.path.join(HERE, t['source'])
            if not os.path.isdir(folder):
                missing.append(t['source'])
                continue
            targets.append((t['folder'], folder))
        if not targets:
            continue
        rows, other = sheetdata.build_rows(targets, table)
        sheets = write_chunks(wb, g['sheet'], rows, prev, per_sheet)
        groups.append((g['sheet'], sheets, rows))
        with open(os.path.join(HERE, 'logs', 'other_jp_%s.txt' % g['sheet']), 'w', encoding='utf-8') as f:
            for tag, path, line, text in other:
                f.write('%s\t%s:%s\t%s\n' % (tag, os.path.basename(path), line, text))
    if missing:
        sys.exit('Thiếu thư mục nguồn: ' + ', '.join(missing) + '\n(đặt các thư mục script đã giải nén vào source\\)')

    toc.append(['Alice EN - bản dịch tiếng Anh (Switch: 白と黒のアリス)'])
    toc['A1'].font = Font(bold=True, size=13)
    toc.append(['Điền bản dịch vào cột C (ô vàng). Ô trống giữ nguyên chữ gốc.'])
    toc.append([])
    toc.append(['Sheet', 'Số dòng', 'Đã dịch', 'Hoàn thành', 'Nội dung'])
    for c in toc[4]:
        c.font = Font(bold=True)
        c.fill = HEAD
    def cnt_formula(ws, col_list, extra=''):
        return None
    group_rows = []
    for base, sheets, rows in groups:
        first = toc.max_row + 1
        for ws in sheets:
            last = ws.max_row
            rng = lambda col, ws=ws, last=last: "'%s'!%s2:%s%d" % (ws.title, col, col, last)
            toc.append([ws.title, '=COUNTIFS(%s,"<>speaker",%s,"<>")' % (rng('A'), rng('A')),
                        '=COUNTIFS(%s,"<>speaker",%s,"<>",%s,"<>")' % (rng('A'), rng('A'), rng('C')), None,
                        'Thoại, dẫn truyện, lựa chọn, hệ thống, nhãn người nói'])
            rr = toc.max_row
            toc.cell(rr, 4).value = '=IF(B%d=0,0,C%d/B%d)' % (rr, rr, rr)
            toc.cell(rr, 4).number_format = '0.0%'
        last_row = toc.max_row
        toc.append(['TỔNG %s' % base, '=SUM(B%d:B%d)' % (first, last_row), '=SUM(C%d:C%d)' % (first, last_row),
                    None, 'Tổng nhóm'])
        tr = toc.max_row
        toc.cell(tr, 4).value = '=IF(B%d=0,0,C%d/B%d)' % (tr, tr, tr)
        toc.cell(tr, 4).number_format = '0.0%'
        for c in toc[tr]:
            c.font = Font(bold=True)
        toc.append([])
        group_rows.append((base, sheets, rows))
    toc.append(['Loại text (cả nhóm)', 'Số dòng', 'Đã dịch'])
    for c in toc[toc.max_row]:
        c.font = Font(bold=True)
    for base, sheets, rows in group_rows:
        for lab in sorted({sheetdata.LABEL[r['kind']] for r in rows}):
            parts_n, parts_d = [], []
            for ws in sheets:
                last = ws.max_row
                rng = lambda col, ws=ws, last=last: "'%s'!%s2:%s%d" % (ws.title, col, col, last)
                parts_n.append('COUNTIFS(%s,"%s")' % (rng('D'), lab))
                parts_d.append('COUNTIFS(%s,"%s",%s,"<>")' % (rng('D'), lab, rng('C')))
            toc.append(['%s / %s' % (base, lab), '=' + '+'.join(parts_n), '=' + '+'.join(parts_d)])
    toc.column_dimensions['A'].width = 40
    toc.column_dimensions['E'].width = 60
    wb.save(os.path.join(HERE, a.out))
    for base, sheets, rows in group_rows:
        print('%s: %d dòng chữ, chia thành %d sheet' % (base, sum(1 for r in rows), len(sheets)))
    print('bảng tên: %d nhân vật | đã tạo %s' % (len(table.rows), a.out))


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'logs'), exist_ok=True)
    main()
