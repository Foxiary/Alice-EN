"""Đọc / ghi lời thoại và chữ hệ thống trong các file .qui (script game).

Chỉ đọc các lệnh có chữ người chơi thấy:
  (message 'Người nói VOICE "..." ...)   thoại (có người nói) và dẫn truyện (nil nil)
  (message-kw nil nil "...")             chú thích/gỡ lỗi
  (mes "...")                            gỡ lỗi
  (dialog 'ask|'none "...")              hệ thống / hỏi
  (endflag-check ... "...")              thông báo hệ thống
  (select "..." "...")                   lựa chọn
Chữ JP còn lại trong code (ví dụ com-message "再生") được ghi vào log để bạn xem.

Biểu diễn trong Excel: (name-w) -> [name-w], (name-b) -> [name-b]; chuỗi giữ nguyên escape \\n.
Ghi lại: chỉ thay đúng đoạn chữ của ô đã đổi, các phần còn lại giữ nguyên từng byte.
"""
import bisect, os, re

JP_RE = re.compile(r'[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]')
TEXT_HEADS = {'message', 'message-kw', 'mes', 'dialog', 'select', 'endflag-check'}
TAG_RE = re.compile(r'\[name-[wb]\]')
NAME_TAG = {'name-w': '[name-w]', 'name-b': '[name-b]'}
KIND_LABEL = {
    'message_speaker': 'Thoại',
    'message_nil': 'Dẫn truyện',
    'message-kw': 'Gỡ lỗi',
    'mes': 'Gỡ lỗi',
    'dialog': 'Hệ thống',
    'endflag-check': 'Hệ thống',
    'select': 'Lựa chọn',
}


class Node:
    __slots__ = ('kind', 'start', 'end', 'val', 'kids')

    def __init__(self, kind, start, end, val=None, kids=None):
        self.kind, self.start, self.end, self.val, self.kids = kind, start, end, val, kids


def lex(text):
    toks, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in ' \t\r\n\ufeff\u3000':
            i += 1
        elif c == ';':
            j = text.find('\n', i)
            i = n if j < 0 else j + 1
        elif c in '()':
            toks.append((c, i, i + 1, None))
            i += 1
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            if j >= n:
                raise ValueError('chuỗi chưa đóng tại vị trí %d' % i)
            toks.append(('str', i, j + 1, text[i + 1:j]))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n\u3000()";':
                j += 1
            toks.append(('atom', i, j, text[i:j]))
            i = j
    return toks


def parse(text):
    root = Node('list', 0, len(text), None, [])
    stack = [root]
    for kind, s, e, v in lex(text):
        if kind == '(':
            node = Node('list', s, None, None, [])
            stack[-1].kids.append(node)
            stack.append(node)
        elif kind == ')':
            if len(stack) == 1:
                raise ValueError('dấu ) thừa tại vị trí %d' % s)
            stack.pop().end = e
        else:
            stack[-1].kids.append(Node(kind, s, e, v))
    if len(stack) != 1:
        raise ValueError('thiếu dấu ) đóng')
    return root


def walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        if n.kind == 'list':
            yield n
            stack.extend(reversed(n.kids))


def _is_jp(s):
    return bool(JP_RE.search(s))


def _is_pure_append(k):
    """(str-append ...) chỉ gồm chuỗi và (name-w)/(name-b), có ít nhất một chuỗi."""
    if not (k.kind == 'list' and k.kids and k.kids[0].kind == 'atom' and k.kids[0].val == 'str-append' and len(k.kids) > 1):
        return False
    inner = k.kids[1:]
    return (any(x.kind == 'str' for x in inner) and
            all(x.kind == 'str' or (x.kind == 'list' and len(x.kids) == 1 and x.kids[0].kind == 'atom'
                                    and x.kids[0].val in NAME_TAG) for x in inner))


def _msg_text(kids):
    """Ghép các phần chữ của (message ...): chuỗi và (name-w)/(name-b). -> (text, first_start, last_end, unsupported)"""
    parts, unsupported = [], []
    for k in kids:
        if k.kind == 'str':
            parts.append((k.val, k.start, k.end))
        elif k.kind == 'list' and k.kids and k.kids[0].kind == 'atom' and k.kids[0].val in NAME_TAG and len(k.kids) == 1:
            parts.append((NAME_TAG[k.kids[0].val], k.start, k.end))
        elif _is_pure_append(k):
            # (str-append "（私の名前は、" (name-w) "）"): chữ + tên ghép sẵn; cả cụm được thay bằng chuỗi/đoạn code đã dịch
            parts.append((''.join(NAME_TAG[x.kids[0].val] if x.kind == 'list' else x.val for x in k.kids[1:]), k.start, k.end))
        elif k.kind == 'list':
            unsupported.append(k)
    if not parts:
        return None
    text = ''.join(p[0] for p in parts)
    return text, parts[0][1], parts[-1][2], unsupported


