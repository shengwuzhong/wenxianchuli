# -*- coding: utf-8 -*-
"""俄语/法语文献本地提取器（沙箱内可跑，不依赖外部 OCR 服务）。

流程：PDF -> pypdfium2 字符级 bbox -> 行聚类 -> 分栏判定 -> 段落合并
     -> 标题/作者识别(字号) -> 逐页 Markdown + 块级 JSON + 异常报告。

用法:
  python tools/rufr_extract.py <pdf> <out_dir> [--lang fr|ru]

输出:
  <out_dir>/<stem>.md        逐页结构化正文(页码/段落/标题)
  <out_dir>/<stem>.blocks.json  块级明细(页/栏/行/字号/bbox, 供核对)
  <out_dir>/<stem>.report.txt   提取质量与异常标注
"""
import io
import json
import os
import re
import sys
import unicodedata
from collections import Counter

import pypdfium2 as pdfium

# ---------- 文字统计 ----------
def _cls(c):
    if '\u0400' <= c <= '\u04FF':
        return 'cyr'
    if c.isascii() and c.isalpha():
        return 'lat'
    if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff':
        return 'cjk'
    if c.isdigit():
        return 'num'
    return 'oth'


def _garbage_ratio(t):
    """乱码代理: 替换符/私用区/未定义码位/控制符 占比。"""
    if not t:
        return 0.0
    bad = sum(1 for c in t if c == '\ufffd' or unicodedata.category(c) in ('Co', 'Cn', 'Cs')
              or (ord(c) < 32 and c not in '\n\r\t'))
    return bad / len(t)


# ---------- 字符 -> 行 ----------
def page_chars(page):
    tp = page.get_textpage()
    n = tp.count_chars()
    H = page.get_height()
    W = page.get_width()
    out = []
    for i in range(n):
        ch = tp.get_text_range(i, 1)
        # pypdfium 会把 PDF 的行/段分隔符当作伪字符返回(内容含 \r\n)，bbox 常为整页，必须丢弃
        if not ch or ch in ('\r', '\n', '\r\n', '\n\r'):
            continue
        try:
            l, b, r, t = tp.get_charbox(i)
        except Exception:
            continue
        if r <= l or t <= b:
            # 零宽字符(空格常有)给最小宽度, 保留用于分词间隔
            r = l + max(0.5, (t - b) * 0.25)
        out.append({'c': ch, 'x0': l, 'x1': r, 'y0': H - t, 'y1': H - b})
    return out, W, H


def _clean(t):
    """单行文本清理: 连字断词替换符、字距伪影空格、多余空白。"""
    t = t.replace('\ufffd', '-')  # U+FFFE 是行尾断点标记, 保留给 _join_lines 消费
    t = re.sub(r'-\s+(?=[a-zà-ÿа-яёA-ZÀ-ÝА-ЯЁ])', '', t)   # 'appre- nants' -> 'apprenants'
    t = re.sub(r'(?<=\d)[\s\u00a0\u2000-\u200f\u202f\u205f\u3000]+(?=\d)', '', t)   # '3 1' -> '31'
    t = re.sub(r'(?<=\d)[\s\u00a0\u2000-\u200f\u202f\u205f\u3000]+-\s*(?=\d)', '-', t)
    t = re.sub(r'(?<=\d)\s+-\s*(?=\d)', '-', t)
    t = re.sub(r'\s+(?=[,.;])', '', t)          # 'слово .' -> 'слово.' ; 法文 , . 前无空格
    t = re.sub(r'\s{2,}', ' ', t)
    return t.strip()


