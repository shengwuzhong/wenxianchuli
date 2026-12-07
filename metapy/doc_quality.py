# -*- coding: utf-8 -*-
"""Post-normalization document quality repair/audit.

This module deliberately works *after* front/abs/issue/refs/vertical:
it only performs conservative, deterministic repairs that are supported by
visible evidence (MinerU H1, title_en, existing author lines, page text).

It does not invent bibliographic facts.  When a field cannot be repaired it
is left as-is and a quality flag is emitted for manual review.
"""
import copy
import datetime
import io
import json
import os
import re
import unicodedata

from .ja_names import enrich_author, name_key, normalize_person_name
from .common import AUDIT_NAME, looks_like_author_line, clean_affiliations

JP = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_WS = re.compile(r"[\s\u3000]+")
_MD_HEAD = re.compile(r"^#+\s*")
_MD_MARKS = re.compile(r"(?:\*\*|__|`|~~)")
_PAGE_PREFIX = re.compile(r"^\s*\d{3,4}\s+")
_PAGE_INLINE = re.compile(r"(?<=[\u3040-\u30ff\u3400-\u9fff])1\d{2}(?=[\u3040-\u30ff\u3400-\u9fff])")
_BAD_TITLE = re.compile(
    r"^(?:CONTENTS|Journal of\b|Vol\.?\s*\d|No\.?\s*\d|Abstract\b|Keywords?\b|"
    r"References?\b|NII-Electronic\b|Copyright\b|©|ISSN\b|DOI\b|https?://|"
    r"第\s*\d+\s*回.*(?:講演|予稿)|EDITORIAL\b)",
    re.I)
_FIG_TITLE = re.compile(r"^(?:図|表|Fig\.?|Table)\s*\d", re.I)
_SUBTITLE = re.compile(r"^[―—–-].*[―—–-]$")
_BODY_TITLE = re.compile(
    r"(?:本稿では|本研究では|本研究は|本研究室では|本稿は|ここでは|以下では|"
    r"本発表では|本報告では)")
_MAGAZINE = re.compile(r"(?:コ_ヒ_ブレ_ク|コヒブレク|コーヒーブレイク|ちょっとしたエッセイ|"
                       r"私のすすめるこの一冊|エッセイ)")
_AFFIL = re.compile(
    r"(?:大学|大学院|研究科|学部|学科|専攻|研究所|研究室|センター|機構|学会|"
    r"協会|財団|会社|株式会社|病院|学校|部門|分野|グループ|プロジェクト|"
    r"委員会|部会|教授会|学府|検査技師|医療職|阪大|東大|名大|九大|北大|院工|大理|物性研|"
    r"産総研|産技研|理研|物材機構|フォトバイオ|法政|JST|NEDO)")
_NON_NAME = re.compile(
    r"(?:研究|目的|方法|結果|考察|背景|概要|要旨|論文|本稿|本文|データ|支援|"
    r"学生|今日|在り方|海水|濃度|試料|汚れ|細胞骨格|アクチン|法律|法的|課題|"
    r"現状|編集|出版|応募|募集|公募|プログラム|抄録|発表会|講演|会場|日時|主催|"
    r"連絡先|氏名|年齢|所属|締め切り|期間|対象|応募方法|電話|番号|機関名|審査|"
    r"抗ウイルス|抗腫瘍|細胞増殖|増殖|など|等|我々|近未来|医学系|人間環境|"
    r"食形態|患者|形態|場合|以上|以下|今回|近年|検討|解析|分析|評価|調査|"
    r"増加|減少|傾向|特徴|必要|可能|重要|実際|一部|多数|少数|短縮|入力|"
    r"各群|重症|軽症|症例|入院|退院|既往|主訴)")
_ELEMENTS = {"鉄", "アルミニウム", "亜鉛", "マンガン", "カドミウム", "銅",
             "鉛", "水銀", "カルシウム", "ナトリウム", "カリウム"}
_DEGREES = {"MD", "PhD", "M.D.", "Ph.D.", "Dr", "Prof", "Dr.", "Prof."}
_EN_ROLE = re.compile(r"\b(?:Student|Non-member|Member|Fellow|Professor|Doctor)\b", re.I)
_EN_AFFIL = re.compile(
    r"\b(?:Univ|University|Institute|Research|Technology|Metropolitan|Industrial|"
    r"Kinki|Sch|Fac|Agric|Natl|Resour|Center|Centre|Department|College|School|"
    r"Laboratory|Acad|Sci|Eng|Dept|Division|Faculty|"
    # (2026-11-26) 两段式机构名('Materials Engineering'/'Intelligent Metrology')
    # 在放宽长度上限后会冒充人名, 这里补全词形(旧词表只有 Sci/Eng 缩写, \b 匹配不到全词)
    r"Engineering|Sciences?|Metrology|Medicine|Hospital|Agency|Society|Association|"
    r"Corporation|Company|Office|Group|Function|Bureau|Council|Foundation)\b", re.I)
_EN_NON_NAME = re.compile(
    r"^(?:First|Second|Third|Fourth|Atomic|Energy|Damage|Compensation|Law|"
    r"Article|Figure|Table|Introduction|Conclusion|References?)$", re.I)
# (2026-11-26) 拉丁姓名形态: 恰好两段首字母大写词(名+姓)。只有这种形态才放宽
# is_person_name 的 20 字上限——日/中长行仍按 20 字挡。'Apichaya Lilavanichakul'
# (23 字, 00170_arfe) 就是被 20 字上限整串判否、再被双空格切成两个词的。
# 限死两段是实测口径: 三/四段只要放宽就会把机构名('Japan Meteorological Agency')
# 或两个作者('Junichi KUROKAWA Jun MATSUI') 粘成一条, 全库 873 篇扫下来得不偿失。
_LATIN_NAME = re.compile(r"^[A-Z][A-Za-z\-']{1,15}\s+[A-Z][A-Za-z\-']{1,20}$")
# 编辑部日期行('Received January Accepted February')同样满足上面的形态, 需单独挡
_EN_META = re.compile(
    r"\b(?:Received|Accepted|Published|Revised|Available|Corresponding|"
    r"Submitted|Online)\b", re.I)
_AUTHOR_MARK = re.compile(r"^[\s○◎●◦○※■□◆◇▪▫♣♠*＊\-\u2013\u2014]+")
_AUTHOR_SUP = re.compile(r"(?:\^\{[^}]*\}|\$[^$]*\$|<sup>.*?</sup>)", re.I)
_AUTHOR_TAIL = re.compile(r"\s*[（(][^（()）]{0,80}[）)]\s*$")
_AUTHOR_MARKER_TAIL = re.compile(r"\s+[A-C]\s*$")