def extract_file(path, require_jp=True):
    """-> (occurrence, chữ JP ngoài lệnh). require_jp=False: lấy cả lệnh không có chữ JP (dùng để kiểm tra sau khi dịch)."""
    raw = open(path, 'rb').read()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw[3:].decode('utf-8') if bom else raw.decode('utf-8')
    root = parse(text)
    line_starts = [0] + [m.end() for m in re.finditer(r'\n', text)]
    occs, other_jp = [], []
    parents = {}                                      # id(node) -> tên lệnh cha (atom đầu của danh sách cha)
    stack = [root]
    while stack:
        n = stack.pop()
        ph = n.kids[0].val if n.kids and n.kids[0].kind == 'atom' else None
        for k in (n.kids or []):
            parents[id(k)] = ph
            stack.append(k)
    for node in walk(root):
        if not node.kids or node.kids[0].kind != 'atom':
            continue
        head = node.kids[0].val
        if head not in TEXT_HEADS:
            continue
        kids = node.kids[1:]
        if head in ('message', 'message-kw'):
            # (message NGƯỜI_NÓI VOICE "chữ" ...): hai tham số đầu là người nói và voice
            args = kids
            speaker, has_speaker = None, False
            if args and args[0].kind == 'atom' and args[0].val.startswith("'"):
                speaker, has_speaker = args[0].val[1:], True
            elif args and args[0].kind == 'str' and (_is_jp(args[0].val) or not require_jp):
                speaker, has_speaker = args[0].val, True
                occs.append(_occ(path, text, 'speaker_label', None, args[0].val,
                                 args[0].start, args[0].end, line_starts, bom, len(occs)))
            text_items = args[2:] if any(k.kind == 'str' for k in args[2:]) else args[1:]
            res = _msg_text([k for k in text_items if k.kind in ('str', 'list')])
            if res is None:
                continue
            text_, s, e, unsup = res
            if require_jp and not _is_jp(text_):
                continue
            if head == 'message':
                kind = 'message_speaker' if has_speaker else 'message_nil'
            else:
                kind = head
            occ = _occ(path, text, kind, speaker, text_, s, e, line_starts, bom, len(occs))
            ls = text.rfind('\n', 0, node.start) + 1
            occ['node'] = (node.start, node.end, head, parents.get(id(node)))   # để tách trang khi quá dòng (build.py)
            occ['prefix'] = [(a.start, a.end, text[a.start:a.end]) for a in args[:len(args) - len(text_items)]]
            occ['unsup'] = bool(unsup)
            occ['indent'] = re.match(r'[ \t]*', text[ls:]).group(0)
            occ['nl'] = '\r\n' if '\r\n' in text else '\n'
            occs.append(occ)
            if unsup:
                other_jp.append((path, text.count('\n', 0, node.start) + 1, 'lệnh con lạ trong thoại'))
        else:
            for k in kids:
                if k.kind == 'str' and (_is_jp(k.val) or not require_jp):
                    occs.append(_occ(path, text, head if head != 'select' else 'select', None, k.val,
                                     k.start, k.end, line_starts, bom, len(occs)))
    # chữ JP nằm ngoài các lệnh trên (ghi để tham khảo, không dịch)
    for node in walk(root):
        if node.kids and node.kids[0].kind == 'atom' and node.kids[0].val in TEXT_HEADS:
            continue
        for k in (node.kids or []):
            if k.kind == 'str' and _is_jp(k.val):
                other_jp.append((path, text.count('\n', 0, k.start) + 1, k.val[:80]))
    return occs, other_jp


def _occ(path, text, kind, speaker, jp, s, e, line_starts, bom, idx):
    line = bisect.bisect_right(line_starts, s)
    return {'file': os.path.basename(path), 'index': idx, 'kind': kind, 'speaker': speaker,
            'jp': jp, 'start': s, 'end': e, 'line': line}


def escape_inner(t, prev0=' '):
    """Chuỗi tiếng Anh vào trong "..." của file: xuống dòng thật -> \\n, dấu " ở giữa -> “ ” (xem curly_quotes). prev0 chỉ để tương thích."""
    return curly_quotes(t)


QUOTE_CH = '"“”'
CLOSE_PUNCT = '.,!?;:)]…'


