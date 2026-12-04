"""Gom các chữ cần dịch từ thư mục script (một hoặc nhiều bản) thành danh sách dòng cho Excel.
Khoá một dòng = (mã loại, người nói JP, chữ JP). Cùng khoá ở nhiều file/bản chỉ có một dòng."""
import fnmatch, json, os
import qui

_CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json'), encoding='utf-8'))
SKIP = _CFG.get('skip_files', [])

LABEL = {
    'message_speaker': 'Thoại',
    'message_nil': 'Dẫn truyện',
    'message-kw': 'Gỡ lỗi (chú thích)',
    'mes': 'Gỡ lỗi (mes)',
    'dialog': 'Hệ thống (hỏi)',
    'endflag-check': 'Hệ thống (thông báo)',
    'select': 'Lựa chọn',
    'speaker_label': 'Nhãn người nói',
}
DEBUG_KINDS = ('message-kw', 'mes')
MSG_KINDS = ('message_speaker', 'message_nil', 'message-kw')


def is_skipped(name):
    """File bỏ qua theo config skip_files (cảnh thử nghiệm)."""
    return any(fnmatch.fnmatch(name, p) for p in SKIP)


def qui_files(folder):
    names = [f for f in os.listdir(folder)
             if f.endswith('.qui') and '~' not in f and not f.endswith('.bak') and not is_skipped(f)]
    return sorted(names, key=lambda n: (n != 'adv.qui', n))


def scan_folder(folder):
    """-> (list occurrence có thêm 'folder_tag' rỗng, list chữ JP ngoài lệnh thoại)"""
    occs, other = [], []
    for f in qui_files(folder):
        o, oth = qui.extract_file(os.path.join(folder, f))
        occs.extend(o)
        other.extend(oth)
    return occs, other


def key_of(o):
    return (o['kind'], o['speaker'] or '', o['jp'])


def build_rows(targets, table):
    """targets: list (tên thư mục đích, đường dẫn source). table: xungho.Names.
    -> (rows, stats). rows: dict có các trường của một dòng Excel (không gồm speaker phụ)."""
    keys, rows, other_all = {}, [], []
    counts = {}
    for tag, folder in targets:
        occs, other = scan_folder(folder)
        other_all.extend((tag,) + x for x in other)
        for o in occs:
            k = key_of(o)
            counts[(tag, k)] = counts.get((tag, k), 0) + 1
            if k in keys:
                continue
            keys[k] = len(rows)
            spk_en = ''
            if o['kind'] == 'message_speaker' and o['speaker']:
                info = table.info(o['speaker'])
                spk_en = info[0] if info else ''
            rows.append({
                'kind': o['kind'], 'speaker': o['speaker'] or '', 'jp': o['jp'],
                'spk_en': spk_en, 'where': '%s:%s:%d' % (tag, o['file'], o['line']),
                'first': (tag, o['file'], o['line']),
            })
    for r in rows:
        k = (r['kind'], r['speaker'], r['jp'])
        r['count'] = ' / '.join(str(counts.get((t, k), 0)) for t, _ in targets)
    return rows, other_all


def is_speaker_key(kind):
    return kind == 'message_speaker'


import re as _re


def group_sheets(wb, base):
    """Các sheet của một nhóm: 'alice 1' gồm 'alice 1 01', 'alice 1 02', ... (mỗi sheet rows_per_sheet dòng)."""
    pat = _re.compile(_re.escape(base) + r' \d{2}$')
    names = [n for n in wb.sheetnames if n == base or pat.match(n)]
    return [wb[n] for n in sorted(names)]


def chunk_name(base, i):
    return '%s %02d' % (base, i)