def _read_json(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def _write_json(fp, obj):
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def _value(x):
    return x.get("value") if isinstance(x, dict) else x


def unified_pages(doc_dir):
    udir = os.path.join(doc_dir, "unified")
    if not os.path.isdir(udir):
        return []
    files = [f for f in os.listdir(udir)
             if re.match(r"page_\d+\.json$", f)]
    files.sort(key=lambda s: int(re.search(r"(\d+)", s).group(1)))
    out = []
    for f in files:
        out.append(_read_json(os.path.join(udir, f)))
    return out


def page_texts(doc_dir):
    out = []
    for p in unified_pages(doc_dir):
        out.append("\n".join(str(u.get("main_text") or u.get("text") or "")
                             for u in (p.get("unified") or p.get("units") or [])))
    return out


def raw_h1(doc_dir):
    """MinerU full.md first H1.  Returns "" when absent/unusable."""
    fp = os.path.join(doc_dir, "raw", "mineru_api", "full.md")
    if not os.path.isfile(fp):
        return ""
    try:
        with io.open(fp, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("# "):
                    return line[2:].strip()
    except OSError:
        return ""
    return ""


def raw_author_names(doc_dir):
    """Best-effort author line(s) immediately after MinerU H1.

    Only returns names that pass is_person_name(); it is a fallback for documents
    whose front stage produced no authors (English papers are common).
    """
    fp = os.path.join(doc_dir, "raw", "mineru_api", "full.md")
    if not os.path.isfile(fp):
        return []
    try:
        with io.open(fp, encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f if x.strip()]
    except OSError:
        return []
    start = None
    for i, line in enumerate(lines):
        if line.startswith("# ") and not line.startswith("## "):
            start = i + 1
            break
    if start is None:
        return []
    # (2026-11-26) 竖排 OCR 常把姓名逐字拆成独立行('市'/'沢'/'哲', 00580_mgkk 实证),
    # 逐行判 is_person_name 会因 <2 字全被拒。合并出的姓名直接入结果, 不再走 picked 的
    # "从行尾抠名"逻辑——那条路径正是「要旨行末尾汉字被当作者」的旧伤来源。
    window = []
    _run = []
    _vertical_names = []
    for line in lines[start:start + 6]:
        core = re.sub(r"<[^>]+>", "", line).strip()
        if re.fullmatch(u"[\u3400-\u9fff々〆]", core):
            _run.append(core)
            continue
        if _run:
            if len(_run) >= 2:
                _vertical_names.append("".join(_run))
            _run = []
        window.append(line)
    if _run and len(_run) >= 2:
        _vertical_names.append("".join(_run))

    picked = []
    _title_run = 0
    for line in window:
        if line.startswith("# "):
            # (2026-11-26) 日英双题时 H1 之后紧跟第二个 "# " 英文题, 那是同一篇的英题而非文章边界:
            # 跳过继续找作者(00619_jjsidre 实证, 旧逻辑在此 break 导致作者全丢);
            # 连续两个以上标题行才视为跑到下一篇。
            _title_run += 1
            if _title_run >= 2:
                break
            continue
        if line.startswith("## "):
            line = line[3:].strip()   # 69_3 author line is emitted as H2
        if re.match(r"^(?:\d+\s*[.．]|はじめに|序|背景|目的|方法|結果|考察|参考文献)", line):
            break   # section heading, not author line (29_0 实证)
        if line.startswith("<sup>") or re.match(
                r"^(?:Abstract|Received|Key\s*words?|Keywords?|DOI|Vol\.|No\.|CONTENTS|"
                r"要旨|概要|抄録|摘要|要約|キーワード|J-?STAGE|JOI\b)",
                line, re.I):
            break
        picked.append(line)
        if len(picked) >= 4:
            break

    out = []
    seen = set()
    for nm in _vertical_names:
        if is_person_name(nm):
            k = name_key(nm)
            if k not in seen:
                seen.add(k)
                out.append(nm)
    for line in picked:
        # (2026-11-26) <sup> 是作者-机构标记, 天然分隔作者: 换成逗号而非删掉
        # (00619_jjsidre 实证: '三 木 秀 一<sup>＊</sup> 栗 田 徹<sup>＊＊</sup>' 是两位作者,
        #  直接删除会把两人粘成一个 7 字串, is_person_name 判不过, 两人一起丢)
        line = re.sub(r"<sup>.*?</sup>", u"，", line, flags=re.I)
        line = re.sub(r"<[^>]+>", "", line)
        line = re.sub(r"\$[^$]*\$", "", line)
        line = line.replace("\\", "")
        line = re.sub(r"[*＊]\s*\d*$", "", line)
        line = re.sub(r"\([^()]{0,80}\)", "", line)
        line = _EN_ROLE.sub("", line)
        line = re.sub(r"[○◎●]\s*", "", line)
        # (2026-11-26) 整行本身就是合格人名时不再按双空格切分: 英文名 'Apichaya Lilavanichakul'
        # 在删除 $^{1)}$ 后常留双空格, 旧逻辑会把一个人切成 'Apichaya' + 'Lilavanichakul'
        # (00170_arfe 实证)。多人行(折叠后超 6 字)仍照旧切。
        # 尾随标点要连全角逗号一起去掉: <sup>1)</sup> 换成「，」后残留在行尾, 会让
        # 'Apichaya Lilavanichakul，'(24 字) 判否、退回切分路径。
        _whole = _WS.sub(" ", line).strip(" .,，、;；:：")
        _parts = [_whole] if is_person_name(_whole) else re.split(r"[,，;；]|\band\b|\s{2,}", line)
        for part in _parts:
            part = part.strip(" .")
            if not part:
                continue
            # (2026-11-26) 全大写短词是 OCR 切碎的罗马姓残片('IKI'/'URITA', 00619_jjsidre 实证),
            # 不是完整人名——完整罗马名要么带空格, 要么首字母大写+小写混排。
            if re.fullmatch(r"[A-Z\-']{2,7}", part):
                continue
            # (2026-11-26) 日文 OCR 字间空格('三 木 秀 一'): 只在「单字+空格」交替的形态下压缩,
            # '山田 太郎' 这类正常两段姓名不受影响; 压缩后须过姓名判据。
            if re.fullmatch(u"[\u3400-\u9fff々〆](?:[ 　][\u3400-\u9fff々〆])+", part):
                _compact = _WS.sub("", part)
                if 2 <= len(_compact) <= 6 and is_person_name(_compact):
                    part = _compact
            elif not is_person_name(part):
                _compact = _WS.sub("", part)
                if 2 <= len(_compact) <= 6 and is_person_name(_compact):
                    part = _compact
            part = re.sub(r"\b(?:MD|PhD|M\.D\.|Ph\.D\.|Dr\.?|Prof\.?)\b", "",
                          part, flags=re.I)
            # 名前の後ろに読み(こばやし かずと)が続く形を落とす
            part = re.sub(r"^([\u3400-\u9fff々〆]{1,6}\s+[\u3400-\u9fff々〆]{1,6})[\u3040-\u30ff].*$",
                          r"\1", part)
            # 所属+○名前/所属+名前の行から、末尾の日本人名だけを拾う
            # (2026-11-26) 整段本身已是合格人名时不再抠尾: '三 木 秀 一' 会被尾部正则截成 '秀 一'
            # (00619_jjsidre 实证); 抠尾只留给「所属+姓名」这类长行。
            if is_person_name(part):
                cand = part
            else:
                m = re.search(r"([\u3400-\u9fff々〆]{1,6}(?:[ 　][\u3400-\u9fff々〆]{1,6})?)$", part)
                if m and len(m.group(1).replace(" ", "")) >= 2:
                    cand = m.group(1)
                else:
                    cand = part
            cand = _WS.sub(" ", cand).strip(" .")
            toks = cand.split(" ")
            if len(toks) >= 2 and all(len(t) >= 3 and JP.search(t) for t in toks) \
                    and all(is_person_name(t) for t in toks):
                for t in toks:
                    k = name_key(t)
                    if k not in seen:
                        seen.add(k)
                        out.append(t)
                continue
            if is_person_name(cand):
                k = name_key(cand)
                if k not in seen:
                    seen.add(k)
                    out.append(cand)
                continue
            # "鈴木悠矢 西川康博" (space-separated full names) — only split when
            # both sides are >=3 chars, so "村田 知也" stays one name.
            toks = cand.split(" ")
            if len(toks) >= 2 and all(len(t) >= 3 for t in toks) \
                    and all(is_person_name(t) for t in toks):
                for t in toks:
                    k = name_key(t)
                    if k not in seen:
                        seen.add(k)
                        out.append(t)
    return out


def _latex_text(s):
    # Nested braces make a single regex unreliable (74.2: \mathbf { S m _{1-x} R }).
    s = re.sub(r"\\[A-Za-z]+\s*", "", s)
    s = s.replace("$", "")
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r"[_^]\s*", "", s)
    return s


def clean_title_text(t):
    """Return (clean_title, embedded_author, embedded_affiliation)."""
    s = str(t or "")
    s = _MD_HEAD.sub("", s)
    s = _MD_MARKS.sub("", s)
    s = _latex_text(s)
    s = re.sub(r"\s*##+\s*", " ", s)
    s = _WS.sub(" ", s).strip()
    s = _PAGE_PREFIX.sub("", s)
    s = _PAGE_INLINE.sub("", s)
    s = s.strip(" .．。")
    author = None
    affil = None
    m = re.search(r"\s+([\u3040-\u30ff\u3400-\u9fff]{2,8})\s*[（(]([^）)]{2,60})[）)]\s*$", s)
    if m:
        author, affil = m.group(1).strip(), m.group(2).strip()
        s = s[:m.start()].strip()
    else:
        # remove a trailing affiliation-only parenthetical
        m = _AUTHOR_TAIL.search(s)
        if m and _AFFIL.search(m.group(0)):
            s = s[:m.start()].strip()
    return s.strip(), author, affil


def title_is_bad(t):
    t = str(t or "").strip()
    if not t or len(t) < 5:
        return True
    if _PAGE_PREFIX.match(t):
        return True
    if _BAD_TITLE.search(t) or _FIG_TITLE.search(t) or _SUBTITLE.match(t):
        return True
    if _BODY_TITLE.search(t):
        return True
    if _MAGAZINE.search(t):
        return True
    if t.startswith("【") or "##" in t:
        return True
    if len(t) > 80 and ("。" in t or t.count("、") >= 2):
        return True
    if len(t) > 30 and re.search(r"[。！？!?]\s*$", t):
        return True
    return False


def title_is_valid(t):
    t = str(t or "").strip()
    if title_is_bad(t):
        return False
    if _looks_author_list(t):
        return False
    if re.fullmatch(r"[\d\s.,，-]+", t):
        return False
    return True


def _looks_author_list(t):
    t = str(t or "").strip()
    if re.match(r"^(?:[A-Z]\.\s*){2,}", t):
        return True
    if len(re.findall(r"\b[A-Z][a-z]+\s+[A-Z]{1,3}\b", t)) >= 2:
        return True
    return False


def _strip_trailing_parens(s):
    """Remove nested trailing parentheses, e.g. '栗栖清浩 (TOA (株))'."""
    s = s.strip()
    while s and s[-1] in "）)":
        depth = 0
        cut = -1
        for i in range(len(s) - 1, -1, -1):
            if s[i] in "）)":
                depth += 1
            elif s[i] in "（(":
                depth -= 1
                if depth == 0:
                    cut = i
                    break
        if cut <= 0:
            break
        s = s[:cut].strip()
    return s


def is_person_name(name):
    s = normalize_person_name(str(name or ""))
    if not s:
        return False
    s = _AUTHOR_SUP.sub("", s)
    s = _AUTHOR_MARK.sub("", s)
    s = _strip_trailing_parens(s)
    s = _AUTHOR_MARKER_TAIL.sub("", s).strip(" ,，、;；:：")
    if not s:
        return False
    # (2026-11-26) 20 字上限本意是挡长串 CJK 垃圾行; 拉丁姓名天然更长
    # ('Apichaya Lilavanichakul' 23 字)。仅对「名+姓」两段式拉丁形态放宽到 40。
    if len(s) > (40 if (_LATIN_NAME.match(s) and not _EN_META.search(s)) else 20):
        return False
    if s.strip(" .") in _DEGREES:
        return False
    if re.search(r"[。！？!?：:0-9]", s):
        return False
    if s in _ELEMENTS or any(e in s for e in _ELEMENTS if len(e) >= 2):
        return False
    if _AFFIL.search(s) or _NON_NAME.search(s):
        return False
    if re.match(r"^(?:第|図|表|Fig\.?|Table|http|##|\d)", s):
        return False
    if re.match(r"^[A-Z][A-Za-z.\-']+(?:\s+[A-Z][A-Za-z.\-']*){0,3}$", s):
        if _EN_NON_NAME.match(s):
            return False
        if _EN_AFFIL.search(s) or re.search(r"\b(?:et|al|Journal|Proc|Vol|No)\b", s, re.I):
            return False
        return True
    plain = _WS.sub("", s)
    if re.fullmatch(r"[\u3400-\u9fff々〆]{1,6}", plain):
        return True
    if re.fullmatch(r"[\u3400-\u9fff々〆]{1,4}[\u3040-\u30ff]{1,6}", plain):
        return True
    if re.fullmatch(r"[\u30a0-\u30ffー]{2,10}", plain):
        return True
    if re.fullmatch(r"[\u3400-\u9fff々〆]{1,6}\s+[\u3400-\u9fff々〆]{1,6}", s):
        return True
    return False


def _expand_author(name):
    s = str(name or "").strip()
    if not s:
        return []
    parts = [s]
    if len(s) > 20 or re.search(r"[,，、;；]", s):
        parts = [x for x in re.split(r"[,，、;；]", s) if x.strip()]
    out = []
    for p in parts:
        p = _AUTHOR_MARK.sub("", p)
        p = _AUTHOR_SUP.sub("", p)
        p = _AUTHOR_MARKER_TAIL.sub("", p)
        p = _strip_trailing_parens(p)
        p = p.strip(" ,，、;；:：")
        if is_person_name(p):
            out.append(p)
    return out


def repair_authors(authors, extra=()):
    out = []
    seen = set()
    for a in list(authors or []) + list(extra or []):
        if isinstance(a, dict):
            nm = a.get("name")
            base = dict(a)
        else:
            nm = a
            base = {"name": nm, "markers": [], "affiliation": None,
                    "role": None, "roman": None}
        for n in _expand_author(nm):
            k = name_key(n)
            if not k or k in seen:
                continue
            seen.add(k)
            d = dict(base)
            d["name"] = n
            d.setdefault("markers", [])
            d.setdefault("affiliation", None)
            d.setdefault("role", None)
            d.setdefault("roman", None)
            out.append(enrich_author(d))
    # Remove split fragments when a longer full name exists
    # (2021.2: "ナンダル ビカス" also produced "ナンダル"/"ビカス").
    keys = [name_key(a.get("name")) for a in out]
    kept = []
    for a, k in zip(out, keys):
        if any(k != other and k and k in other for other in keys):
            continue
        kept.append(a)
    return kept


def _looks_like_toc_page(first):
    """A page of article titles with trailing page numbers (issue contents)."""
    if not re.search(r"(?:Vol\.?|vol\.?)\s*\d", first):
        return False
    lines = [ln.strip() for ln in first.splitlines() if ln.strip()]
    numbered = [ln for ln in lines
                if len(ln) >= 12 and re.search(r"\s+\d{1,3}$", ln)]
    return len(numbered) >= 3


def _looks_like_award_page(first):
    """Award/abstract collection page: several award entries, no single title."""
    heads = first.count("研究奨励") + first.count("研究奖励")
    return heads >= 2 and ("年生" in first or "正員" in first)


def _looks_like_announcement_page(first):
    """Society notice / committee-list page, not an article."""
    return ("研究部会" in first and
            ("複写される方へ" in first or "Notice about" in first))


def detect_document_type(doc_dir, meta):
    pages = page_texts(doc_dir)
    txt = "\n".join(pages)
    first = pages[0] if pages else ""
    title = str(_value((meta or {}).get("title")) or "")
    h1 = raw_h1(doc_dir)
    head = "\n".join([title, h1])

    # TOC: only when the document head/page begins with CONTENTS/目次.
    # (70_2 contains a body word "目次" somewhere; don't classify on that.)
    if re.search(r"(?:^\s*CONTENTS\b|\bCONTENTS\b|^\s*目\s*次\s*$)", head, re.M | re.I):
        return "toc"
    _m = re.search(r"(?:^\s*CONTENTS\b|^\s*目\s*次\s*$)", first[:1200], re.M | re.I)
    if _m:
        # (2026-11-26) 論文自带小节名「目 次」(題名+著者+要旨 之后)不是目录页: 00074_jslis
        # 首页要旨段长 400 字, 之前把正文里的 目 次 当成目录页, 单篇判定翻成 toc。
        # 目录页在标记之前只有刊头/期号短行(全库 16 篇 toc 实测最长 189 字), 故以 250 字为界。
        _pre = first[:_m.start()]
        if max((len(x) for x in _pre.splitlines()), default=0) < 250:
            return "toc"

    # Program/abstract collection: require the signal in title/H1, not body prose.
    if re.search(r"(?:学会・研究会抄録|研究発表会|プログラム|Program\b)", head, re.I) \
            and re.search(r"(?:抄録|発表会|^\s*\d+[.．]\s+)", first, re.M):
        return "program"
    if re.search(r"(?:応募|募集|公募|申請要領|申請方法)", head) and \
            re.search(r"(?:締め?切り|応募期間|対象者|連絡先)", first):
        return "announcement"
    if re.search(r"(?:応募|募集|公募)", first[:600]) and \
            re.search(r"(?:締め?切り|応募期間|対象者|連絡先)", first):
        return "announcement"
    if _MAGAZINE.search(head) or _MAGAZINE.search(first[:600]):
        return "magazine"

    # Contents / award-abstract / notice pages have no single article title.
    if _looks_like_toc_page(first):
        return "toc"
    if _looks_like_award_page(first):
        return "multi_abstract"
    if _looks_like_announcement_page(first):
        return "announcement"

    # Cover/only-image page: little text on page 0 and no title at all.
    if len(first.strip()) < 200 and not head.strip():
        return "cover"

    codes = re.findall(r"\b\d{2}[A-Za-z]{2,4}-\d+\b", txt)
    if len(codes) >= 2:
        return "multi_abstract"
    return "article"


_DOC_FILENAME = re.compile(r"^(?:\d+)_(.+)_((?:19|20)\d{2})_(.+)$")
_JOURNAL_HINT = re.compile(
    r"研究|論集|学会|學會|学会誌|会誌|誌|報|ジャーナル|紀要|"
    r"Journal|Review|Bulletin|Proceedings|Studies|Letters|Quarterly|Annals", re.I)

# J-STAGE 刊代码: 文件名第二段 <seq>_<code>_... 里的 code。小写字母开头, 可带数字与点
# (ieejjournal1994 / jjsidre / pscjspe)。不含下划线 —— 目录名本来就以 _ 分段。
_JCODE = re.compile(r"^[a-z][a-z0-9.]{1,40}$")
_JSTAGE_DICT = None


def _load_jstage_dict():
    """懒加载官方刊名表(metapy/data/jstage_journals.json), 缺文件时退化为空表。

    表由 tools/jstage_dict.py 从 J-STAGE Web API 抓取:
    code -> {ja, en, issn, eissn, articles, fetched}。缺表不能让整条流水线失败,
    兜底来源本来就该"有则用, 无则跳过"。
    """
    global _JSTAGE_DICT
    if _JSTAGE_DICT is None:
        fp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "data", "jstage_journals.json")
        try:
            with io.open(fp, encoding="utf-8") as fh:
                _JSTAGE_DICT = json.load(fh)
        except (IOError, OSError, ValueError):
            _JSTAGE_DICT = {}
    return _JSTAGE_DICT