def _kinds(s, first_open=False, last_close=False):
    """{vị trí dấu ": +1 mở / -1 đóng}. Xét ký tự trước/sau dấu, dấu liền nhau thì cùng loại, còn mơ hồ (aaa"bb")
    thì xen kẽ theo độ sâu hiện tại. first_open / last_close: ép dấu ở đầu/cuối chuỗi."""
    kinds, depth, prevk = {}, 0, 0
    n = len(s)
    for i, ch in enumerate(s):
        if ch not in QUOTE_CH:
            continue
        prev = s[i - 1] if i else ''
        nxt = s[i + 1] if i + 1 < n else ''
        pa, na = prev.isalnum(), nxt.isalnum()
        open_ctx = i == 0 or prev.isspace() or prev in '([—―' or s[max(0, i - 2):i] == '\\n'
        close_ctx = nxt == '' or nxt.isspace() or nxt in '.,!?;:)]…—―-' or s[i + 1:i + 3] == '\\n'
        if first_open and i == 0:
            k = 1
        elif last_close and i == n - 1:
            k = -1
        elif prev and prev in QUOTE_CH + '‘’' and prevk and i > 0 and s[i - 1] in QUOTE_CH:
            k = prevk                                        # hai dấu liền nhau: cùng loại
        elif na and not pa:
            k = 1
        elif (pa or (prev and prev in CLOSE_PUNCT)) and not na:
            k = -1
        elif open_ctx and not close_ctx:
            k = 1
        elif close_ctx and not open_ctx:
            k = -1
        else:
            k = -1 if depth > 0 else 1
        kinds[i] = k
        depth += k
        prevk = k
    return kinds


def nest_quotes(s, mode='curly'):
    """Chữ sắp được bọc trong cặp " " ngoài: dấu " (hoặc “ ”) bên trong -> ‘ ’ (mode 'straight': ' '), vì dấu kép lồng nhau khó đọc."""
    kinds = _kinds(s)
    out = []
    for i, ch in enumerate(s):
        if i in kinds:
            ch = "'" if mode == 'straight' else ('‘' if kinds[i] > 0 else '’')
        out.append(ch)
    return ''.join(out)


def curly_quotes(text):
    """Xuống dòng thật -> \\n, dấu " thẳng -> “ ” theo ngữ cảnh chữ xung quanh (_kinds); “ ” có sẵn giữ nguyên.
    ―"Alice" và ..."Alice" (dấu liền chữ sau dấu gạch/ba chấm) là dấu mở; Alice." là dấu đóng."""
    t = text.replace('\r\n', '\n').replace('\n', '\\n')
    if '"' not in t:
        return t
    kinds = _kinds(t)
    return ''.join(('“' if kinds[i] > 0 else '”') if ch == '"' else ch for i, ch in enumerate(t))


def unquote_speech(t):
    """Lời thoại JP 「…」 không bọc dấu: bỏ cặp " " ngoài nếu còn sót trong bản dịch, và dấu mở/đóng đứng lẻ ở đầu/cuối câu
    (\"Go. , Go.\"). Thuật ngữ đứng đầu câu ("Alice" is ...) và nhiều đoạn thoại giữ nguyên. Dấu \\n cuối câu giữ ở ngoài."""
    m = re.search(r'((?:\\n)*)$', t)
    trail = m.group(1)
    s = t[:len(t) - len(trail)].strip()
    n = len(s)
    kinds = _kinds(s, first_open=True, last_close=True)
    marks = sorted(kinds)
    if not marks:
        return t
    pre, tot = [], 0
    for i in marks:
        tot += kinds[i]
        pre.append(tot)
    lead, last = marks[0] == 0, marks[-1] == n - 1
    balanced = tot == 0 and all(x >= 0 for x in pre)
    if lead and last and len(marks) >= 2 and balanced and all(x > 0 for x in pre[:-1]):
        return s[1:-1].strip(' ') + trail
    if lead and not last and tot == 1 and all(x >= 1 for x in pre):
        return s[1:].strip(' ') + trail
    if last and not lead and tot == -1 and all(x >= 0 for x in pre[:-1]):
        return s[:-1].strip(' ') + trail
    return t


