"""Bảng tên + giới tính + tên sai thường gặp.
Nguồn: sheet 'Xung_ho' trong Alice_EN.xlsx (sửa ở đó). Lần đầu tạo từ xung_ho.csv.
Cột: Tiếng Nhật | Tên EN chuẩn | Giới tính (Male/Female) | Tên sai thường gặp (cách nhau bằng ;) | Ghi chú
FIX_NAMES: nếu câu JP có tên X, các cách viết sai của X trong bản dịch được sửa thành tên chuẩn."""
import csv, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET = 'Xung_ho'
HEADER = ['Tiếng Nhật', 'Tên EN chuẩn', 'Giới tính', 'Tên sai thường gặp (cách nhau bằng ;)', 'Ghi chú']
PRONOUN_SWAP_SHE = [(r'\bhe\b', 'she'), (r'\bhim\b', 'her'), (r'\bhis\b', 'her'), (r'\bhimself\b', 'herself')]
PRONOUN_SWAP_HE = [(r'\bshe\b', 'he'), (r'\bher\b', 'his'), (r'\bherself\b', 'himself')]
HE = re.compile(r'\b(he|him|his|himself)\b', re.I)
SHE = re.compile(r'\b(she|her|hers|herself)\b', re.I)


class Names:
    def __init__(self):
        self.rows = []          # (jp, en, gender)
        self.by_jp = {}
        self.variants = []      # (jp, sai, đúng)

    @classmethod
    def from_csv(cls, path):
        n = cls()
        if os.path.exists(path):
            for r in csv.reader(open(path, encoding='utf-8-sig'), delimiter='\t'):
                if len(r) >= 4 and r[2].strip():
                    n._add(r[2].strip(), r[3].strip(), r[4].strip() if len(r) > 4 else '', '')
        return n

    @classmethod
    def from_sheet(cls, ws):
        n = cls()
        it = ws.iter_rows(values_only=True)
        hdr = next(it, None)
        if not hdr or hdr[0] != HEADER[0]:
            return n
        for r in it:
            if not r or not r[0] or not str(r[0]).strip():
                continue
            n._add(str(r[0]).strip(), str(r[1] or '').strip(), str(r[2] or '').strip(), str(r[3] or ''))
        return n

    def _add(self, jp, en, gender, wrong):
        self.rows.append((jp, en, gender))
        self.by_jp[jp] = (en, gender)
        for w in re.split(r'[;；]', wrong or ''):
            w = w.strip()
            if w:
                self.variants.append((jp, w, en))
        self.rows.sort(key=lambda x: -len(x[0]))

    def info(self, jp):
        return self.by_jp.get(jp)

    def gender(self, jp):
        i = self.info(jp)
        return i[1].lower() if i and i[1] else ''

    def names_in(self, jp):
        found, rest = [], jp
        for j, e, g in self.rows:
            if j and j in rest:
                found.append((j, e, g))
                rest = rest.replace(j, '\0' * len(j))
        return found

    def check(self, jp, en):
        probs = []
        for j, e, _ in self.names_in(jp):
            if e and e not in en:
                probs.append('thiếu tên %s (chuẩn: %s)' % (j, e))
        return probs

    def fix_variants(self, jp, text):
        """Sửa cách viết sai của các tên có trong câu JP. -> (text mới, [đã sửa])"""
        done = []
        for j, wrong, right in self.variants:
            if j in jp and re.search(r'\b%s\b' % re.escape(wrong), text):
                text = re.sub(r'\b%s\b' % re.escape(wrong), right, text)
                done.append('%s->%s' % (wrong, right))
        return text, done


def _swap(text, pairs):
    for pat, rep in pairs:
        text = re.sub(pat, lambda m: rep.capitalize() if m.group(0)[0].isupper() else rep, text, flags=re.I)
    return text


def pronoun_check(jp, en, speaker_gender=''):
    """Tự sửa khi JP ghi rõ 彼女 / 彼 mà EN dùng sai đại từ. Còn lại chỉ đánh dấu KT đại từ."""
    notes = []
    has_she_jp = '彼女' in jp and '彼女たち' not in jp
    has_he_jp = bool(re.search(r'彼(?!女|ら)', jp))
    if has_she_jp and HE.search(en) and not SHE.search(en):
        en = _swap(en, PRONOUN_SWAP_SHE)
        notes.append('đã sửa đại từ theo 彼女')
    elif has_he_jp and SHE.search(en) and not HE.search(en):
        en = _swap(en, PRONOUN_SWAP_HE)
        notes.append('đã sửa đại từ theo 彼')
    if speaker_gender == 'female' and HE.search(en) and not SHE.search(en):
        notes.append('KT đại từ: người nói là nữ nhưng câu dùng he/him')
    if speaker_gender == 'male' and SHE.search(en) and not HE.search(en):
        notes.append('KT đại từ: người nói là nam nhưng câu dùng she/her')
    return en, notes


def write_sheet(wb, names_rows):
    """Tạo/ghi sheet Xung_ho. names_rows: list các tuple (jp, en, gender, sai, ghi chú)."""
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET, 1)
    ws.append(HEADER)
    for r in names_rows:
        ws.append(list(r))
    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 22
    ws.column_dimensions['C'].width = 12
    ws.column_dimensions['D'].width = 40
    ws.column_dimensions['E'].width = 40
    ws.freeze_panes = 'A2'
    return ws