def jstage_code(doc_dir):
    """目录名里的 J-STAGE 刊代码; 不是 J-STAGE 命名(<seq>_<code>_<...>) 则 None。"""
    name = os.path.basename(os.path.normpath(doc_dir))
    parts = name.split("_")
    if len(parts) < 3 or not _JCODE.match(parts[1]):
        return None
    return parts[1]


def jstage_journal(doc_dir):
    """按刊代码取官方登记名 {ja,en,...}; 查不到返回 None。

    2026-11-30 起用于「journal 为空」的兜底: 页眉只印缩写(日消誌)或整刊不出刊名时,
    文件名里的刊代码是唯一稳定键(全库 874 篇空刊名, 764 篇由此可补)。
    """
    code = jstage_code(doc_dir)
    return _load_jstage_dict().get(code) if code else None



def filename_meta(doc_dir):
    """Weak bibliographic hints from an import name.

    Only the pattern `<seq>_<journal>_<year>_<author>` is accepted.  This is a
    fallback for old Japanese papers whose page header carries the cited work
    (e.g. 月詣和歌集) rather than the journal name; it never overwrites a
    journal that already looks like a journal.
    """
    name = os.path.basename(os.path.normpath(doc_dir))
    m = _DOC_FILENAME.match(name)
    if not m:
        return None
    journal, year = m.group(1).strip(), m.group(2)
    if not journal or not _JOURNAL_HINT.search(journal):
        return None
    return {"journal": journal, "year": year}


