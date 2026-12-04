"""Build bản patch từ Alice_EN.xlsx ra dist/ :  dist/MG, dist/raw (từ sheet "alice 1") và dist/FD (từ sheet "alice 2").
Mỗi thư mục dist là bản copy đầy đủ của thư mục script gốc, chỉ thay phần chữ đã dịch.
Dùng:  python build.py              build cả hai sheet
       python build.py --sheet "alice 2" build một sheet
Ô trống -> giữ chữ gốc JP. Ô có thẻ [name-w]/[name-b] sai số lượng so với gốc -> giữ JP và ghi log."""
import csv, argparse, collections, json, os, re, shutil, sys, unicodedata
import openpyxl
import fontfix
import qui
import rules
import sheetdata

HERE = os.path.dirname(os.path.abspath(__file__))
_CFG = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
WRAP_W = _CFG.get('wrap_width', 42)
MAX_LINES = _CFG.get('max_lines', 3)
# ký tự font game không có -> ký tự thay (config "char_map" ghi đè); ký tự khác thiếu glyph thì bỏ dấu (NFKD), không được thì báo
CHAR_MAP = {'\u2014': '\u2015', '\u2011': '-', '\u3000': ' ', '\ufe57': '!'}
CHAR_MAP.update(_CFG.get('char_map', {}))
NAMES = {}                      # tên người nói JP -> EN (names.csv)
GLYPH = None                    # hàm kiểm tra font.fnt có glyph hay không (None = không có font để kiểm)
CHAR_LOG = collections.Counter()   # (ký tự gốc, ký tự thay hoặc '?') -> số lần


def load_glyphs():
    path = os.path.join(HERE, 'source', 'game', 'romfs', 'font.fnt')
    if not os.path.isfile(path):
        return None
    f = fontfix.Font(open(path, 'rb').read())

    def has(cp):
        o = f.cell_at(cp)
        return o is not None and any(f.d[o:o + fontfix.CELL])
    return has


def fix_chars(t):
    """Thay ký tự font không vẽ được: bảng CHAR_MAP trước, rồi bỏ dấu (é -> e) nếu font có chữ gốc."""
    out = []
    for ch in t:
        new = CHAR_MAP.get(ch)
        if new is None and GLYPH and ord(ch) >= 0x80 and not GLYPH(ord(ch)):
            base = ''.join(c for c in unicodedata.normalize('NFKD', ch) if not unicodedata.combining(c))
            new = base if base and all(c == ' ' or GLYPH(ord(c)) for c in base) else '?'
        if new is None:
            out.append(ch)
            continue
        if new != '?':
            out.append(new)
        else:
            out.append(ch)                              # không có cách thay: giữ nguyên, ghi vào báo cáo
        if new != ch:
            CHAR_LOG[(ch, new)] += 1
    return ''.join(out)


def load_translations(path, group):
    """Gom bản dịch của mọi sheet trong nhóm (alice 1 01, alice 1 02, ...)."""
    wb = openpyxl.load_workbook(path, read_only=True)
    out, flags = {}, {}
    for name in wb.sheetnames:
        if not (name == group or re.fullmatch(re.escape(group) + r' \d{2}', name)):
            continue
        ws = wb[name]
        it = ws.iter_rows(values_only=True)
        hdr = next(it)
        h = {x: i for i, x in enumerate(hdr) if x}
        for row in it:
            if not row or not row[0] or row[0] == 'speaker':
                continue
            tr = row[h['Bản dịch tiếng Anh']] if 'Bản dịch tiếng Anh' in h else row[2]
            jp = row[1]
            kind = row[h['Mã loại (kỹ thuật)']] if 'Mã loại (kỹ thuật)' in h else None
            spk = row[h['Người nói (JP)']] if 'Người nói (JP)' in h else ''
            if not kind or not jp:
                continue
            if tr is not None and str(tr).strip():
                out[(kind, spk or '', jp)] = str(tr).replace('\r\n', '\n').replace('\n', '\\n').strip()
            if row[5]:
                flags[(kind, spk or '', jp)] = str(row[5])
    wb.close()
    return out, flags


def load_extra(path):
    """extra_translations.csv (kind,speaker,jp,en,note) -> {(kind, speaker, jp): en}. Dòng game ghép bằng (str-append ...)
    mà sheet chưa có; bản dịch trong sheet (nếu có) được ưu tiên hơn file này."""
    out = {}
    if not os.path.isfile(path):
        return out
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.reader(f):
            if len(row) >= 4 and row[0].strip() and row[0] != 'kind' and not row[0].startswith('#') and row[3].strip():
                out[(row[0].strip(), row[1].strip(), row[2])] = row[3].strip()
    return out