def quote_speech(t, mode='curly'):
    """Lời thoại JP 「…」: bản dịch nằm trong một cặp " " ngoài (engine/escape_inner vẽ thành “ ”); dấu " bên trong thành ‘ ’.
    Dấu \\n cuối câu giữ ở ngoài dấu đóng. Phân loại theo dấu đầu/cuối chuỗi (ký tự đầu = mở, ký tự cuối = đóng):
      - đã là một cặp ngoài trọn vẹn: chỉ đổi dấu bên trong;
      - mở đầu bằng dấu nhưng đó là thuật ngữ ("Alice" is ...): bọc cả câu, thuật ngữ thành ‘Alice’;
      - mở đầu bằng dấu mà không có dấu đóng nào (\"Go.): dấu đó là dấu mở của lời thoại, thêm dấu đóng;
      - nhiều đoạn thoại (\"A,\" he said. \"B.\") hoặc dấu lệch kiểu khác: giữ nguyên, báo qua quote_speech_log;
      - còn lại: bọc cả câu."""
    m = re.search(r'((?:\\n)*)$', t)
    trail = m.group(1)
    s = t[:len(t) - len(trail)].strip()
    if not s:
        return t
    n = len(s)
    kinds = _kinds(s, first_open=True, last_close=True)
    marks = sorted(kinds)
    pre, tot = [], 0
    for i in marks:
        tot += kinds[i]
        pre.append(tot)
    lead, last = bool(marks) and marks[0] == 0, bool(marks) and marks[-1] == n - 1
    balanced = tot == 0 and all(x >= 0 for x in pre)
    if lead and last and len(marks) >= 2:
        if balanced and all(x > 0 for x in pre[:-1]):
            return s[0] + nest_quotes(s[1:-1], mode).strip(' ') + s[-1] + trail          # đã là một cặp ngoài trọn vẹn (bỏ cách thừa trong dấu)
        QUOTE_LOG.append(('giữ nguyên (nhiều đoạn thoại hoặc dấu lệch)', s))
        return t
    if lead and not last:
        if balanced:
            return '"' + nest_quotes(s, mode) + '"' + trail                    # dấu đầu là của thuật ngữ
        if tot == 1 and all(x >= 1 for x in pre):
            return '"' + nest_quotes(s[1:], mode).strip(' ') + '"' + trail      # dấu mở không có dấu đóng
        QUOTE_LOG.append(('giữ nguyên (dấu mở đầu, các dấu sau lệch)', s))
        return t
    if last and not lead:
        if tot == -1 and all(x >= 0 for x in pre[:-1]):
            return '"' + nest_quotes(s[:-1], mode).strip(' ') + '"' + trail     # dấu đóng cuối câu thừa (thiếu dấu mở): bỏ nó, bọc cả câu
        if not balanced:
            QUOTE_LOG.append(('giữ nguyên (dấu đóng cuối câu, các dấu trước lệch)', s))
            return t
    if len(marks) == 1 and lead and last:
        return t
    return '"' + nest_quotes(s, mode) + '"' + trail


QUOTE_LOG = []                  # (lý do, câu) các câu quote_speech để nguyên


def render_message(text):
    """Chữ có [name-w]/[name-b] -> đoạn code (message ...): "abc"(name-w)"def"."""
    text = curly_quotes(text)                          # quote direction needs the whole text, tags included
    out, last = [], ' '
    for piece in re.split(r'(\[name-[wb]\])', text):
        if not piece:
            continue
        m = re.fullmatch(r'\[name-([wb])\]', piece)
        if m:
            out.append('(name-%s)' % m.group(1))
            last = ']'                                  # tên đứng trước: dấu " ngay sau là dấu đóng
        else:
            out.append('"%s"' % escape_inner(piece, last))
            last = piece[-1]
    return ''.join(out) if out else '""'


SEQ_PARENTS = ('function', 'begin', 'let', 'while')     # thân là chuỗi lệnh: chèn thêm lệnh cùng cấp được; cha khác (if, else...) thì bọc (begin ...)


def page_inserts(occ, pages, speaker_code=None):
    """Thoại quá dòng đã được ghi trang đầu vào chỗ cũ; mỗi trang sau là một lệnh (message NGƯỜI nil "...") chèn ngay sau lệnh gốc
    (không voice, người nói giữ nguyên). Cha không phải chuỗi lệnh (ví dụ nhánh của if) thì bọc cả hai trong (begin ...).
    -> list edit (start, end, code) hoặc None nếu không tách được (lệnh có phần lạ, không đúng 2 tham số đầu)."""
    if occ.get('unsup') or not occ.get('node') or len(occ.get('prefix', ())) != 2:
        return None
    s, e, head, parent = occ['node']
    spk = speaker_code if speaker_code is not None else occ['prefix'][0][2]
    forms = ['(%s %s nil %s)' % (head, spk, render_message(p)) for p in pages]
    sep = occ['nl'] + occ['indent']
    if parent in SEQ_PARENTS:
        return [(e, e, ''.join(sep + f for f in forms))]
    return [(s, s, '(begin '), (e, e, ''.join(sep + '\t' + f for f in forms) + ')')]