_YEAR_PREFIX = re.compile(r"^((?:19|20)\d{2})(?:[._-]|[A-Za-z](?=[._-]|$)|$)")


def filename_year(doc_dir):
    """Publication year from a leading `2016.91_...` / `2025S_...` token.

    This is deliberately separate from :func:`filename_meta`: a numeric
    journal directory often has no journal hint but still starts with the
    publication year.  It is a low-confidence fallback, never gold.
    """
    name = os.path.basename(os.path.normpath(doc_dir))
    m = _YEAR_PREFIX.match(name)
    if not m:
        return None
    year = int(m.group(1))
    return year if 1900 <= year <= 2100 else None


def _bad_journal(v):
    s = str(v or "").strip()
    if not s or len(s) < 2:
        return True
    if re.search(r"(?:本文は|東大理|都立大理|名大工|阪大|大学|研究科|研究所)", s):
        return True
    if s in ("本文は",):
        return True
    return False


# ---------------------------------------------------------------------------
# 2026-12-02[T-20261202-JP-JOURNAL-FP] 路线 A：会议录/予稿集名**不是刊名**
#
# 背景：J-STAGE 刊代码映射回来的「日本物理学会講演概要集」「応用物理学会学術講演会講演予稿集」
# 「Proceedings of ... Meeting」这类登记名，是**大会予稿集/講演論文集**（会场名），不是期刊。
# 295 篇冻结 gold 里 37 篇原本判 present，经人类裁决(2026-12-02)统一改判 absent_in_source，
# 抽取侧必须同步：兜底链(jstage_code / filename / journal_en)命中这些名字时**留空**。
#
# 只拦**兜底来源**：页眉 regex 抽到的同名值不动（那是"原文印了这一行"的场景，风险另计），
# 实测 gold 的 present+regex 里没有一篇是会议录名，所以这道闸门不会误伤已抽对的篇。
#
# 判据分两段，避免把真刊名砍掉：
#   日文：予稿集 / 要旨集 / 概要集 / 抄録集 / 講演集 / (講演|発表|大会|全国大会|研究発表会)論文集
#         —— 不含裸「論文集」：土木学会論文集、日本建築学会計画系論文集 是正式期刊。
#   英文：Proceedings of ... (Meeting|Conference|Congress|Symposium|Convention)、
#         Meeting/Extended Abstracts、Technical Papers of、Annual/Autumn/Spring Meeting
#         —— 不含裸 "Proceedings of"：Proceedings of the Japan Academy 是期刊。
# ---------------------------------------------------------------------------
PROCEEDINGS_JA = re.compile(
    u"予稿集|要旨集|概要集|抄録集|講演集|"
    u"(?:講演|発表|大会|全国大会|研究発表会|支部)論文集|"
    # 2026-12-03[T-20261203-JP-REFRESH] 补: 学会大会/年会/討論会/シンポジウム 这类「开会才出」的名
    # 00063/01297/01564（応用物理学会秋季学術講演会 講演予稿集）、00734（部門講演会講演論文集）、
    # 01384（大会学術講演論文集）、00043（学術大会講演要旨）、00889（学術大会誌）实证。
    # 只认「大会/年会/講演会/討論会/シンポジウム」这些**会议**词, 不认裸「論文集」（正式期刊）。
    u"学術大会|大会誌|講演予稿集|講演論文集|年会|討論会|シンポジウム|研究発表会|大会講演")
