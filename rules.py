"""Luật hậu xử lý bản dịch (áp dụng khi dịch, và khi bấm RULE.bat).
Bật/tắt từng luật trong config.json -> rules. Chuỗi game có ký hiệu \\n ở cuối câu được giữ nguyên."""
import re

QUOTE_EDGE = '"“”„‟「」『』‘’'
END_PUNCT = set('.?!…~,—–-:;')
CLOSERS = set('"”’\'」』)）]】')
DASH = re.compile(r'[—―–]+|--+')
DOTS = re.compile(r'(?:\.\s*){3,}|…+')
TAIL = re.compile(r'((?:\\n|\s)*)$')
HONOR = re.compile(r'\s+-(chan|kun|san|sama|sensei|senpai|dono|tan)\b')
NAME_TAG_SPACE = re.compile(r'(?<=[A-Za-z0-9])(\[name-[wb]\])')


def strip_outer_quotes(t):
    """Bỏ đúng một cặp ngoặc ngoài cùng. "aa"bb"aa" -> aa"bb"aa; (aa) giữ nguyên vì không phải ngoặc kép."""
    s = t.strip()
    if len(s) >= 2 and s[0] in QUOTE_EDGE + "'" and s[-1] in QUOTE_EDGE + "'":
        return s[1:-1].strip()
    return t


def single_to_double(t):
    """'term' -> "term" khi có cặp mở/đóng rõ ràng. Giữ it's, he's, customers'."""
    out = list(t)
    opens = [m.start() for m in re.finditer(r"(?:(?<=^)|(?<=[\s(（“\"—―─\-]))['‘](?=[A-Za-z0-9])", t)]
    closes = [m.start() for m in re.finditer(r"(?<=[A-Za-z0-9.,!?…\-—])(?:'(?=$|[\s.,!?…;:)）”\"—―─])|’(?=$|[.,!?…;:)）”\"—―─]))", t)]
    if opens and closes and len(opens) == len(closes) and len(opens) <= 3:
        for i in opens + closes:
            out[i] = '"'
    return ''.join(out)


def jp_brackets(t):
    """『』「」 còn sót trong bản dịch -> ", ngoặc vuông/đen Nhật -> xoá."""
    t = re.sub(r'[『「」』]', '"', t)
    return re.sub(r'[【】［］〔〕〈〉《》]', '', t)


def dashes(t):
    return DASH.sub('—', t)


def dots(t):
    return DOTS.sub('...', t)


def final_period(t):
    """Thêm . nếu chưa có dấu kết thúc. (aaa) -> (aaa.). Trước dấu " đóng thì chèn . vào trong."""
    s = t.rstrip()
    if not s:
        return t
    if re.search(r'["“”]\s*[A-Z][^"“”.!?…]*["“”]\s*$', s):   # tên riêng trong ngoặc kép ở cuối
        return t
    tail = ''
    while s and s[-1] in CLOSERS and s[-1] not in ')]）':
        tail = s[-1] + tail
        s = s[:-1]
    if s.endswith(')') or s.endswith('）'):
        if len(s) >= 2 and s[-2] in END_PUNCT:
            return t
        if re.search(r'[A-Za-z0-9]\)$', s) or re.search(r'[A-Za-z0-9]）$', s):
            return s[:-1] + '.' + s[-1] + tail
        return t
    if not s or s[-1] in END_PUNCT or s.endswith('...') or s.endswith(']'):
        return t
    if re.search(r'[A-Za-z0-9]$', s):
        return s + '.' + tail
    return t


def apply_rules(t, cfg=None, no_period=False):
    """Thứ tự: bỏ ngoặc ngoài -> nháy đơn thành ngoặc kép -> ngoặc Nhật -> gạch -> ... -> chấm cuối."""
    r = cfg if cfg is not None else {}
    m = TAIL.search(t)
    tail = m.group(1)
    body = t[:len(t) - len(tail)]
    if r.get('strip_edge_quotes', True):
        body = strip_outer_quotes(body)
    if r.get('term_single_to_double', True):
        body = single_to_double(body)
    body = jp_brackets(body)
    if r.get('dash_single', True):
        body = dashes(body)
    if r.get('ellipsis_three_dots', True):
        body = dots(body)
    if r.get('honorific_attach', True):
        body = HONOR.sub(r'-\1', body)
    if r.get('name_tag_space', True):
        body = NAME_TAG_SPACE.sub(r' \1', body)
    if r.get('add_final_period', True) and not no_period and not body.rstrip().endswith('—'):
        body = final_period(body)
    body = re.sub(r'[ \t]{2,}', ' ', body).strip()
    return body + tail


def wrap(text, width=42, measure=None):
    """Ngắt dòng theo TỪ (engine tự ngắt theo ký tự nên hay cắt giữa từ).
    Chỉ xử lý các đoạn cách nhau bằng \\n có sẵn; giữ nguyên \\n có sẵn và ký hiệu \\n cuối câu.
    Không tách [name-w]/[name-b]. -> (text mới, số dòng)
    measure=None: width là số ký tự mỗi dòng. measure=hàm(chuỗi) -> bề rộng pixel: width là số pixel mỗi dòng."""
    tail = ''
    m = TAIL.search(text)
    if m and m.group(1):
        tail = m.group(1)
        text = text[:len(text) - len(tail)]
    out_segs, total = [], 0
    for seg in text.split('\\n'):
        words = [w for w in seg.split(' ') if w != '']
        lines, cur = [], ''
        for w in words:
            cand = w if not cur else cur + ' ' + w
            if (measure(cand) if measure else len(cand)) <= width or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur or not lines:
            lines.append(cur)
        total += len(lines)
        out_segs.append('\\n'.join(lines))
    return '\\n'.join(out_segs) + tail, total