def apply_edits(path, edits):
    """edits: list (start, end, new_code). Ghi lại file, giữ BOM và CRLF của phần không đổi."""
    raw = open(path, 'rb').read()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw[3:].decode('utf-8') if bom else raw.decode('utf-8')
    for s, e, new in sorted(edits, key=lambda x: x[0], reverse=True):
        text = text[:s] + new + text[e:]
    data = text.encode('utf-8')
    if bom:
        data = b'\xef\xbb\xbf' + data
    return data


SPEAKER_HEADS = ('message', 'message-kw', 'message-nw')
JOIN_JP = ('・', '＆')           # nối hai tên trong (str-append 'レイン "・" (name-w)) -> " & "


def load_names(path):
    """names.csv (jp,en,note) -> {jp: en}. Dòng trống/en trống/dòng # bị bỏ; en phải < 32 byte (bộ đệm tên của game)."""
    import csv
    out = {}
    if not os.path.isfile(path):
        return out
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.reader(f):
            if len(row) < 2 or not row[0].strip() or row[0].startswith('#') or row[0].strip() == 'jp' or not row[1].strip():
                continue
            jp, en = row[0].strip(), row[1].strip()
            if len(en.encode('utf-8')) >= 32:
                raise SystemExit('names.csv: "%s" dài %d byte, game chỉ nhận dưới 32' % (en, len(en.encode('utf-8'))))
            if '"' in en or '\\' in en:
                raise SystemExit('names.csv: "%s" có dấu " hoặc \\ (không đưa được vào chuỗi .qui)' % en)
            out[jp] = en
    return out


def speaker_edits(path, names, skip=()):
    """Tên người nói viết bằng 'ký-hiệu (hoặc nằm trong (str-append ...)) -> chuỗi tiếng Anh trong `names`.
    Chỉ đụng tham số đầu của message / message-kw / message-nw; (name-w) giữ nguyên; thoại giữ nguyên.
    skip: các vị trí bắt đầu đã có edit khác (ví dụ ô sheet cho tên dạng chuỗi).
    -> (edits [(start, end, code)], missing {tên JP chưa có trong names: số lần})"""
    raw = open(path, 'rb').read()
    text = raw[3:].decode('utf-8') if raw.startswith(b'\xef\xbb\xbf') else raw.decode('utf-8')
    root = parse(text)
    edits, missing = [], {}

    def piece(tok):
        """Mảnh tên trong (str-append ...): tên, chữ nối ・ ＆ (-> " & ") hoặc tên dính chữ nối (ネロ＆, ・カノン)."""
        if tok in names:
            return names[tok]
        if tok in JOIN_JP:
            return ' & '
        if tok[:1] in JOIN_JP and tok[1:] in names:
            return ' & ' + names[tok[1:]]
        if tok[-1:] in JOIN_JP and tok[:-1] in names:
            return names[tok[:-1]] + ' & '
        return None

    def put(k, tok, joined):
        en = piece(tok) if joined else names.get(tok)
        if en is not None:
            edits.append((k.start, k.end, '"%s"' % en))
        elif _is_jp(tok):
            missing[tok] = missing.get(tok, 0) + 1

    for node in walk(root):
        if len(node.kids) < 2 or node.kids[0].kind != 'atom' or node.kids[0].val not in SPEAKER_HEADS:
            continue
        a = node.kids[1]
        if a.kind == 'atom' and a.val.startswith("'"):
            put(a, a.val[1:], False)
        elif a.kind == 'str' and _is_jp(a.val) and a.start not in skip:
            put(a, a.val, False)
        elif a.kind == 'list' and a.kids and a.kids[0].kind == 'atom' and a.kids[0].val == 'str-append':
            for k in a.kids[1:]:
                if k.kind == 'atom' and k.val.startswith("'"):
                    put(k, k.val[1:], True)
                elif k.kind == 'str' and _is_jp(k.val):
                    put(k, k.val, True)
    return edits, missing


def verify_text(data):
    """Kiểm tra file sau khi ghi còn đọc được và số lệnh thoại không đổi (trả về số occurrence)."""
    text = data[3:].decode('utf-8') if data.startswith(b'\xef\xbb\xbf') else data.decode('utf-8')
    root = parse(text)
    n = 0
    for node in walk(root):
        if node.kids and node.kids[0].kind == 'atom' and node.kids[0].val in TEXT_HEADS:
            n += 1
    return n
