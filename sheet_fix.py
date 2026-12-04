"""Sửa sheet đã dịch (cột C) theo các nút trong BAT.
  --names   sửa tên theo name_variants (config) và đánh dấu tên thiếu theo bảng xưng hô
  --xungho  sửa đại từ theo 彼女/彼 trong gốc, đánh dấu KT đại từ theo giới tính người nói
  --tags    chuẩn hoá thẻ [name-w]/[name-b], đánh dấu thẻ thiếu/thừa so với gốc
  --rules   áp luật dấu câu (rules.py) lên mọi bản dịch
  --all     chạy cả bốn bước theo thứ tự tags, names, xungho, rules
Mặc định chỉ XEM TRƯỚC (ghi logs/sheet_fix.txt). Thêm --apply để ghi vào Excel.
Ô tô đỏ = còn cần kiểm tra tay."""
import argparse, json, os, re, sys
import openpyxl
from openpyxl.styles import PatternFill
import rules
import sheetdata
import xungho

HERE = os.path.dirname(os.path.abspath(__file__))
RED = PatternFill('solid', fgColor='FADBD8')
NOFILL = PatternFill(fill_type=None)
TAG_FIX = re.compile(r'\[\s*name\s*[-_]?\s*([wb])\s*\]', re.I)


def _note_set(notes, add=(), remove_prefix=()):
    items = [x.strip() for x in (notes or '').split(';') if x.strip()]
    items = [x for x in items if not any(x.startswith(p) for p in remove_prefix)]
    for a in add:
        if a not in items:
            items.append(a)
    return '; '.join(items)


def main():
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    ap = argparse.ArgumentParser()
    ap.add_argument('--xlsx', default=cfg['workbook'])
    ap.add_argument('--names', action='store_true')
    ap.add_argument('--xungho', action='store_true')
    ap.add_argument('--tags', action='store_true')
    ap.add_argument('--rules', action='store_true')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    if a.all:
        a.names = a.xungho = a.tags = a.rules = True
    if not any((a.names, a.xungho, a.tags, a.rules)):
        sys.exit('Chọn một bước: --names --xungho --tags --rules hoặc --all')
    path = os.path.join(HERE, a.xlsx)
    wb = openpyxl.load_workbook(path)
    if xungho.SHEET in wb.sheetnames:
        table = xungho.Names.from_sheet(wb[xungho.SHEET])
    else:
        table = xungho.Names.from_csv(os.path.join(HERE, cfg.get('names_table', 'xung_ho.csv')))
    report = []
    changed = {'tags': 0, 'names': 0, 'xungho': 0, 'rules': 0}
    red = 0
    for g in cfg['groups']:
      for ws in sheetdata.group_sheets(wb, g['sheet']):
        hdr = {x.value: x.column for x in ws[1] if x.value}
        cC, cF, cB = 3, hdr['Ghi chú của người dịch'], 2
        cKind, cSpk = hdr['Mã loại (kỹ thuật)'], hdr['Người nói (JP)']
        for r in range(2, ws.max_row + 1):
            if ws.cell(r, 1).value in (None, 'speaker'):
                continue
            en = ws.cell(r, cC).value
            if not en or not str(en).strip():
                continue
            jp = str(ws.cell(r, cB).value or '')
            spk = str(ws.cell(r, cSpk).value or '')
            en0 = str(en)
            en0_clean = rules.strip_echo(en0)
            notes = str(ws.cell(r, cF).value or '')
            new = en0_clean
            add, rm = [], ['KT tên', 'KT đại từ', 'Lỗi thẻ', 'đã sửa đại từ', 'đã sửa tên']
            if a.tags:
                fixed = TAG_FIX.sub(lambda m: '[name-%s]' % m.group(1).lower(), new)
                if fixed != new:
                    changed['tags'] += 1
                new = fixed
                if jp.count('[name-w]') + jp.count('[name-b]') != new.count('[name-w]') + new.count('[name-b]'):
                    add.append('Lỗi thẻ: số [name-*] khác bản gốc')
                if '⟦' in new or '⟧' in new:
                    add.append('Lỗi thẻ: còn ký hiệu tạm')
            if a.names:
                fixed, done = table.fix_variants(jp, new)
                if fixed != new:
                    changed['names'] += 1
                    add.append('đã sửa tên: ' + ', '.join(done))
                new = fixed
                probs = table.check(jp, new)
                add += ['KT tên: ' + p for p in probs]
            if a.xungho and cfg.get('pronoun_fix', True):
                g_ = table.gender(spk) if spk else ''
                fixed, pn = xungho.pronoun_check(jp, new, g_)
                if fixed != new:
                    changed['xungho'] += 1
                new = fixed
                add += pn
            if a.rules:
                fixed = rules.apply_rules(new, cfg.get('rules', {}))
                if fixed != new:
                    changed['rules'] += 1
                new = fixed
            notes_new = _note_set(notes, add=add, remove_prefix=rm)
            flagged = any(x.startswith(('KT', 'Lỗi')) for x in notes_new.split('; ') if x)
            if new != en0 or notes_new != notes:
                if new != en0:
                    head = '%s | %s\n  TRƯỚC: %s\n  SAU : %s' % (ws.title, ws.cell(r, 1).value, en0[:150], new[:150])
                else:
                    head = '%s | %s\n  (không đổi chữ, chỉ đổi ghi chú)' % (ws.title, ws.cell(r, 1).value)
                report.append(head + '\n  GHI CHÚ: %s' % notes_new[:150])
            if a.apply:
                if new != en0:
                    ws.cell(r, cC).value = new
                ws.cell(r, cF).value = notes_new or None
                ws.cell(r, cF).fill = RED if flagged else NOFILL
            if flagged:
                red += 1
    os.makedirs(os.path.join(HERE, 'logs'), exist_ok=True)
    with open(os.path.join(HERE, 'logs', 'sheet_fix.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(report))
    print('thay đổi: ' + ', '.join('%s=%d' % kv for kv in changed.items()) + ' | ô cần kiểm tra tay: %d' % red)
    for line in report[:12]:
        print(line)
    print('chi tiết: logs\\sheet_fix.txt')
    if a.apply:
        wb.save(path)
        print('đã ghi vào %s' % a.xlsx)
    else:
        print('CHƯA ghi gì (xem trước). Chạy lại với --apply để ghi.')


if __name__ == '__main__':
    main()