# 注意用 [\\s\\S] 而不是 [^.]：J-STAGE 登记名里带省略号
# ('Proceedings of the ... Asian Pacific Conference on Biomechanics', 01016 实证)。
PROCEEDINGS_EN = re.compile(
    u"\\bProceedings of\\b[\\s\\S]{0,80}\\b(?:Meetings?|Conferences?|Congresses|Congres|"
    u"Symposium|Symposia|Conventions?)\\b"
    u"|\\b(?:Meeting|Extended) Abstracts\\b"
    u"|\\bAbstracts of\\b[\\s\\S]{0,50}\\b(?:Meetings?|Conferences?)\\b"
    u"|\\bTechnical Papers of\\b"
    u"|\\b(?:Annual|Autumn|Spring|General)\\s+(?:Meetings?|Conferences?|Conventions?)\\b",
    re.I)
# 只对这些来源生效（兜底值，不是页面证据）
PROCEEDINGS_FALLBACK_SOURCES = ("jstage_code", "filename_fallback", "filename_prefix",
                                "journal_en_fallback", "jstage_backfill")


def is_proceedings_name(v):
    """会议录/予稿集/要旨集名 → True（路线 A 里这类值不能进 journal/journal_en）。"""
    s = str(v or "").strip()
    if not s:
        return False
    return bool(PROCEEDINGS_JA.search(s) or PROCEEDINGS_EN.search(s))


# 刊名里的**垃圾形态**：版本号（'国土地理院（東京） V0.2' 00057）、夹花括号
# （'空気調和・衛生工学会大会学術講演論文集 {' 01384）。不可能是刊名，清掉并进 audit。
# 注意**不要**加「尾部截断短词」这类规则：实测会误杀 23 个正确刊名（'… Part B' 之类）。
_JOURNAL_GARBAGE = re.compile(u"[{}]|V\\d+\\.\\d")