def to_lines(chars):
    """按垂直重叠聚类成行; 行内按 x 排序, 保留空格重建。"""
    if not chars:
        return []
    hs = [c['y1'] - c['y0'] for c in chars if c['y1'] > c['y0']]
    if not hs:
        return []
    hs.sort()
    mh = hs[len(hs) // 2] or 8.0
    chars = sorted(chars, key=lambda c: ((c['y0'] + c['y1']) / 2.0, c['x0']))
    lines = []
    cur = []
    cur_mid = None
    for c in chars:
        mid = (c['y0'] + c['y1']) / 2.0
        if cur_mid is None or abs(mid - cur_mid) <= 0.55 * mh:
            cur.append(c)
            cur_mid = mid if cur_mid is None else (cur_mid * (len(cur) - 1) + mid) / len(cur)
        else:
            lines.append(cur)
            cur = [c]
            cur_mid = mid
    if cur:
        lines.append(cur)

    rows = []
    for ln in lines:
        ln.sort(key=lambda c: c['x0'])
        # 同一 y 带内可能并排多个文本块(首页题名/刊名/作者/机构)：大水平间隔处切成独立块
        segs = []
        cur = [ln[0]]
        for prev, c in zip(ln, ln[1:]):
            if c['x0'] - prev['x1'] > 2.2 * mh:
                segs.append(cur)
                cur = [c]
            else:
                cur.append(c)
        segs.append(cur)
        for seg in segs:
            parts = []
            prev = None
            for c in seg:
                if prev is not None:
                    gap = c['x0'] - prev['x1']
                    if gap > 0.30 * mh and not parts[-1].endswith(' '):
                        parts.append(' ')
                parts.append(c['c'])
                prev = c
            text = ''.join(parts).strip()
            if not text:
                continue
            rows.append({
                'text': text,
                'x0': min(c['x0'] for c in seg),
                'x1': max(c['x1'] for c in seg),
                'y0': min(c['y0'] for c in seg),
                'y1': max(c['y1'] for c in seg),
                'h': (max(c['y1'] for c in seg) - min(c['y0'] for c in seg)),
                'nchar': len(text),
            })
    return rows


def split_columns(rows, W):
    """双栏判定: 版心中缝 12% 区域字符密度低, 且两侧行数均 >=3。"""
    if len(rows) < 10:
        return [rows]
    mid_l, mid_r = W * 0.44, W * 0.56
    left = [r for r in rows if r['x1'] <= mid_r]
    right = [r for r in rows if r['x0'] >= mid_l]
    crossing = [r for r in rows if r['x0'] < mid_l and r['x1'] > mid_r]
    if len(crossing) > 0.35 * len(rows):
        return [rows]  # 跨栏行多 -> 单栏
    spans_mid = [r for r in rows if r['x0'] < mid_r and r['x1'] > mid_l]
    if len(left) >= 3 and len(right) >= 3 and len(spans_mid) <= 0.2 * len(rows):
        return [left, right]
    return [rows]


def _join_lines(lines):
    """按行拼接: 行尾 U+FFFE 表示 PDF 在此换行, 若下行小写则视为同词续接。"""
    out = lines[0]
    for nxt in lines[1:]:
        if out.endswith('\ufffe'):
            out = out[:-1]
            if nxt[:1].islower():
                out = out[:-1] + nxt if out.endswith('-') else out + nxt
            else:
                out = out + ' ' + nxt
        else:
            out = out + ' ' + nxt
    return out.replace('\ufffe', '')


def merge_paragraphs(rows, front_page=False):
    """行 -> 段: 行距显著增大 / 行首缩进 时切段。
    front_page: 首页刊头区的短行/大字号行各自独立成段。"""
    if not rows:
        return []
    hs = sorted(r['h'] for r in rows)
    mh = hs[len(hs) // 2] or 10.0
    paras = []
    buf = []
    prev = None
    for idx, r in enumerate(rows):
        standalone = False
        if front_page and idx < 16:
            # 首页刊头区: 短行(题名/作者/机构/УДК/DOI)与大字号行各自独立, 不并入正文段
            if (r['nchar'] <= 30 or r['h'] >= 1.15 * mh
                    or re.search(r'(?i)@|issn|doi|удк|reçu|ключевые|mots-clés', r['text'])):
                standalone = True
        if standalone:
            if buf:
                paras.append(_join_lines(buf).strip())
                buf = []
            paras.append(r['text'].strip())
            prev = r
            continue
        if prev is not None:
            gap = r['y0'] - prev['y1']
            if gap > 0.75 * mh and buf:
                paras.append(_join_lines(buf).strip())
                buf = []
        buf.append(r['text'])
        prev = r
    if buf:
        paras.append(_join_lines(buf).strip())
    # 连字符断词合并
    out = []
    for p in paras:
        p = _clean(p)
        if p:
            out.append(p)
    return out


REF_HEAD = re.compile(r'(?i)^\s*(?:\u041b\u0438\u0442\u0435\u0440\u0430\u0442\u0443\u0440\u0430|\u0421\u043f\u0438\u0441\u043e\u043a\s+\u043b\u0438\u0442\u0435\u0440\u0430\u0442\u0443\u0440\u044b|\u0411\u0438\u0431\u043b\u0438\u043e\u0433\u0440\u0430\u0444\u0438\u044f|References|Bibliography|R\u00e9f\u00e9rences|Bibliographie)\s*[:.]?\s*$')


def merge_with_ref(rows, front_page=False):
    """参考文献区: 头之后每行独立成条, 不与正文段落合并。"""
    ri = None
    for i, r in enumerate(rows):
        if REF_HEAD.match(r['text']):
            ri = i
            break
    if ri is None:
        return merge_paragraphs(rows, front_page)
    tail = []
    for r in rows[ri + 1:]:
        t = r['text']
        if not t:
            continue
        if tail and tail[-1].endswith('-') and t[:1].islower():
            tail[-1] = tail[-1][:-1] + t
        else:
            tail.append(t)
    return merge_paragraphs(rows[:ri + 1], front_page) + tail


def page_layout(page):
    chars, W, H = page_chars(page)
    rows = to_lines(chars)
    # 页眉/页脚带(仅非首页): 单独标记, 不参与正文段落合并
    head, foot, body = [], [], []
    for r in rows:
        if r['y0'] < 0.075 * H:
            head.append(r)
        elif r['y0'] > 0.935 * H:
            foot.append(r)
        else:
            body.append(r)
    merged = []
    pending = ''
    for r in rows:
        if r['text'] in ("'", '\u2019', '\u2018', '`'):
            pending += r['text']
            continue
        if pending:
            r['text'] = pending + r['text']
            r['nchar'] = len(r['text'])
            pending = ''
        merged.append(r)
    rows = merged
    body = [r for r in body if r in rows]
    head = [r for r in head if r in rows]
    foot = [r for r in foot if r in rows]
    cols = split_columns(body, W)
    return chars, rows, cols, W, H, head, foot


def _find_title(rows_all):
    """标题: 前两页版心区(去掉页眉/页脚 banner)字号最大、长度 10-300、非纯数字的行。"""
    cands = []
    for pg, rows in rows_all[:2]:
        if not rows:
            continue
        H = max(r['y1'] for r in rows) or 1.0
        hs = sorted(r['h'] for r in rows if r['h'] > 0)
        mh = hs[len(hs) // 2] if hs else 0
        for i, r in enumerate(rows):
            if r['h'] <= 0 or r['nchar'] < 12:
                continue
            if H > 0 and (r['y0'] < 0.10 * H or r['y0'] > 0.85 * H):
                continue  # 页眉 banner / 页脚
            if mh and r['h'] < 1.12 * mh:
                continue  # 非大字号
            if re.fullmatch(r'[\d\s\.\-–—/]+', r['text']):
                continue
            if re.search(r'(?i)issn|doi|https?://|@', r['text']):
                continue
            cands.append((r['h'], pg, i, r['text'], r))
    if not cands:
        return None
    hmax = max(c[0] for c in cands)
    # 同字号档(±10%)内优先取最长的行——banner/刊名通常比正题短
    pool = [c for c in cands if c[0] >= 0.90 * hmax]
    pool.sort(key=lambda c: (-c[3].__len__(), c[1], c[2]))
    h0, pg0, i0, t0, _ = pool[0]
    rows0 = rows_all[pg0][1]
    seg = [t0]
    j = i0 + 1
    while j < len(rows0) and len(seg) < 3:
        prev_r, r = rows0[j - 1], rows0[j]
        t = r['text'].strip()
        if (r['h'] >= 0.80 * h0 and 8 <= len(t) <= 160
                and (r['y0'] - prev_r['y1']) < 2.4 * h0
                and not re.search(r'(?i)issn|doi|@|https?://|univers|универс', t)
                and not re.fullmatch(r'[\d\s\.,;:\-–—/]+', t)):
            seg.append(t)
            j += 1
        else:
            break
    return ' '.join(seg)


def _find_authors(rows, title):
    for i, r in enumerate(rows):
        if r['text'].strip() == (title or '').strip():
            for j in range(i + 1, min(i + 5, len(rows))):
                t = rows[j]['text'].strip()
                if not (3 <= len(t) <= 200):
                    continue
                if re.fullmatch(r'[\d\s\.,;:\-–—]+', t):
                    continue
                if re.search(r'(?i)issn|doi|https?://|@|universit|universidad|универс', t):
                    continue
                return t
    return None


def extract(pdf_path, out_dir, lang=None, title_override=None, author_override=None, note=None):
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(pdf_path))[0]
    pdf = pdfium.PdfDocument(pdf_path)
    npages = len(pdf)

    per_page = []
    blocks_json = []
    issues = []
    for p in range(npages):
        page = pdf[p]
        chars, rows, cols, W, H, head, foot = page_layout(page)
        raw = ''.join(c['c'] for c in chars)
        if len(raw.strip()) < 80:
            issues.append('p.%d 文本层字符极少(%d)，疑似扫描页/空白页，需人工核对或改走 OCR' % (p + 1, len(raw.strip())))
        gr = _garbage_ratio(raw)
        if gr > 0.02:
            issues.append('p.%d 疑似乱码字符占比 %.1f%%，需核对编码' % (p + 1, gr * 100))
        paras_list = []
        for ci, colrows in enumerate(cols):
            paras_list.append(merge_with_ref(colrows, front_page=(p == 0)))
        per_page.append({'page': p + 1, 'rows': rows, 'body': [r for r in rows if r not in head and r not in foot],
                         'head': [r['text'] for r in head], 'foot': [r['text'] for r in foot],
                         'cols': paras_list, 'chars': len(raw), 'W': W, 'H': H})
        blocks_json.append({
            'page': p + 1, 'width': round(W, 1), 'height': round(H, 1),
            'columns': len(cols), 'chars': len(raw), 'garbage': round(gr, 4),
            'lines': [{'t': r['text'], 'x0': round(r['x0'], 1), 'y0': round(r['y0'], 1),
                       'h': round(r['h'], 1)} for r in rows],
        })

    rows_all = [(p['page'] - 1, p['rows']) for p in per_page]
    title = title_override or _find_title(rows_all)
    authors = author_override
    if not authors and title:
        for pg, rows in rows_all[:2]:
            authors = _find_authors(rows, title)
            if authors:
                break

    # 字符集统计
    allt = ''.join(c['c'] for p in range(npages) for c in page_chars(pdf[p])[0])
    cnt = Counter(_cls(c) for c in allt)
    total = sum(v for k, v in cnt.items() if k != 'oth') or 1
    lang_guess = lang or ('ru' if cnt['cyr'] / total > 0.3 else 'fr')

    md = []
    md.append('---')
    md.append('source: %s' % os.path.basename(pdf_path))
    md.append('pages: %d' % npages)
    md.append('lang: %s' % lang_guess)
    md.append('extractor: pypdfium2-textlayer + layout-reorder (local, no OCR service)')
    md.append('---')
    md.append('')
    if title:
        md.append('# %s' % title)
    else:
        md.append('# [标题未自动识别，需人工核对 p.1]')
    if authors:
        md.append('*%s*' % authors)
    if note:
        md.append('')
        md.append('> 人工核对说明：%s' % note)
    md.append('')

    for p in per_page:
        md.append('## [p.%d]' % p['page'])
        md.append('')
        if p['head']:
            md.append('> [页眉] %s' % ' / '.join(_clean(x) for x in p['head']))
            md.append('')
        for ci, paras in enumerate(p['cols']):
            if len(p['cols']) > 1:
                md.append('<!-- column %d -->' % (ci + 1))
            for para in paras:
                md.append(para)
                md.append('')
        if p['foot']:
            md.append('> [页脚] %s' % ' / '.join(_clean(x) for x in p['foot']))
            md.append('')
        if p['chars'] < 80:
            md.append('> ⚠ 本页文本层字符过少(%d)，以下内容可能缺失，需人工核对或 OCR 补全。' % p['chars'])
            md.append('')

    md.append('---')
    md.append('## 提取质量与异常标注')
    md.append('')
    md.append('- 字符统计: 西里尔 %d / 拉丁 %d / 数字 %d / 其他 %d' % (cnt['cyr'], cnt['lat'], cnt['num'], cnt['oth']))
    md.append('- 全文有效字符: %d，共 %d 页' % (sum(p['chars'] for p in per_page), npages))
    md.append('- 分栏页: %d / %d' % (sum(1 for b in blocks_json if b['columns'] > 1), npages))
    if title_override:
        md.append('- 标题/作者: 已按 p.1 页面图像人工核对（见文首说明）')
    else:
        md.append('- 标题识别: %s' % ('自动识别（字号最大档取最长行），**需依 p.1 页面图像核对**' if title else '**失败，需人工补**'))
        md.append('- 作者行识别: %s' % ('自动识别，建议核对是否含机构/邮箱' if authors else '**未识别，需人工补**'))
    md.append('- 断词处理: 行尾 U+FFFE 断点标记已按“下行小写即续词”合并；软连字符保留原文。')
    md.append('- 参考文献: 若文本层未提供独立条目行，可能整页合并为一段，需按文末 blocks.json 行序人工切分。')
    if issues:
        md.append('- 异常项:')
        for it in issues:
            md.append('  - %s' % it)
    else:
        md.append('- 异常项: 未发现空页/乱码页')
    md.append('- 说明: 公式、表格、图注按行文本保留，未做结构化还原；跨页段落可能被页码/页眉切断。')

    text = '\n'.join(md)
    # 收尾: 合并跨段断词(U+FFFE 断点)并清除残留标记
    text = re.sub(r'-\ufffe\s*\n\s*\n\s*([a-z\u00e0-\u00ff\u0430-\u044f\u0451])', r'\1', text)
    text = re.sub(r'\ufffe\s*\n\s*\n\s*([a-z\u00e0-\u00ff\u0430-\u044f\u0451])', r'\1', text)
    text = text.replace('\ufffe', '')
    md_path = os.path.join(out_dir, stem + '.md')
    io.open(md_path, 'w', encoding='utf-8').write(text + '\n')

    bj_path = os.path.join(out_dir, stem + '.blocks.json')
    io.open(bj_path, 'w', encoding='utf-8').write(json.dumps(
        {'doc': stem, 'pages': blocks_json}, ensure_ascii=False, indent=1))

    rp_path = os.path.join(out_dir, stem + '.report.txt')
    io.open(rp_path, 'w', encoding='utf-8').write('\n'.join(
        ['doc=%s pages=%d chars=%d cyr=%d lat=%d' % (stem, npages, sum(p['chars'] for p in per_page), cnt['cyr'], cnt['lat']),
         'columns_pages=%d' % sum(1 for b in blocks_json if b['columns'] > 1),
         'title=%s' % (title or '""'),
         'authors=%s' % (authors or '""'),
         'issues=%d' % len(issues)] + ['- ' + x for x in issues]) + '\n')

    return {'doc': stem, 'pages': npages, 'md': md_path, 'title': title,
            'authors': authors, 'issues': issues, 'chars': sum(p['chars'] for p in per_page)}


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print('usage: rufr_extract.py <pdf> <out_dir> [--lang fr|ru]')
        sys.exit(2)
    lang = None
    if '--lang' in sys.argv:
        lang = sys.argv[sys.argv.index('--lang') + 1]
    def _arg(k):
        return sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    r = extract(sys.argv[1], sys.argv[2], lang, _arg('--title'), _arg('--author'), _arg('--note'))
    print(json.dumps({k: v for k, v in r.items() if k != 'md'}, ensure_ascii=False))
    print('-> ' + r['md'])
