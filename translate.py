"""Dịch một sheet ("alice 1" hoặc "alice 2") bằng Gemini / Groq theo lô, lưu Excel mỗi `save_every` lô.
Dùng:  python translate.py                                 dịch các ô còn trống của TẤT CẢ sheet (mặc định)
       python translate.py --sheet "alice 1"          chỉ dịch nhóm alice 1 (mọi sheet alice 1 xx)
       python translate.py --limit 50                       thử 50 dòng
       python translate.py --engine fake                    thử luồng chạy, không gọi API
Khoá: GEMINI_API_KEY, GROQ_API_KEY trong file .env (xem .env.example).
Trước khi gọi API: dòng trùng khoá (cùng loại, người nói, chữ JP) với sheet khác đã dịch thì dùng lại bản đó."""
import argparse, collections, json, os, re, sys, threading, time, urllib.error, urllib.request
import openpyxl
import rules
import sheetdata
import xungho

HERE = os.path.dirname(os.path.abspath(__file__))
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
TAG = re.compile(r'\[name-[wb]\]|\\n')
PH = re.compile(r'⟦(\d+)⟧')
LEAK = re.compile(r'GLOSSARY:|LINES:|GLOSSARY \(|^RULES', re.M)
SYSTEM = """You translate lines of a Japanese visual novel (Shiro to Kuro no Alice) into natural English for a game script.
RULES (follow strictly):
1. Output exactly one line per input item, in the form "[n] translation", same n. No notes, no extra text.
2. Tokens like ⟦1⟧ stand for control tags. Copy every token exactly once, in the same position. Never delete, change or invent them.
3. Dialogue 「」 and 『』 -> "..." ; narration has no quotation marks. Each item is one line.
4. Names: use the glossary spelling exactly. Each item states its speaker and gender; use he/him/his for male and she/her/her for female. Never use singular "they" for a named character.
5. Keep the speaker's voice; keep the meaning exact; no added content.
6. Character glossary (Japanese = English, gender): {glossary}
7. Project guide: {guide}"""


class Daily(Exception): pass
class Rate(Exception):
    def __init__(self, wait): self.wait = wait
class Fatal(Exception): pass
class Transient(Exception): pass