def tags_ok(jp, tr):
    for t in ('[name-w]', '[name-b]'):
        if jp.count(t) != tr.count(t):
            return False
    return True


def process_folder(src, dst, tr, log):
    files = sorted(os.listdir(src))
    if os.path.exists(dst):
        shutil.rmtree(dst)
    os.makedirs(dst)
    stats = {'occ': 0, 'translated': 0, 'untranslated': 0, 'bad_tag': 0, 'files': 0, 'speakers': 0, 'spk_missing': {}}
    untr = {}
    for f in files:
        sp, dp = os.path.join(src, f), os.path.join(dst, f)
        if os.path.isdir(sp) or f.endswith('.bak') or '~' in f:
            continue                                  # thư mục .svn và file backup không đưa vào bản patch
        if f.endswith('.qui') and not sheetdata.is_skipped(f):
            occs, _ = qui.extract_file(sp)
            all_before, _ = qui.extract_file(sp, require_jp=False)
            edits = []
            for o in occs:
                stats['occ'] += 1
                k = sheetdata.key_of(o)
                if k not in tr:
                    stats['untranslated'] += 1
                    untr[k] = untr.get(k, 0) + 1
                    continue
                t = fix_chars(rules.strip_echo(tr[k]).replace('\\"', '"'))   # gỡ tiền tố prompt nếu model lỡ lặp lại, \" (dấu bị escape) -> ", rồi thay ký tự thiếu glyph
                if o['kind'] in sheetdata.MSG_KINDS:
                    if _CFG.get('quote_speech', True):           # lời thoại JP 「…」 -> "…" (engine đổi thành “ ”), dấu " bên trong -> ‘ ’
                        jp = o['jp'].replace('\\n', '').strip(' \u3000')
                        if jp[:1] in '「｢' and jp[-1:] in '」｣':
                            t = qui.quote_speech(t, _CFG.get('nested_quotes', 'curly'))
                    elif _CFG.get('strip_speech_quotes', True):      # không bọc: bỏ dấu " ngoài còn sót ở lời thoại JP 「…」
                        jp = o['jp'].replace('\\n', '').strip(' \u3000')
                        if jp[:1] in '「｢' and jp[-1:] in '」｣':
                            t = qui.unquote_speech(t)
                    if WRAP_W > 0:
                        t, nlines = rules.wrap(t, WRAP_W)
                        if nlines > MAX_LINES:
                            log.append('QUÁ %d DÒNG %s:%d | %s' % (MAX_LINES, f, o['line'], t[:100]))
                    if not tags_ok(o['jp'], t):
                        stats['bad_tag'] += 1
                        log.append('THẺ SAI %s:%d | %s' % (f, o['line'], t[:120]))
                        continue
                    code = qui.render_message(t)
                else:
                    code = '"' + qui.escape_inner(t) + '"'
                edits.append((o['start'], o['end'], code))
                stats['translated'] += 1
            if NAMES:                                    # tên người nói 'ký-hiệu -> "English"; ô sheet cho tên dạng chuỗi được ưu tiên
                sp_edits, miss = qui.speaker_edits(sp, NAMES, {e[0] for e in edits})
                edits += sp_edits
                stats['speakers'] += len(sp_edits)
                for k2, v in miss.items():
                    stats['spk_missing'][k2] = stats['spk_missing'].get(k2, 0) + v
            if edits:
                data = qui.apply_edits(sp, edits)
                open(dp, 'wb').write(data)
                after, _ = qui.extract_file(dp, require_jp=False)   # đọc lại file vừa ghi để kiểm tra
                ka = [a['kind'] for a in after if a['kind'] != 'speaker_label']      # tên người nói đổi từ 'ký-hiệu sang chuỗi nên bỏ qua
                kb = [o['kind'] for o in all_before if o['kind'] != 'speaker_label']
                if ka != kb:
                    raise SystemExit('LỖI build %s: đọc lại được %d lệnh, lẽ ra %d' % (f, len(ka), len(kb)))
            else:
                shutil.copy2(sp, dp)
            stats['files'] += 1
        else:
            shutil.copy2(sp, dp)
    return stats, untr