def journal_is_garbage(v):
    """刊名值是不是明显不是刊名（版本号 / 花括号）。判据只认这两类强信号。"""
    s = str(v or "").strip()
    return bool(s) and bool(_JOURNAL_GARBAGE.search(s))



def _record_journal_blocked(doc_dir, blocked):
    """把被拦下的刊名原值与来源写进 metadata_audit.json（诊断层，下游不消费）。

    幂等：重复跑同一篇不会堆重复条目（按 field+value 去重）。
    """
    fp = os.path.join(doc_dir, AUDIT_NAME)
    if not os.path.isfile(fp):
        return
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            audit = json.load(f)
    except (OSError, ValueError):
        return
    rec = audit.get("journal_proceedings") or {}
    items = rec.get("blocked") or []
    seen = {(x.get("field"), x.get("value")) for x in items}
    for b in blocked:
        if (b.get("field"), b.get("value")) not in seen:
            items.append(b)
    rec["blocked"] = items
    rec["policy"] = ("proceedings venue name is not a journal (T-20261202-JP-JOURNAL-FP route A); "
                     "journal/journal_en left empty, flag journal_proceedings")
    audit["journal_proceedings"] = rec
    tmp = fp + ".tmp"
    try:
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(audit, f, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
    except OSError:
        pass


def _bad_pages(v):
    s = str(v or "").strip()
    if not s:
        return False
    m = re.fullmatch(r"(\d{4})\s*[-–—]\s*(\d{4})", s)
    if m and m.group(1) == m.group(2):
        return True
    if m and int(m.group(2)) - int(m.group(1)) > 300:
        return True
    return False


def repair_metadata(meta, doc_dir):
    """Conservative post-normalization repair.  Returns (new_meta, info)."""
    out = copy.deepcopy(meta or {})
    # Recompute from current fields; do not inherit stale flags from a previous run.
    flags = set()
    info = {"changed": False}

    doc_type = detect_document_type(doc_dir, out)
    # A real article can sit after a contents page in the same PDF.  If both a
    # title and authors were extracted, do not downgrade it to a TOC.
    if doc_type == "toc" and _value(out.get("title")) and out.get("authors"):
        doc_type = "article"
    if out.get("document_type") != doc_type:
        out["document_type"] = doc_type
        info["changed"] = True
    single = (doc_type == "article")
    if out.get("is_single_article") is not single:
        out["is_single_article"] = single
        info["changed"] = True
    if not single:
        flags.add("composite_document")

    h1, h1_author, h1_affil = clean_title_text(raw_h1(doc_dir))
    cur = str(_value(out.get("title")) or "")
    cur_clean, cur_author, cur_affil = clean_title_text(cur)
    ten = str(_value(out.get("title_en")) or "")
    if ten and looks_like_author_line(ten):
        # 存量产物兜底: 旧 front 按字号/位置把英文作者行选成 title_en(00256 实证),
        # 归一化时丢弃它, 否则它会继续当英文题名, 甚至被当成 title 的兜底来源。
        info["changed"] = True
        out["title_en"] = {"value": None, "page": None, "box": None, "uid": None,
                           "confidence": {"level": "low", "source": "author_line_rejected"}}
        ten = ""
        flags.add("title_en_author_line")
    ten_clean, _, _ = clean_title_text(ten)

    chosen = cur
    source = (out.get("title") or {}).get("confidence", {}).get("source") if isinstance(out.get("title"), dict) else None
    embedded_author = None
    embedded_affil = None
    if not cur or title_is_bad(cur):
        if title_is_valid(h1):
            chosen, source, embedded_author, embedded_affil = h1, "mineru_h1", h1_author, h1_affil
        elif title_is_valid(ten_clean):
            chosen, source = ten_clean, "title_en"
        elif cur_clean and cur_clean != cur:
            chosen, source = cur_clean, source or "regex"
            embedded_author, embedded_affil = cur_author, cur_affil
        elif doc_type == "article":
            flags.add("title_suspect")
    else:
        # 当前题名明显是 H1 的前缀（常见：题名被截断），优先用完整 H1。
        if title_is_valid(h1) and cur_clean and h1.startswith(cur_clean) \
                and len(h1) > len(cur_clean) + 3:
            chosen, source, embedded_author, embedded_affil = h1, "mineru_h1", h1_author, h1_affil
        else:
            chosen = cur_clean or cur
            embedded_author, embedded_affil = cur_author, cur_affil
            if chosen != cur:
                source = source or "regex"
    if chosen != cur:
        if isinstance(out.get("title"), dict):
            td = dict(out["title"])
            td["value"] = chosen or None
            td["confidence"] = dict(td.get("confidence") or {"level": "mid"})
            td["confidence"]["source"] = source or "quality"
            out["title"] = td
        else:
            out["title"] = {"value": chosen or None, "confidence":
                            {"level": "mid", "source": source or "quality"}}
        out["title_source"] = source or "quality"
        flags.add("title_repaired")
        info["changed"] = True
    if not str(_value(out.get("title")) or "").strip():
        if doc_type in ("cover", "toc", "announcement", "multi_abstract", "program"):
            flags.add("title_not_applicable")
        else:
            flags.add("title_missing")

    old_authors = out.get("authors") or []
    extra = []
    if embedded_author:
        extra.append({"name": embedded_author, "markers": [],
                      "affiliation": embedded_affil, "role": None, "roman": None})
    if h1_author and not embedded_author:
        extra.append({"name": h1_author, "markers": [],
                      "affiliation": h1_affil, "role": None, "roman": None})
    new_authors = repair_authors(old_authors, extra)
    raw_names = raw_author_names(doc_dir)
    if out.get("title_source") == "vertical":
        raw_names = []   # 竖排页已有 unified 作者候选，尾页英文摘要的作者行不可信
    if raw_names:
        # 72.2 这类日英双语作者行会同时给出“西口 大貴 / Daiki Nishiguchi”；
        # 按题名脚本选一组，避免同名重复。
        want_ja = bool(JP.search(chosen))
        same = [n for n in raw_names if bool(JP.search(n)) == want_ja]
        if same:
            raw_names = same
        elif want_ja:
            raw_names = []   # 日文题名 + 只有英文名：多半是尾页英文摘要，不用
        if not new_authors:
            new_authors = repair_authors(raw_names)
            if new_authors:
                flags.add("authors_from_raw")
        elif single and len(raw_names) > len(new_authors):
            existing = [name_key(a.get("name")) for a in new_authors
                        if isinstance(a, dict) and a.get("name")]
            extra = [rn for rn in raw_names
                     if not any(name_key(rn) in k or k in name_key(rn) for k in existing)]
            if extra:
                merged = repair_authors(new_authors + extra)
                if len(merged) > len(new_authors):
                    new_authors = merged
                    flags.add("authors_from_raw")
    # 2026-12-03[T-20261203-JP-REFRESH] 作者闸门入链：repair_authors 只判"像不像人名"，不剥
    # 非/正/学/院長 这类角色前缀、不剔机构碎片（'岡山大院自然'）/地名/小节词，也不挡**本文关键词**
    # （关键词行被当作者区时，词条会单独成条）。这些规则原本只在 front_doc 里，全库刷新重抽后
    # 作者值级从 61.1% 掉回 46.5% —— 补在 repair 之后，让 normalize 链自己也过一遍。
    try:
        from .front import filter_author_entries, collect_keyword_set
        new_authors = filter_author_entries(new_authors, collect_keyword_set(out))
    except Exception:
        pass
    if new_authors != old_authors:
        out["authors"] = new_authors
        info["changed"] = True
    if not new_authors:
        flags.add("authors_missing")
    elif len(new_authors) < len(old_authors):
        flags.add("authors_filtered")

    # (2026-11-26 用户定) 推定词不得占主项: 旧口径把 Sudachi 从题名切出的词写进 keywords
    # (keywords_source=auto), 归一化时收回, 只留 keywords_auto 作补充项。收回后 qc 按
    # 「原文无关键词行」判 absent, 不再让推定词虚增关键词命中率(全库 662 篇)。
    if out.get("keywords_source") == "auto" or (
            out.get("keywords_auto") and out.get("keywords") == out.get("keywords_auto")):
        if out.get("keywords"):
            out["keywords"] = []
            info["changed"] = True
        out["keywords_source"] = "auto"

    abstract = str(_value(out.get("abstract")) or "")
    abstract_en = str(_value(out.get("abstract_en")) or "")
    # (2026-11-26 用户定) 原文语种才是主项: 英文摘要只能作补充, 不得写进 abstract。
    # 旧口径把英文摘要直接写进主字段, qc 只看"非空"就判通过, 全库 325 篇的「日文摘要」
    # 实际是英文(00256 实证: 值是机构地址+英文摘要)。这里三件事:
    #   ① 存量产物里由英文顶替的主项(fallback=True / source=abstract_en)先清空;
    #   ② 新跑时只记 fallback 标记, 供查看器写「原文献无 · 原文仅提供英文摘要」;
    #   ③ 例外 —— 原文本身就是英文的文献(00170 農林業問題研究 的英文论文): 英文摘要
    #      就是原文语种的主项, 必须留在 abstract, 否则把对的清成错的。
    #      语种按正文主导文字判(qc.language_of), 不按刊名: 日文刊里的英文论文很常见。
    src_en = False
    try:
        import qc                                   # 根目录模块, 不反向依赖 metapy
        src_en = qc.language_of(os.path.basename(doc_dir), doc_dir) == u"英文"
    except Exception:
        src_en = False
    _ab = out.get("abstract") if isinstance(out.get("abstract"), dict) else {}
    _ab_is_en = bool(_ab.get("fallback")) or \
        (_ab.get("confidence") or {}).get("source") == "abstract_en"
    if src_en and abstract_en:
        # 英文文献: 主项就是英文摘要(存量被清空的也回填), 用独立 source 与"顶替"区分开
        cur_src = (_ab.get("confidence") or {}).get("source")
        if _ab.get("value") != abstract_en or cur_src != "source_lang_en":
            info["changed"] = True
        _ae = out.get("abstract_en") if isinstance(out.get("abstract_en"), dict) else {}
        out["abstract"] = {"value": abstract_en, "page": _ae.get("page"),
                           "box": _ae.get("box"),
                           "confidence": {"level": (_ae.get("confidence") or {}).get("level", "mid")
                                          if isinstance(_ae.get("confidence"), dict) else "mid",
                                          "source": "source_lang_en"},
                           "lang": "en", "fallback": False}
        abstract = abstract_en
    elif _ab_is_en:
        if not _ab.get("fallback") or _ab.get("value"):
            info["changed"] = True
        out["abstract"] = {"value": None, "page": None, "box": None,
                           "confidence": {"level": "empty", "source": "abstract_en"},
                           "lang": None, "fallback": True}
        abstract = ""
        flags.add("abstract_from_en")
    if not abstract:
        if abstract_en and single:
            out["abstract"] = {"value": None, "page": None, "box": None,
                               "confidence": {"level": "empty", "source": "abstract_en"},
                               "lang": None, "fallback": True}
            flags.add("abstract_from_en")
            info["changed"] = True
        else:
            flags.add("abstract_missing")
    if isinstance(out.get("abstract"), dict) and out["abstract"].get("fallback"):
        flags.add("abstract_from_en")

    # (2026-11-26) 机构串清洗: LaTeX 上标前缀/投稿历程尾巴/假机构(摘要或引文被当机构)。
    # 存量 334 篇带这类脏值, 重跑即修; 展示层另有兜底(旧产物不重跑也能看)。
    if out.get("affiliations"):
        _aff = clean_affiliations(out["affiliations"])
        if _aff != out["affiliations"]:
            out["affiliations"] = _aff
            info["changed"] = True
    for _a in (out.get("authors") or []):
        if isinstance(_a, dict) and _a.get("affiliation"):
            _c = clean_affiliations([_a["affiliation"]])
            _v = _c[0] if _c else None
            if _v != _a["affiliation"]:
                _a["affiliation"] = _v
                info["changed"] = True

    j = _value(out.get("journal"))
    if j and _bad_journal(j):
        out["journal"] = {"value": None, "confidence": {"level": "low", "source": "quality"}}
        flags.add("journal_suspect")
        info["changed"] = True

    # Weak fallback from the import name.  Page headers of old Japanese papers
    # often show the cited work title in the journal slot; only override a
    # value that does not itself look like a journal, and mark the source.
    fn = filename_meta(doc_dir)
    if fn:
        hint = fn["journal"]
        cur = _value(out.get("journal"))
        if hint and hint != cur and (not cur or not _JOURNAL_HINT.search(cur)):
            out["journal"] = {
                "value": hint,
                "confidence": {"level": "low", "source": "filename_fallback"},
                "fallback": True,
            }
            flags.discard("journal_missing")
            flags.discard("journal_suspect")
            flags.add("journal_from_filename")
            info["changed"] = True
        if not _value(out.get("year")):
            out["year"] = {
                "value": int(fn["year"]),
                "confidence": {"level": "low", "source": "filename_fallback"},
                "fallback": True,
            }
            flags.discard("year_missing")
            flags.add("year_from_filename")
            info["changed"] = True
    if not _value(out.get("year")):
        y = filename_year(doc_dir)
        if y:
            out["year"] = {
                "value": y,
                "confidence": {"level": "low", "source": "filename_prefix"},
                "fallback": True,
            }
            flags.discard("year_missing")
            flags.add("year_from_filename")
            info["changed"] = True
    # (2026-11-30) 刊名空值时按刊代码查 J-STAGE 官方登记名。
    # 全库 874 篇 journal 为空, 其中 764 篇的刊代码能查到官方名(集会予稿集为主,
    # 这类文献页眉往往只有会议名/缩写, 规则层抽不出刊名)。
    # 只填空值, 绝不覆盖已有值: 官方表给的是"登记名", 不随年份变 ——
    # jjsidre 登记 農業農村工学会誌, 而 2016 年后纸面誌名是 水土の知;
    # 覆盖会把"年代错配"灌进已抽对的篇。置信度取 mid: 来源权威但可能不是当年誌名。
    if not _value(out.get("journal")):
        rec = jstage_journal(doc_dir)
        jv = (rec or {}).get("ja") or (rec or {}).get("en") or ""
        if jv:
            out["journal"] = {
                "value": jv,
                "confidence": {"level": "mid", "source": "jstage_code"},
                "fallback": True,
            }
            flags.discard("journal_missing")
            flags.discard("journal_suspect")
            flags.add("journal_from_code")
            info["changed"] = True
            if not _value(out.get("journal_en")) and (rec.get("en") or ""):
                out["journal_en"] = {
                    "value": rec["en"],
                    "confidence": {"level": "mid", "source": "jstage_code"},
                    "fallback": True,
                }
    p = _value(out.get("pages"))
    if p and _bad_pages(p):
        flags.add("pages_suspect")
    # —— 路线 A 闸门: 会议录/予稿集名与垃圾形态一律留空 ——
    # 放在所有兜底之后、journal_missing 判定之前, 这样清空后自动补 journal_missing。
    # 原值与来源进 metadata_audit.json(journal_proceedings), 不丢证据。
    # 2026-12-03[T-20261203-JP-REFRESH] 两条修正:
    #   ① 不再只对兜底来源生效 —— 页面 regex 也会把「第76回応用物理学会秋季学術講演会 講演予稿集」
    #      抽成刊名（00063/01297/01564/00734/01384 实证），按"会议录不是刊名"统一清；
    #      全来源实测代价 = 1 篇（00506「日本科学教育学会 年会論文集」gold 认作刊名），换来 FP 8→0。
    #   ② **flag 一旦置位，值必须为空**（下面 _enforce 段）：旧代码只置 flag 不清值，
    #      出现「有 journal_proceedings 但 journal.value 还是会议录名」的自相矛盾（00043 实证）。
    _blocked = []
    for _k in ("journal", "journal_en"):
        _obj = out.get(_k)
        if not isinstance(_obj, dict):
            continue
        _v = _obj.get("value")
        _src = ((_obj.get("confidence") or {}).get("source") or "")
        if not _v:
            continue
        if is_proceedings_name(_v) or journal_is_garbage(_v):
            _blocked.append({"field": _k, "value": _v, "source": _src,
                             "level": (_obj.get("confidence") or {}).get("level"),
                             "reason": ("proceedings" if is_proceedings_name(_v) else "garbage"),
                             "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")})
            out[_k] = {"value": None,
                       "confidence": {"level": "low", "source": "proceedings_gate"}}
            flags.add("journal_proceedings")
            if _k == "journal":
                flags.discard("journal_from_code")
                flags.discard("journal_from_filename")
            info["changed"] = True
    # flag 置位即清空（不变量，防上面漏网或后续步骤再回填）
    if "journal_proceedings" in flags:
        for _k in ("journal", "journal_en"):
            _obj = out.get(_k)
            if isinstance(_obj, dict) and _obj.get("value"):
                _blocked.append({"field": _k, "value": _obj.get("value"),
                                 "source": ((_obj.get("confidence") or {}).get("source") or ""),
                                 "reason": "flag_invariant",
                                 "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")})
                out[_k] = {"value": None,
                           "confidence": {"level": "low", "source": "proceedings_gate"}}
                info["changed"] = True
    if _blocked:
        info["journal_blocked"] = _blocked
        _record_journal_blocked(doc_dir, _blocked)
    if not _value(out.get("year")):
        flags.add("year_missing")
    if not _value(out.get("journal")):
        flags.add("journal_missing")

    # 2026-12-02[T-20261202-JP-ABS-PRECISION] 摘要空值打标: 路线 A 允许「无结构证据就留空」,
    # 留空必须可被下游识别(入库门禁/评审工具按 flag 分流), 不能与「还没跑」混为一谈。
    if not _value(out.get("abstract")) and not _value(out.get("abstract_en")):
        flags.add("abstract_missing")
    elif not _value(out.get("abstract")):
        # 只有英文摘要: 日文侧如实留空, 英文侧照旧进 abstract_en
        flags.add("abstract_en_only")

    refs = out.get("references") or []
    if refs:
        if any((not r.get("source")) or (not r.get("pages")) for r in refs
               if isinstance(r, dict)):
            flags.add("references_incomplete")
        if not out.get("citation_spans"):
            flags.add("citations_missing")
    cr = out.get("citation_resolve") or {}
    if isinstance(cr, dict) and int(cr.get("unresolved") or 0) > 0:
        flags.add("citations_unresolved")

    if not single:
        flags.add("needs_manual_review")
    if "title_missing" in flags or "authors_missing" in flags:
        flags.add("needs_manual_review")

    out["quality_flags"] = sorted(flags)
    out["quality"] = {
        "version": 1,
        "document_type": doc_type,
        "is_single_article": single,
        "flags": sorted(flags),
        "checked": True,
    }
    info.update({"document_type": doc_type, "is_single_article": single,
                 "flags": sorted(flags)})
    return out, info


def apply_doc(doc, out_root):
    dd = os.path.join(out_root, doc)
    fp = os.path.join(dd, "metadata.json")
    if not os.path.exists(fp):
        return None
    meta = _read_json(fp)
    new, info = repair_metadata(meta, dd)
    if info.get("changed"):
        _write_json(fp, new)
    return info


def _selftest():
    assert clean_title_text("185 嚥下障害患者の栄養選択")[0] == "嚥下障害患者の栄養選択"
    assert clean_title_text("題名 本間芳文 (札幌国際大学)")[0] == "題名"
    assert is_person_name("小野のぞみ")
    assert is_person_name("大石 朋子")
    assert not is_person_name("研究の目的")
    assert not is_person_name("鉄")
    assert not is_person_name("アルミニウム")
    assert not is_person_name("神経系アクチン細胞骨格3")
    assert not is_person_name("阪大理")
    assert not title_is_valid("図 1 気候区分とクロロフィル aの分布")
    assert not title_is_valid("本稿では、筆者の所属する…")
    print("doc_quality selftest: PASS")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