def load_env():
    p = os.path.join(HERE, '.env')
    if os.path.exists(p):
        for line in open(p, encoding='utf-8'):
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.strip().split('=', 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


def wait_from(msg, hdr=None):
    if hdr:
        try:
            return float(hdr)
        except ValueError:
            pass
    m = re.search(r'in (\d+(?:\.\d+)?)s', msg) or re.search(r'retryDelay"?\s*:\s*"?(\d+(?:\.\d+)?)s', msg)
    return float(m.group(1)) if m else 30.0


def http_post(url, body, headers):
    headers = dict(headers, **{'User-Agent': UA, 'Accept': 'application/json', 'Content-Type': 'application/json'})
    req = urllib.request.Request(url, json.dumps(body).encode('utf-8'), headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        msg = e.read().decode('utf-8', 'replace')[:1500]
        if e.code == 429:
            if re.search(r'PerDay|per day|requests per day|tokens per day|daily', msg, re.I):
                raise Daily(msg[:150])
            raise Rate(wait_from(msg, e.headers.get('Retry-After')))
        if e.code in (400, 401, 403, 404):
            raise Fatal('HTTP %d: %s' % (e.code, msg[:200]))
        raise Transient('HTTP %d' % e.code)
    except (urllib.error.URLError, TimeoutError) as e:
        raise Transient(str(e))


def llm_call(slot, system, user):
    if slot['engine'] == 'gemini':
        base = 'https://generativelanguage.googleapis.com/v1beta'
        r = http_post(base + '/models/%s:generateContent' % slot['model'],
                      {'systemInstruction': {'parts': [{'text': system}]},
                       'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                       'generationConfig': {'temperature': 0.3}},
                      {'x-goog-api-key': os.environ['GEMINI_API_KEY']})
        return r['candidates'][0]['content']['parts'][0]['text']
    if slot['engine'] == 'groq':
        r = http_post('https://api.groq.com/openai/v1/chat/completions',
                      {'model': slot['model'], 'temperature': 0.3,
                       'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]},
                      {'Authorization': 'Bearer ' + os.environ['GROQ_API_KEY']})
        return r['choices'][0]['message']['content']
    if slot['engine'] == 'fake':
        body = user.split('LINES:')[-1]
        return '\n'.join('[%s] %s' % (m.group(1), m.group(2)) for m in re.finditer(r'^\[(\d+)\] .*?\| (.*)$', body, re.M))
    raise Fatal('engine không hợp lệ: ' + slot['engine'])


def protect(text):
    tags = []
    def rep(m):
        tags.append(m.group(0))
        return '⟦%d⟧' % len(tags)
    return TAG.sub(rep, text), tags


def restore(text, tags):
    found = sorted(int(x) for x in PH.findall(text))
    if found != list(range(1, len(tags) + 1)):
        return None
    return PH.sub(lambda m: tags[int(m.group(1)) - 1], text)


def parse_numbered(text):
    out = {}
    for m in re.finditer(r'^\s*\[(\d+)\]\s*(.+?)\s*$', text.replace('```', ''), re.M):
        out[int(m.group(1))] = m.group(2)
    return out


def headers_of(ws):
    hdr = [c.value for c in ws[1]]
    h = {x: i + 1 for i, x in enumerate(hdr) if x}
    return h


def key_row(ws, r, h):
    return (ws.cell(r, h['Mã loại (kỹ thuật)']).value or '', ws.cell(r, h['Người nói (JP)']).value or '',
            ws.cell(r, 2).value or '')


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    load_env()
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    ap = argparse.ArgumentParser()
    ap.add_argument('--xlsx', default=cfg['workbook'])
    ap.add_argument('--sheet', default='all', help='all (mặc định) | tên nhóm như "alice 1"')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--batch', type=int, default=0)
    ap.add_argument('--engine', default='auto', help='auto | gemini | groq | fake')
    a = ap.parse_args()

    keys = {'gemini': 'GEMINI_API_KEY', 'groq': 'GROQ_API_KEY'}
    if a.engine == 'fake':
        slots = [{'engine': 'fake', 'model': 'fake', 'interval': 0, 'batch': 10}]
    else:
        slots = [dict(s) for s in cfg['slots'] if os.environ.get(keys.get(s['engine'], ''), '') and a.engine in ('auto', s['engine'])]
    if not slots:
        sys.exit('Chưa có khoá API (GEMINI_API_KEY / GROQ_API_KEY). Xem .env.example.')
    for s in slots:
        s.update(next_ok=0.0, dead=False, batch=a.batch or s.get('batch', 10))

    path = os.path.join(HERE, a.xlsx)
    print('đang mở', path, flush=True)
    wb = openpyxl.load_workbook(path)
    if xungho.SHEET in wb.sheetnames:
        names = xungho.Names.from_sheet(wb[xungho.SHEET])
    else:
        names = xungho.Names.from_csv(os.path.join(HERE, cfg.get('names_table', 'xung_ho.csv')))

    # bản dịch đã có ở các sheet khác (cùng khoá) -> dùng lại
    known = {}
    for name in wb.sheetnames:
        if name in ('TOC', 'Huong_dan'):
            continue
        ws = wb[name]
        h = headers_of(ws)
        if 'Mã loại (kỹ thuật)' not in h:
            continue
        for r in range(2, ws.max_row + 1):
            v = ws.cell(r, 3).value
            if v and str(v).strip() and ws.cell(r, 1).value != 'speaker':
                known.setdefault(key_row(ws, r, h), str(v))

    if a.sheet == 'all':
        sheets = [ws for ws in wb.worksheets
                  if ws.title not in ('TOC', 'Huong_dan', xungho.SHEET)
                  and 'Mã loại (kỹ thuật)' in headers_of(ws)]
    else:
        sheets = sheetdata.group_sheets(wb, a.sheet)
    if not sheets:
        sys.exit('Không có sheet nào để dịch (%s)' % a.sheet)
    print('sẽ dịch %d sheet: %s' % (len(sheets), ', '.join(ws.title for ws in sheets[:6]) + (' ...' if len(sheets) > 6 else '')), flush=True)
    debug = set(['message-kw', 'mes']) if cfg.get('debug_skip', True) else set()
    guide = '; '.join('%s' % x for x in [
        'Japanese adult-free mystery visual novel; keep the tone of the original',
        'Names and genders are fixed by the glossary',
        'Keep [name-w] and [name-b] exactly (player name)',
        'Keep \\n (line break) exactly'])
    glossary = '; '.join('%s = %s (%s)' % (jp, en, g.lower() or 'unknown') for jp, en, g in names.rows)

    work, reused, untouched = [], 0, 0
    for ws in sheets:
        h = headers_of(ws)
        for r in range(2, ws.max_row + 1):
            rid = ws.cell(r, 1).value
            if not rid or rid == 'speaker':
                continue
            jp = ws.cell(r, 2).value
            cur = ws.cell(r, 3).value
            if cur and str(cur).strip():
                continue
            if not jp:
                continue
            kind = ws.cell(r, h['Mã loại (kỹ thuật)']).value
            k = key_row(ws, r, h)
            if k in known:
                ws.cell(r, 3).value = known[k]
                reused += 1
                continue
            if kind in debug:
                untouched += 1
                continue
            work.append((ws, h, r, k, jp, kind))
    if a.limit:
        work = work[:a.limit]
    print('%d sheet | dòng dùng lại từ sheet khác: %d | bỏ qua (gỡ lỗi): %d | cần dịch: %d' % (
        len(sheets), reused, untouched, len(work)), flush=True)

    items = []
    for ws, h, r, k, jp, kind in work:
        spk = ws.cell(r, h['Người nói (JP)']).value or ''
        spk_en = ws.cell(r, h['Người nói (EN, tham khảo)']).value or ''
        prot, tags = protect(jp)
        prot = prot.replace('\n', ' ')
        info = names.info(spk) if spk else None
        who = ('%s, %s' % (info[0], info[1].lower() or 'unknown gender')) if info else (spk_en or 'narration')
        items.append({'ws': ws, 'row': r, 'key': k, 'jp': jp, 'kind': kind, 'tags': tags, 'prot': prot,
                      'who': who, 'spk': spk, 'tries': 0})
    queue = collections.deque(items)
    lock = threading.Lock()
    log = open(os.path.join(HERE, 'logs', 'translate_%s.log' % a.sheet.replace(' ', '_')), 'a', encoding='utf-8')
    failed = []
    state = {'done': 0, 'batches': 0, 'inflight': 0}
    save_every = cfg.get('save_every', 5)

    def save(note=''):
        tmp = path + '.tmp'
        try:
            wb.save(tmp)
            os.replace(tmp, path)
            print('  đã lưu Excel %s (%d dòng mới)' % (note, state['done']), flush=True)
        except PermissionError:
            print('  ! không ghi được Excel (đang mở?). Đóng Excel rồi chạy lại.', flush=True)

    def finish(it, out, model):
        restored = restore(out, it['tags'])
        if restored is None:
            return None
        text = rules.apply_rules(restored, cfg.get('rules', {}))
        text, _ = names.fix_variants(it['jp'], text)
        notes = ['MT:' + model]
        for p in names.check(it['jp'], text):
            notes.append('KT tên: ' + p)
        if cfg.get('pronoun_fix', True):
            g = names.gender(it['spk']) if it['spk'] else ''
            text, pn = xungho.pronoun_check(it['jp'], text, g)
            notes += pn
        return text, notes

    def requeue(batch, front=True):
        for it in (reversed(batch) if front else batch):
            (queue.extendleft if front else queue.extend)([it])

    def worker(slot):
        from openpyxl.styles import PatternFill
        while True:
            with lock:
                if slot['dead']:
                    return
                if not queue:
                    if state['inflight'] == 0:
                        return
                    batch = None
                else:
                    batch = [queue.popleft() for _ in range(min(slot['batch'], len(queue)))]
                    state['inflight'] += 1
            if batch is None:
                time.sleep(1)
                continue
            lines = '\n'.join('[%d] (speaker: %s) | %s' % (i + 1, it['who'], it['prot']) for i, it in enumerate(batch))
            user = 'GLOSSARY: ' + glossary[:1500] + '\nLINES:\n' + lines
            sysmsg = SYSTEM.format(glossary=glossary[:1500], guide=guide)
            try:
                out = llm_call(slot, sysmsg, user)
                if LEAK.search(out):
                    raise Transient('bản dịch lẫn prompt')
                parsed = {k: rules.strip_echo(v) for k, v in parse_numbered(out).items()}
                with lock:
                    for i, it in enumerate(batch, start=1):
                        res = finish(it, parsed.get(i, ''), slot['model']) if i in parsed else None
                        if res is None:
                            it['tries'] += 1
                            if it['tries'] < 2:
                                queue.append(it)
                            else:
                                failed.append(it)
                                log.write('LỖI %s | %s\n' % (it['row'], it['jp']))
                            continue
                        text, notes = res
                        it['ws'].cell(it['row'], 3).value = text
                        it['ws'].cell(it['row'], 6).value = '; '.join(notes)
                        if any(n.startswith('KT') for n in notes):
                            it['ws'].cell(it['row'], 6).fill = PatternFill('solid', fgColor='FADBD8')
                        state['done'] += 1
                    state['batches'] += 1
                    state['inflight'] -= 1
                    print('lô %d (%s/%s): %d dòng, tổng %d' % (state['batches'], slot['engine'], slot['model'], len(batch), state['done']), flush=True)
                    if state['batches'] % save_every == 0:
                        save('sau lô %d' % state['batches'])
                time.sleep(slot['interval'])
            except Rate as e:
                with lock:
                    queue.extendleft(reversed(batch))
                    state['inflight'] -= 1
                print('  %s chờ %.0fs (giới hạn tốc độ)' % (slot['model'], min(e.wait, 120)), flush=True)
                time.sleep(min(e.wait, 120))
            except (Daily, Fatal) as e:
                with lock:
                    queue.extendleft(reversed(batch))
                    state['inflight'] -= 1
                    slot['dead'] = True
                print('  %s dừng: %s' % (slot['model'], str(e)[:150]), flush=True)
                return
            except Transient as e:
                with lock:
                    for it in batch:
                        it['tries'] += 1
                        if it['tries'] >= 3:
                            failed.append(it)
                            log.write('LỖI %s | %s | %s\n' % (it['row'], it['jp'], str(e)[:80]))
                        else:
                            queue.appendleft(it)
                    state['inflight'] -= 1
                print('  lỗi tạm thời (%s): %s' % (slot['model'], str(e)[:120]), flush=True)
                time.sleep(5)

    threads = [threading.Thread(target=worker, args=(s,), daemon=True) for s in slots]
    for th in threads:
        th.start()
    try:
        while any(th.is_alive() for th in threads):
            time.sleep(0.5)
    except KeyboardInterrupt:
        print('bạn đã dừng (Ctrl+C); các ô đã dịch sẽ được lưu', flush=True)
        for s in slots:
            s['dead'] = True
    with lock:
        save('cuối')
    if failed:
        print('%d dòng không dịch được (ghi ở logs/translate_%s.log)' % (len(failed), a.sheet), flush=True)
    if queue:
        print('Còn %d dòng chưa dịch (hết hạn mức hoặc bị dừng). Chạy lại lệnh này để dịch tiếp.' % len(queue), flush=True)
    print('xong: dịch %d dòng trong lần chạy này' % state['done'], flush=True)


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'logs'), exist_ok=True)
    main()