def main():
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    ap = argparse.ArgumentParser()
    ap.add_argument('--xlsx', default=cfg['workbook'])
    ap.add_argument('--sheet')
    a = ap.parse_args()
    xlsx = os.path.join(HERE, a.xlsx)
    if not os.path.exists(xlsx):
        sys.exit('Chưa có %s. Chạy MAKE_WORKBOOK.bat trước.' % a.xlsx)
    os.makedirs(os.path.join(HERE, 'logs'), exist_ok=True)
    global NAMES, GLYPH
    NAMES = qui.load_names(os.path.join(HERE, cfg.get('speaker_names', 'names.csv')))
    GLYPH = load_glyphs()
    print('tên người nói: %d dòng trong %s; kiểm glyph: %s' % (len(NAMES), cfg.get('speaker_names', 'names.csv'),
                                                              'có font.fnt' if GLYPH else 'KHÔNG có source/game/romfs/font.fnt (bỏ qua)'), flush=True)
    if GLYPH:
        for jp, en in NAMES.items():
            bad = [c for c in en if c != ' ' and not GLYPH(ord(c))]
            if bad:
                print('  tên "%s" có ký tự không có glyph: %s' % (en, ' '.join(bad)), flush=True)
    out_root = os.path.join(HERE, cfg.get('out_dir', 'dist'))
    os.makedirs(out_root, exist_ok=True)
    report = open(os.path.join(HERE, 'logs', 'build_report.txt'), 'w', encoding='utf-8')
    for g in cfg['groups']:
        if a.sheet and g['sheet'] != a.sheet:
            continue
        tr, flags = load_translations(xlsx, g['sheet'])
        extra = load_extra(os.path.join(HERE, cfg.get('extra_translations', 'extra_translations.csv')))
        used = [k for k in extra if k not in tr]
        for k in used:
            tr[k] = extra[k]
        print('%s: %d dòng đã dịch (+%d từ extra_translations.csv)' % (g['sheet'], len(tr) - len(used), len(used)), flush=True)
        for t in g['targets']:
            src = os.path.join(HERE, t['source'])
            if not os.path.isdir(src):
                sys.exit('Thiếu thư mục nguồn %s' % t['source'])
            dst = os.path.join(out_root, t['folder'])
            log = []
            stats, untr = process_folder(src, dst, tr, log)
            line = ('%s (%s): %d lệnh thoại, đã dịch %d, chưa dịch %d, lỗi thẻ %d, %d file, %d tên người nói đã thay' %
                    (t['folder'], g['sheet'], stats['occ'], stats['translated'], stats['untranslated'], stats['bad_tag'], stats['files'],
                     stats['speakers']))
            print(line, flush=True)
            report.write(line + '\n')
            for entry in log:
                report.write('   ' + entry + '\n')
            with open(os.path.join(HERE, 'logs', 'untranslated_%s.txt' % t['folder']), 'w', encoding='utf-8') as f:
                for (kind, spk, jp), n in sorted(untr.items(), key=lambda x: -x[1]):
                    f.write('%s\t%s\t%s\t%d\n' % (kind, spk, jp, n))
            with open(os.path.join(HERE, 'logs', 'untranslated_speakers_%s.txt' % t['folder']), 'w', encoding='utf-8') as f:
                for name, n in sorted(stats['spk_missing'].items(), key=lambda x: -x[1]):
                    f.write('%s\t%d\n' % (name, n))
            if stats['spk_missing']:
                print('  tên người nói chưa có trong names.csv: %s (xem logs\\untranslated_speakers_%s.txt)' %
                      (', '.join('%s x%d' % x for x in list(stats['spk_missing'].items())[:6]), t['folder']), flush=True)
            kt = [k for k, v in flags.items() if 'KT' in v]
            report.write('   dòng cần kiểm tra (KT): %d\n' % len(kt))
    report.close()
    with open(os.path.join(HERE, 'logs', 'char_report.txt'), 'w', encoding='utf-8') as f:
        f.write('ký tự thay khi build (font game không vẽ được ký tự gốc); dấu ? = chưa có cách thay, ký tự giữ nguyên\n')
        for (ch, new), n in CHAR_LOG.most_common():
            f.write('U+%04X %s -> %s\t%d\n' % (ord(ch), ch, new, n))
    with open(os.path.join(HERE, 'logs', 'quote_report.txt'), 'w', encoding='utf-8') as f:
        f.write('lời thoại 「…」 mà quote_speech để nguyên (dấu trong bản dịch lệch hoặc nhiều đoạn thoại): %d\n' % len(qui.QUOTE_LOG))
        for why, text in qui.QUOTE_LOG:
            f.write('%s | %s\n' % (why, text[:140]))
    print('dấu ngoặc: %d câu lời thoại để nguyên (logs\\quote_report.txt)' % len(qui.QUOTE_LOG), flush=True)
    unresolved = [(c, n) for (c, new), n in CHAR_LOG.items() if new == '?']
    if CHAR_LOG:
        print('ký tự đã thay: %s' % ', '.join('%s->%s x%d' % (c, nw, n) for (c, nw), n in CHAR_LOG.most_common(8)), flush=True)
    if unresolved:
        print('CẢNH BÁO: %d ký tự font không có và chưa có cách thay (logs\\char_report.txt)' % len(unresolved), flush=True)
    print('xong. Xem dist\\ và logs\\build_report.txt', flush=True)


if __name__ == '__main__':
    main()