SENT_BREAK = re.compile(r'[.!?…]+["”’)\]]*\s+(?=[A-Z0-9"“‘(\[])')
ABBR = ('Mr.', 'Mrs.', 'Ms.', 'Dr.', 'St.')


def split_sentences(body):
    """Cắt chữ thành các câu: sau . ! ? ... (có thể kèm " ) đóng) rồi tới chữ hoa / số / dấu mở. Không cắt sau Mr. Mrs. Ms. Dr. St."""
    out, pos = [], 0
    for m in SENT_BREAK.finditer(body):
        e = m.start() + len(m.group().rstrip())
        if body[:e].endswith(ABBR):
            continue
        out.append(body[pos:e])
        pos = m.end()
    out.append(body[pos:])
    return out


def paginate_sentences(text, wrapfn, max_lines=3):
    """Chữ CHƯA ngắt dòng -> các trang ngắt giữa hai câu, mỗi trang sau khi ngắt dòng (wrapfn(chữ) -> (chữ, số dòng)) tối đa max_lines dòng.
    Ít trang nhất, rồi chia đều số dòng. None nếu có một câu một mình đã quá max_lines (khi đó dùng paginate theo dòng)."""
    m = TAIL.search(text)
    tail = m.group(1) if m else ''
    sents = split_sentences(text[:len(text) - len(tail)])
    n = len(sents)
    if n < 2:
        return None
    INF = float('inf')
    f = [INF] * (n + 1)
    back = [0] * (n + 1)
    f[0] = 0.0
    pages = {}
    for i in range(n):
        if f[i] == INF:
            continue
        for j in range(i + 1, n + 1):
            w, cnt = wrapfn(' '.join(sents[i:j]))
            if cnt > max_lines:
                break                                           # thêm câu chỉ làm dài thêm
            c = f[i] + 1000 + cnt * cnt
            if c < f[j]:
                f[j], back[j] = c, i
                pages[(i, j)] = w
    if f[n] == INF:
        return None
    out, j = [], n
    while j > 0:
        i = back[j]
        out.append(pages[(i, j)])
        j = i
    out.reverse()
    out[-1] += tail
    return out


SENT_END = re.compile(r'[.!?…]["”’)\]]*\s*$')


def paginate(text, max_lines=3):
    """Thoại đã ngắt dòng (wrap) mà hơn max_lines dòng -> các trang, mỗi trang tối đa max_lines dòng (engine treo khi một message quá 3 dòng).
    Số trang tối thiểu; chọn chỗ ngắt sau dòng kết thúc câu (. ! ? ...) và chia đều số dòng. \\n cuối câu đi theo trang cuối."""
    m = TAIL.search(text)
    tail = m.group(1) if m else ''
    lines = text[:len(text) - len(tail)].split('\\n')
    n = len(lines)
    if n <= max_lines:
        return [text]
    p = -(-n // max_lines)
    ideal = n / p
    INF = float('inf')
    # f[j][i]: chi phí tối thiểu để chia i dòng đầu thành j trang (quy hoạch động; số cách chia nổ tổ hợp nếu liệt kê)
    f = [[INF] * (n + 1) for _ in range(p + 1)]
    back = [[0] * (n + 1) for _ in range(p + 1)]
    f[0][0] = 0.0
    for j in range(1, p + 1):
        for i in range(j, n + 1):
            for sz in range(1, max_lines + 1):
                prev = i - sz
                if prev < j - 1 or f[j - 1][prev] == INF:
                    continue
                c = f[j - 1][prev] + (sz - ideal) ** 2
                if prev > 0 and not SENT_END.search(lines[prev - 1]):
                    c += 10                                   # chỗ ngắt không nằm cuối câu
                if c < f[j][i]:
                    f[j][i], back[j][i] = c, sz
    sizes, i = [], n
    for j in range(p, 0, -1):
        sizes.append(back[j][i])
        i -= back[j][i]
    best = (f[p][n], sizes[::-1])
    pages, pos = [], 0
    for sz in best[1]:
        pages.append('\\n'.join(lines[pos:pos + sz]))
        pos += sz
    pages[-1] += tail
    return pages


ECHO = re.compile(r'^\s*(?:\[\d+\]\s*)?(?:\(speaker:[^)]*\)\s*\|\s*)?')


# Model đôi khi lặp lại tên người nói của prompt: 'Jack | "..."', 'Nello (male) | ...', 'Dum, unknown gender | ...', '| "..."'
SPK_ECHO = re.compile(r"^\s*(?:[A-Z][\w'’\-]*(?: [A-Z][\w'’\-]*){0,2}(?:\s*\((?:male|female|unknown(?: gender)?)\)|,\s*(?:male|female|unknown(?: gender)?))?)?\s*\|\s*")


def strip_echo(text):
    """Model đôi khi lặp lại tiền tố prompt: '[n] (speaker: X, male) | ...' hoặc 'Jack (male) | ...' -> bỏ phần tiền tố."""
    return SPK_ECHO.sub('', ECHO.sub('', text, count=1), count=1).replace('\\"', '"')     # \" (dấu bị escape) -> "
