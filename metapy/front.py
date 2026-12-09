# -*- coding: utf-8 -*-
import os, re, io, json, datetime
from .common import *

# (2026-11-12 T-20261112-WB-META2) 裸上标(非 $ 包裹)分隔符: '^{1)}' / '^{*}' / '^{1,2}' 等,
# 43_10814 日文作者行以「双空格+裸上标+双空格」分隔多位作者, 需与 SUP_LATEX 同作作者分隔点。
_BARE_SUP = re.compile(r"\s*\^\{([^}]*)\}\s*")

# (2026-11-13 T-20261113-WB-FRONT-QUALITY) 作者名/标记清洗: LaTeX 匕首残留与边沿间隔点
_DAGGER = re.compile(r"\\(?:dagger|ddagger|ast|star)\b")
_JP_DOT = u"・"                       # U+30FB 中黒(日文作者行惯用分隔点, 与 '·'(U+00B7)不同码位)
_MID_SEP = u" ·•,，․\t"               # 作者名首尾可剥的分隔/标点集合(含中黒)
_SKIP_CH = set(u" \t\ue000\ue001$^{}*\\†‡,，")

# (2026-11-13) 日文机构头补充: 现有 JP_AFFIL_HEAD 不含「ミュージアム/美術館/…」, 2025_1 脚注
# '*4 ふじのくに地球環境史ミュージアム' 因此被整体丢弃(第 4 作者 affiliation 空)。仅本地扩展, 不改 common。
_JP_AFFIL_EXTRA = re.compile(u"ミュージアム|美術館|図書館|博物館|資料館|研究所|事務所|機構|大学共同利用機関")

# (2026-11-24) 日文作者行的学会/期刊角色前缀（上級会員・学生員・正員・○正・学 等）。
# 这些不是姓名的一部分；REPAIR/repair_authors 会因整串带角色而拒绝，导致 authors=[]。
_JP_ROLE_WORDS = (u"上級会員|学生員|正員|非会員|シニア会員|ジュニア会員|"
                  u"フェロー|名誉会員|会\\s*員|正|学")
# 角色词后可能是空格，也可能紧贴姓名（如「正員野田 琢」「会 員 木部 晴 仁」）。
_JP_ROLE_PREFIX_RE = re.compile(
    u"^(?:○\\s*)?(?:%s)(?:\\s+|(?=[一-鿿々〆ぁ-ヶ]))" % _JP_ROLE_WORDS)
# 同一行多个作者：')'/'）' 后紧跟角色词时切开（00008 实证：
# '○正 鈴木桂輔 (大同工大) 学 保田将史 (大同工大)'）。
_JP_ROLE_SPLIT_RE = re.compile(
    u"(?<=[)）])\\s+(?=(?:○\\s*)?(?:%s)\\s+[一-鿿々〆ぁ-ヶ])" % _JP_ROLE_WORDS)


_KANA_CHARS = re.compile(u"[ぁ-ゖァ-ヶー]")
_TITLE_LOOSE = os.environ.get("KCI_TITLE_LOOSE") != "0"

def _marker_key(mk):
    """上标标记 → 归一编号键: '*1' / '1)' / '1' 都归成 '1'; 裸 '*' 归成 ''。
    (2026-11-13) 日文作者上标用 '*1', 机构脚注写 '1) 同志社…', 两套编号同一体系(2025_1 实证)。"""
    return (mk or "").strip().rstrip(")").lstrip("*")


# (2026-11-26 T-20261126-AFFIL-MAP) 行首上标标记的三种写法: LaTeX '$ ^{1,*} $'、裸 '^{1)}'、
# HTML '<sup>1</sup>'。机构行常带其一, 旧代码只在中脚注分支做了归一, 进 affils_zone 时把
# '$ ^{1} $' 原样留在文本里 → 兜底匹配 '^\^\{?(\d+)' 永远不中, 全体作者落到 affils_zone[0]
# (01026/01432/02145 实证: 9 位作者全挂到第 1 作者的科室)。
_SUP_TOKEN = re.compile(u"(\\$\\s*\\^\\{[^}$]*?\\}\\s*\\$|\\^\\{[^}]*\\}|<sup>[^<]*</sup>)")
_NUM_SPLIT = re.compile(u"[,，、;；\\s]+")


def _markers_of(token):
    """上标 token → 数字标记列表 ['1','2'] (星号/匕首/字母标记丢弃, 只留编号)。"""
    body = token
    m = re.match(u"\\$\\s*\\^\\{([^}$]*?)\\}", token)
    if m:
        body = m.group(1)
    else:
        m = re.match(u"\\^\\{([^}]*)\\}", token) or re.match(u"<sup>([^<]*)</sup>", token)
        if m:
            body = m.group(1)
    out = []
    for part in _NUM_SPLIT.split(body or ""):
        part = part.strip().rstrip(")").lstrip("*").replace("†", "").replace("‡", "")
        if part.isdigit():
            out.append(part)
    return out


_SUP_DIGITS = u"⁰¹²³⁴⁵⁶⁷⁸⁹"
# 行首裸编号: '1) ' / '1. ' / '1 ' / '7正会員…'(无分隔符, 只认会员角色词, 避免把 '2015年…' 当编号)
_LEAD_MARK = re.compile(u"^(\\d{1,2})\\s*(?:[).、．]\\s*|\\s+|(?=正会員|学生会員|学生員|非会員|会員))(.+)$", re.S)
_INLINE_MARK = re.compile(u"[、,，;；]\\s*(?=\\d{1,2}\\))")


def _affil_pieces(s):
    """机构行 → [(markers, text)]。一行里可能并列多个机构:
    '$ ^{1} $東大、$ ^{2} $阪大' / '株式会社図研、$ ^{2} $図研テック株式会社'(01529 实证) /
    '2) 長崎大学…, 3) 社会医療法人…'(01026 实证) / '⁴正会員 …'(01543 Unicode 上标) /
    '7正会員 博（工）福岡大学…'(00856 无分隔符)。
    无标记的行返回 [([], 原文)]。"""
    # Unicode 上标编号 '⁴正会員…' → '4) 正会員…'(01543 实证: 4-6 号机构全是这种写法)
    m = re.match(u"^([%s]+)" % _SUP_DIGITS, s)
    if m:
        num = "".join(str(_SUP_DIGITS.index(ch)) for ch in m.group(1))
        s = num + ") " + s[m.end():].lstrip()
    segs = _SUP_TOKEN.split(s)
    out = []
    cur, buf = [], segs[0].strip(" ,，、;；·•")
    for i in range(1, len(segs), 2):
        if buf:
            out.append((cur, buf))
        cur = _markers_of(segs[i])
        buf = segs[i + 1].strip(" ,，、;；·•") if i + 1 < len(segs) else ""
    if buf:
        out.append((cur, buf))
    # 行内/行首的裸编号('2) 長崎大学…'、'7正会員 …')再切一刀
    pieces = []
    for mks, txt in out:
        if not mks:
            lm = _LEAD_MARK.match(txt)
            if lm:
                mks, txt = [lm.group(1)], lm.group(2).strip(" ,，、;；·•")
        if not mks:
            pieces.append((mks, txt))
            continue
        parts = _INLINE_MARK.split(txt)
        if len(parts) == 1:
            pieces.append((mks, txt))
            continue
        pieces.append((mks, parts[0].strip(" ,，、;；·•")))
        for part in parts[1:]:
            pm = _LEAD_MARK.match(part)
            if pm:
                pieces.append(([pm.group(1)], pm.group(2).strip(" ,，、;；·•")))
    return [(mk, tx) for mk, tx in pieces if tx]



def _clean_marker(mk):
    """上标标记清洗: 去 LaTeX 匕首(\\dagger/\\ddagger)、†‡、$ 与花括号残留, 保留 '*1'/'1,2' 语义。"""
    s = _DAGGER.sub("", mk or "")
    s = s.replace(u"†", "").replace(u"‡", "")
    return s.strip(" $,，{}")


def _clean_author_name(nm):
    """作者名清洗(仅边沿): 去前导/尾部中黒 '・' '·'、LaTeX 匕首与多余空白。
    不动姓名内部单一空格('谷口 薫')与外来名中缀 'ジョン・スミス'(・两侧皆片假名, 由
    _jp_middot_to_sep 保留)。日文作者行 OCR 常把分隔点留在换行处('・\\n木村治夫'),
    或把 '*1\\dagger' 上标残留在名尾, 此处统一收敛。"""
    s = _DAGGER.sub("", nm or "").replace(u"†", "").replace(u"‡", "")
    s = _norm_ws(s)
    return s.strip(_MID_SEP).strip()


# ---- 作者条目形态过滤 (2026-12-02 T-20261202-JP-AUTHOR-VALUE) ----
# 值级只有 44.7%: P99.1/R82.8 说明「找得到」, 但作者串里混着正文/关键词/机构/地名片段,
# 一个多出条目就让整篇多重集不等。这里只做「条目形态闸」, 不动作者区定位(召回)。
# 证据: 00005 '本報告は'、00032 '屋久島は/亜熱帯/照葉樹林帯'、00539 摘要正文、00028 关键词行、
# 00621 'Kyotanabe/Japan'、00852 'Ltd/Koto-ku'、01279 '開発課/事業部'。
_AUTHOR_ROLE_PREFIX = re.compile(
    u"^(?:非|正|学|員|○|◯|◎|院長|副院長|教授|准教授|講師|助教|部長|課長|主任|"
    u"Dr\\.|Prof\\.|Mr\\.|Ms\\.)\\s+(?=\\S)")
# 作者名里出现机构词 → 是机构片段(岡山大院自然/京大工院/保健医学講座/咽喉科学教室/開発課)
_AUTHOR_AFFIL = re.compile(
    u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|株式会社|有限会社|"
    u"（株）|\\(株\\)|病院|講座|教室|事業部|開発課|生産工|工院|大院|研究院|部門|研究室|"
    # 医学系の教室名は '学科' を含まない ('消化器内科学' / '院人工腎臟部', 01433 实证)
    u"内科学|外科学|医学|歯学|薬学|看護学|"
    # 大学の略記 ('慶応大医' = 慶応大学医学部, 02549 实证)
    u"大医|大工|大理")
# 国名/地名: 英文作者行按逗号切分时, 机构行尾的 'Japan' / 'Shanghai, P.R. China' 会碎成伪作者。
# 只收**不会当姓氏**的国名/城市名; 全大写形态(如 KANAZAWA)一律放行(日本论文的姓常全大写)。
_AUTHOR_PLACE = frozenset(u"""japan china prchina prc korea taiwan thailand vietnam
singapore malaysia indonesia philippines australia canada ontario italy spain brazil
pakistan germany france england usa uk shanghai beijing tokyo osaka kyoto nagoya
sapporo fukuoka tsukuba suita sendai yokohama hiroshima chiba hyogo hokkaido ibaraki
hitachinaka kyotanabe mahasarakham taipei taoyuan meguro hakozaki tokorozawa kasuga
sakyo-ku bunkyo-ku kita-ku minato-ku minami-ku koto-ku naka-ku higashi-osaka
P.R. China""".replace(u"\n", u" ").lower().split())
# 小节/结构词: 作者区被扩到摘要/关键词区时, 这些行首词会单独成条(Summary/Methods/緒言/手法)
_AUTHOR_STRUCT = frozenset(u"""summary methods method materials introduction results
discussion conclusion abstract keywords references appendix community health
diagnostics senior members president worldwide hope general systems by
緒言 序論 序説 はじめに まえがき 手法 方法 実験 結果 考察 結論 結言 謝辞 参考文献 文献
概要 要旨 要約 抄録 目次 目的 背景 対象 原著 総説 解説 特集 設備 企画 司会 以降 一方 利用 摘む
教授 年間 日受付 原稿受理 アブストラクト キーワード 抄錄""".split())
# 多词结构名(整串比对): 'Senior Members'(00473) / 'Oral Diagnostics'(00930)
_AUTHOR_STRUCT_PHRASE = re.compile(
    u"^(?:Senior\\s+Members?|Oral\\s+Diagnostics|Community\\s+Health)$", re.I)
# 折叠后同表('抄 錄' → '抄錄', 01827 实证)
_AUTHOR_STRUCT_F = frozenset(_fold(x) for x in _AUTHOR_STRUCT)
# 日文句子片段: '本報告は' / '屋久島は' / '香港政府は' / '解体し' —— 实词 + 助词/动词收尾, 姓名不会这样结尾
_AUTHOR_SENT_TAIL = re.compile(u"^[一-鿿々〆]{1,6}[はがをにでともへやのし]$")
# 有实义字符才算姓名候选('ー ー' 这类装饰残片, 02115 实证)
_HAS_SUBSTANCE = re.compile(u"[0-9A-Za-z\\u3041-\\u30fa\\u3400-\\u9fff]")
# 公司后缀/学位残片: 单条 'Ltd' / 'Co.' 不是作者
_AUTHOR_SUFFIX = frozenset(u"ltd co. co inc. inc corp. corp. m.d. ph.d.".split())
# 多词地名/国名(整体比对, 不拆 token)
_AUTHOR_PLACE_PHRASE = re.compile(
    u"^(?:P\\.?\\s*R\\.?\\s*China|Republic\\s+of\\s+China|Khon\\s+Kaen)$", re.I)
# 行政区后缀('Setagaya-ku' / 'Tsukuba-shi' / 'Sapporo-shi', 01727/01341 实证): 不是姓氏
_AUTHOR_PLACE_SUFFIX = re.compile(u"^[A-Z][A-Za-z.'\\-]*-(?:ku|shi|machi|cho|chō)$")


def _author_entry_clean(nm):
    """作者条目形态闸: 剥角色/头衔前缀 + 剔除非姓名的碎片; 返回 "" 表示丢弃。

    只做「看起来是不是一个姓名」的判断, 不做重排/拆分(那是 _parse_author_line 的事)。
    """
    s = _norm_ws(nm or "")
    prev = None
    while s and s != prev:
        prev = s
        s = _AUTHOR_ROLE_PREFIX.sub("", s).strip()
    if not s:
        return ""
    low = s.lower()
    if low in _AUTHOR_PLACE or s in _AUTHOR_PLACE:
        return ""
    if _AUTHOR_PLACE_PHRASE.match(s):
        return ""
    if _AUTHOR_PLACE_SUFFIX.match(s):
        return ""
    if low in _AUTHOR_SUFFIX:
        return ""
    if low in _AUTHOR_STRUCT or s in _AUTHOR_STRUCT or _fold(s) in _AUTHOR_STRUCT_F \
            or _AUTHOR_STRUCT_PHRASE.match(s):
        return ""
    m_aff = _AUTHOR_AFFIL.search(s)
    if m_aff:
        # '岐阜大工 久米徹二'(00151) 是「大学简称 + 姓名」粘成一条: 取尾段姓名, 别整条丢
        if re.search(u"\\s", s):
            _tail = s.split()[-1]
            if re.fullmatch(u"[一-鿿々〆]{2,6}", _tail) and not _AUTHOR_AFFIL.search(_tail):
                return _tail
        return ""
    if _AUTHOR_SENT_TAIL.match(s):
        return ""
    if not _HAS_SUBSTANCE.search(s):
        return ""
    return s


# 首页作者区里整行不是作者行的行: 日文句末「。」/「．」出现即正文/摘要; 行首是小节标签
# (キーワード/Keywords/Abstract/要旨/概要…) 即关键词或摘要行。题名行含「。」时也已不是姓名行。
_AUTHOR_SKIP_LINE = re.compile(
    u"[。．]|^(?:キー\\s*ワード|キイ\\s*ワード|Keywords?|Abstract|要\\s*旨|概\\s*要|抄\\s*録|"
    u"Summary|緒\\s*言|はじめに|まえがき|目\\s*的|方\\s*法|結\\s*果|考\\s*察|結\\s*論|参考文献)", re.I)


_STAR_MARK = re.compile(u"[★☆○◎◯●＊*]\\s*")
_STAR_PAIR = re.compile(u"([^\\s（(]+(?:\\s+[^\\s（(]+)?)\\s*[（(]([^）)]{2,60})[）)]")


def parse_star_affil_line(s):
    """『★ 井村 祥子 (首都大学東京大学院) 飯野 要一 (東京大学大学院)』式作者行。

    学会抄録集（体育学会/物理学会/薬学会…）把作者与所属写成『★/○ + 姓名 + (所属)』的重复串，
    既无 ・ 分隔也无上标 marker，旧作者行判据整行跳过 → authors=[]（00560 实证）。
    返回 [(name, affiliation)]。"""
    t = _STAR_MARK.sub("", (s or "").strip())
    out = []
    for m in _STAR_PAIR.finditer(t):
        nm, af = m.group(1).strip(), m.group(2).strip()
        if nm and af and len(nm) <= 24:
            out.append((nm, af))
    return out


def filter_author_entries(authors, kw=None):
    """作者列表的最终闸门(条目形态 + 关键词上下文)。

    关键词闸的依据: 作者区被扩到关键词行时, 关键词词条会单独成条
    ('多糖類/リスク/紫外蛍光体', 00539/00084/01297 实证) —— 作者不可能是本文自己的关键词。
    **不拿题名做闸**: 首页题名常把作者名一起吞进去('東北大大学院・消化器外科学 海野 倫明',
    01541 实证), 按题名删会误杀真作者, 实测也只多修 1 篇。

    authors 接受 {name:…} 的 dict 列表或纯字符串列表; 返回同类型。
    kw 为**折叠后的关键词元素集合**, 为空则只过形态闸。
    """
    out = []
    for a in authors or []:
        nm = a.get("name") if isinstance(a, dict) else a
        nm2 = _author_entry_clean(nm)
        f = _fold(nm2)
        if not nm2 or (kw and f in kw):
            continue
        if isinstance(a, dict):
            if nm2 != nm:
                a = dict(a)
                a["name"] = nm2
            out.append(a)
        else:
            out.append(nm2)
    # 全清空时保留原表: 作者列表整份都是碎片, 说明作者区定位本身错了(00139 'Meguro/Japan'、
    # 00881 'Mahasarakham/Thailand'、00658 '手術/予後/補助化学療法'), 那不是本闸门能修的;
    # 清空只会把「有候选」变成「没候选」, 伤召回口径而不改值级。留给召回侧处理。
    if authors and not out:
        return list(authors)
    return out


# 关键词行 → 折叠元素集合。'キーワード：噴火警戒範囲，災害危険区域' 按分隔符拆；
# 关键词行前面若粘着作者行(00222 'Masaki IWAFUNE （Kagoshima Univ.）キーワード：…'),
# 从标记之后取起, 避免把作者名当成关键词。
_KW_SPLIT = re.compile(u"[，,、;；/／|｜]+")
_KW_HEAD = re.compile(u"(?:キー\\s*ワード|キイ\\s*ワード|Keywords?)\\s*[:：]?", re.I)


def collect_keyword_set(meta):
    if not isinstance(meta, dict):
        return set()
    out = set()
    vals = []
    for k in ("keywords", "keywords_auto", "keywords_en"):
        v = meta.get(k)
        if isinstance(v, list):
            vals.extend(str(x) for x in v)
        elif v:
            vals.append(str(v))
    for x in (meta.get("keywords_lines") or []):
        s = str(x)
        m = _KW_HEAD.search(s)
        if m:
            s = s[m.end():]
        vals.append(s)
    for v in vals:
        for part in _KW_SPLIT.split(v):
            f = _fold(part)
            if f:
                out.add(f)
    return out


def _near_char(chars, i, step):
    """'・' 两侧最近可见字符(跳过空白/上标占位符/LaTeX 残留), 供中缀判定。"""
    j = i + step
    while 0 <= j < len(chars):
        c = chars[j]
        if c not in _SKIP_CH and not c.isdigit():
            return c
        j += step
    return ""


def _is_kata(c):
    return bool(c) and (u"ァ" <= c <= u"ヶ" or c == u"ー")


def _jp_middot_to_sep(line):
    """日文中黒归一: 两侧同为片假名 → 外来名中缀, 保留('ジョン・スミス'); 否则视为多位作者
    分隔点, 折成 '·' 与既有分隔符同级(2025_1 实证: '川嶋渉造^{*1\\dagger}・木村治夫^{*2}・…')。"""
    if _JP_DOT not in line:
        return line
    chars = list(line)
    for i, ch in enumerate(chars):
        if ch != _JP_DOT:
            continue
        if _is_kata(_near_char(chars, i, -1)) and _is_kata(_near_char(chars, i, 1)):
            continue   # 外来名中缀, 不切
        chars[i] = u"·"
    return "".join(chars)


def _pick_title(j, want_hangul, want_japanese=False):
    """打分制选标题(禁单取 max 字号): Section-header 权重最高 + 垂直位置 + 宽度占比 + 排除词典
    (차례/요약/Keywords…) + running 头(顶部带且命中 doc_heads 者)排除。
    want_hangul=True 选韩文题; want_japanese=True 选日文题(仮名+汉字); 两者皆假则选英文题。
    (2026-11-11 扩展日文: 日文标题含仮名, 原 _hangul_ratio 会把其归到英文题名, 现按脚本分流。)"""
    H = float(j["h"])
    best, bs = None, -1.0
    for u in j["unified"]:
        if u.get("cross_page", {}).get("role"):
            continue
        if u["type"] in ("Page-header", "Page-footer", "Page-number"):
            continue
        t = u["main_text"].strip()
        if not t:
            continue
        if t.startswith("<") and "<table" in t:
            continue   # 目录表格(1892171 TOC) 不参与题名
        _lines = [x.strip() for x in t.split("\n") if x.strip()]
        t = t.split("\n")[0].strip()   # 多行块取首行(英题名+韩作者行同块的 1892171 形态)
        f = _fold(t)
        # 2026-12-08[T-20261208-TITLE-LEN] M3a/M3b: 长度闸原按「块内首行」判，导致
        # ①跨行题名首行只有 6-8 字被整块丢 ②题名与講演番号/作者同块(fold>220)被丢。
        if _TITLE_LOOSE:
            if len(f) < 10 and len(_lines) >= 2:
                _t2 = _lines[0] + " " + _lines[1]
                if 10 <= len(_fold(_t2)) <= 220:
                    t, f = _t2, _fold(_t2)
            if len(f) > 220:
                _cut = re.split(u"[○◯＊*]|\\s{2,}|(?:University|College|Institute)", t)[0].strip()
                if 10 <= len(_fold(_cut)) <= 220:
                    t, f = _cut, _fold(_cut)
        if not (10 <= len(f) <= 220):
            continue
        y1 = u["box"][1] / H
        if not (TITLE_ZONE[0] <= y1 <= (TITLE_ZONE[1] if (want_hangul or want_japanese) else TITLE_EN_ZONE[1])):
            continue
        hr = _hangul_ratio(t)
        jr = _japanese_ratio(t)
        if want_japanese:
            # 日文题: 须含仮名且非韩文
            if jr < 0.1 or hr >= 0.3:
                continue
        elif want_hangul:
            if hr < 0.3:
                continue
        else:
            # 英文题: 排除韩文、日文仮名与 CJK 汉字(纯汉字日文名如'古市真木雄'既非谚文也非仮名,
            # 误归英文题会导致 title_en 被作者行污染 — 5_55 实证)
            # (2026-11-26) 逐行试: 日文期刊常把「和文著者 + 英文題名」排进同一个块
            # (00256: u0_3 首行是'石川 浩康 …'，第二行才是 'Experimental Study of
            # Sodium/Carbon Dioxide Reaction')。只取首行会让英文题名整块丢失。
            cand = None
            for ln in _lines[:3]:
                lf = _fold(ln)
                if not (10 <= len(lf) <= 220):
                    continue
                if _hangul_ratio(ln) > 0.35 or _japanese_ratio(ln) > 0.1 \
                        or re.search(u"[一-鿿々〆]", ln):
                    continue
                # 英文作者行不是题名(全拉丁、位于题名区, 按字号/位置打分会胜出)
                if looks_like_author_line(ln):
                    continue
                # 机构地址 / 公式 / 参考文献条目 / 通讯信息行同样不是题名
                # (2026-11-26) is_contact_line 漏加会出事: 首页作者块第 2 行常是
                # '$ ^{*} $E-mail: …', 纯拉丁、长度够、无 CJK, 逐行试选时会顶掉英文题名
                # (9_1/5_55 golden 实证: title_en 变成 E-mail, 并连带把 abs 的英文摘要
                #  锚点拉到该块, abstract_en 收进正文列表、keywords_lines 整段丢失)。
                if is_address_line(ln) or is_formula_line(ln) or is_reference_line(ln) \
                        or is_contact_line(ln):
                    continue
                cand = ln
                break
            if cand is None:
                continue
            t = cand
        first = t.strip()[:12]
        if HEAD_EXCLUDE.match(t.strip()) or HEAD_EXCLUDE.match(first):
            continue
        if u["type"] == "Section-header" and t in (u2["main_text"] or "" for u2 in j["unified"]
                                                   if u2["type"] == "Page-header"):
            continue   # 与页眉完全同文的 '标题' 是 running 头复写(防 1892171 误判)
        score = 0.0
        score += 3.0 if u["type"] == "Section-header" else 1.0
        score += min(2.0, (u["box"][2] - u["box"][0]) / j["w"] * 3)
        score += 2.0 - abs(y1 - 0.20) * 4     # 垂直位置因子(页 10%-45% 最佳)
        score += min(1.5, len(f) / 80.0)
        if score > bs:
            # 选中的是块内第 2 行时, 用该行单行版本返回: _best_text 只按 main_text 取值,
            # 整块回填会把和文著者行拼进英文题名。
            best, bs = (dict(u, main_text=t, readings=[]) if _lines and t != _lines[0] else u), score
    return best

def _parse_author_line(line, u, foot_affil):
    """作者行解析: 上标集合化(*/**/***/†/‡/¹²/LaTeX $^{1)}$ 全归一) + 机构剥离 + 职称/角色词剥离
    + 括号内罗马拼音硬锚 + OCR 粘连名(홍영식서울교육대학교)按机构词表切开。
    返回 [(name, markers, affiliation, role, roman)]。
    (2026-11-11 扩展日文: 全角/半角括号内罗马拼音锚「森 悠一郎(Yuichiro MORI)」;
     日文名=汉字+仮名, 不再要求纯谚文音节。)"""
    line = (line or "").strip()
    if not line:
        return []
    # (2026-11-11 修复) 英文行判定: 含 CJK 汉字(日文纯汉字名如'古市真木雄'无仮名)也应走非英文分支,
    # 否则全角逗号'，'分隔失效。韩文谚文/日文仮名/中日韩汉字任一存在即非英文行。
    en_line = (_hangul_ratio(line) < 0.2 and _japanese_ratio(line) < 0.1
               and not re.search(u"[一-鿿々〆]", line))
    line = DEGREE.sub("", line)
    line = line.strip(" ·•,․")
    if not line:
        return []
    out = []
    # (2026-11-11 修复日文) LaTeX 上标 '$ ^{1,2} $' 内逗号会干扰切分: 先用占位符包裹上标,
    # 切分后再从占位符恢复 markers, 兼顾「名'，'名」的全角逗号分层与 marker 保留。
    _sup_ph = []
    def _hide_sup(m):
        _sup_ph.append(m.group(1))
        return u"\ue000%d\ue001" % (len(_sup_ph) - 1)
    line = SUP_LATEX.sub(_hide_sup, line)
    # (2026-11-12 T-20261112-WB-META2) 裸上标 '^{n)}' / '^{*}' / '^{n,m}'(非 $ 包裹,
    # 43_10814 实证: '伊藤 清佳  ^{1)}  深尾 繁治  ^{1)} …' 上标即作者间分隔点)也归一化为
    # 占位符, 与 SUP_LATEX 同走切分逻辑。marker 内容(含右括号)由后续 affil 配对 strip(')') 归一。
    line = _BARE_SUP.sub(_hide_sup, line)
    # (2026-11-13 T-20261113-WB-FRONT-QUALITY) 日文中黒 '・' 归一分隔点(外来名中缀保留)
    if not en_line:
        line = _jp_middot_to_sep(line)
        # (2026-11-24) 日文作者行常以「○正/学/上級会員」等角色词分隔多人；
        # 先把 ') 角色词' 切成独立作者段，角色词本身在下面统一剥离。
        line = _JP_ROLE_SPLIT_RE.sub(u"，", line)
    # 英文行逗号分层; 韩/日文行 ·•․、全角逗号'，' 与'逗号+名'分层(英文逗号多为机构内分隔)
    if en_line:
        # (2026-12-02 T-20261202-JP-AUTHOR-VALUE) 姓在前、逗号分隔的单个作者
        # ('KANAZAWA, Yu', 00536 实证): 旧逻辑把逗号当作者分隔, 拆成 'KANAZAWA' + 'Yu' 两条。
        # 只在「整行就是 全大写姓 + 首字母大写名」时合并, 其余照旧按逗号切。
        if re.fullmatch(r"\s*([A-Z][A-Z'\-]{2,24}),\s*([A-Z][a-z]{1,12})\s*", line):
            toks = [line]
        else:
            toks = re.split(r"\s*,\s*|\s+and\s+", line)
    else:
        # (2026-11-12 修复日文) 日文作者行以「空格+上标 marker」分隔多位作者(40_10569 实证:
        # '本田 省二 $ ^{1)} $ 徳永 誠 …'), 上标占位符\ue000N\ue001 即作者间分隔点。
        # 先按占位符+其它分隔符切分(占位符用捕获组保留), 再配对「作者名→marker」, 不再把整行合并成一个 name。
        # (5_55 实证: '古市真木雄 $^{1,2}$，和賀巌 $^{*1,2,3}$，…' 全角逗号+上标; 去掉 ',\\s+' 重叠分支避免 re.split 产 None)
        toks = re.split(u"(\ue000\\d+\ue001)|[·•․，]|\\s+,\\s+", line)
    pending_mk = None   # (2026-11-12) 上标占位符 split 成独立 token 时, 后置挂接到上一个作者的 markers
    for tk in toks:
        if not tk:
            continue   # re.split 相邻分隔会产生 None/空串
        tk = tk.strip()
        if not tk:
            continue
        # 占位符 token(作者名后的上标): 挂到上一个作者名(日文语义: '本田 省二 $^{1)} $ 徳永 誠…')
        if re.fullmatch(u"\ue000\\d+\ue001", tk):
            if pending_mk is not None:
                _m = _clean_marker(_sup_ph[int(re.match(u"\ue000(\\d+)\ue001", tk).group(1))])
                if _m:
                    pending_mk.append(_m)
            continue
        tk = re.sub(r"^(?:and|&)\s+", "", tk)
        # 从占位符恢复 markers 并剥离上标
        mk = [m for m in re.findall(u"\ue000(\\d+)\ue001", tk)]
        mk = [_sup_ph[int(i)] for i in mk]
        tk = re.sub(u"\ue000\\d+\ue001", "", tk)
        pending_mk = mk   # 记录本作者的 markers 列表引用, 供后置占位符追加
        mk += re.findall(r"<sup>(.*?)</sup>", tk, flags=re.I)
        tk = SUP_LATEX.sub("", tk)
        tk = re.sub(r"<sup>.*?</sup>", "", tk, flags=re.I)
        tk = re.sub(r"</?sup>", "", tk, flags=re.I)
        # (2026-11-11 修复) 裸上标 marker '^{*}' / '^{*1,2}' / '^{1,2}'(非 $ 包裹, unify 层
        # 已把 LaTeX $^{...}$ 折成 '^{*}' 形态, 52_230302 实证): 先提取再剥, 否则 marker 丢失、
        # 作者无法关联机构。
        mk += re.findall(r"[\^]?\{([\*\d,，]+)\}", tk)
        tk = re.sub(r"[\^]?\{[\*\d,，]+\}", "", tk)
        tk = re.sub(r"(\*{1,4}|†|‡|§)+(?=$|[\s·•,.])", "", tk).strip(_MID_SEP)
        # (2026-11-24) 日文角色前缀不是姓名：'上級会員 川崎 章司' / '○正 鈴木桂輔'
        # 先剥离，否则 repair_authors 的 is_person_name 会整条拒绝，authors 变空。
        if not en_line:
            tk = _JP_ROLE_PREFIX_RE.sub("", tk).strip()
        role = None
        mrole = ROLE_WORDS.search(tk)
        if mrole:
            role = mrole.group(1)
            tk = ROLE_WORDS.sub("", tk).strip(" ,·•")
        affil = None
        roman = None
        # 括号罗马拼音锚: 韩文名[가-힣] 或 日文名[一-鿿々〆ぁ-ゖァ-ヶ]+ 前接全角/半角括号
        mrom = re.match(u"^([가-힣一-鿿々〆ぁ-ゖァ-ヶ\\s]{2,12})[（(]([A-Za-z .\\-']+)[)）](.*)$", tk)
        if mrom:
            nm = mrom.group(1).strip()
            roman = mrom.group(2).strip()
            rest = mrom.group(3).strip()
        else:
            # OCR 粘连: 人名后直接跟机构(홍영식서울교육대학교 / 森悠一郎東京大学) — 取最长 2-4 音节
            # 人名前缀, 余部前 4 字内出现机构词即切开
            split_at = None
            for i0 in range(2, min(9, len(tk))):
                if re.fullmatch(u"[가-힣]{2,4}|[一-鿿々〆ぁ-ゖァ-ヶ]{2,8}", tk[:i0]):
                    mm = (AFFIL_HEAD if _japanese_ratio(tk) < 0.1 else JP_AFFIL_HEAD).search(tk[i0:])
                    if mm and mm.start() <= 4:
                        split_at = i0
                        break
            if split_at:
                nm, affil = tk[:split_at], tk[split_at:].strip()
                rest = ""
            else:
                nm, rest = tk, ""
        if rest:
            maff2 = AFFIL_HEAD.search(rest) or JP_AFFIL_HEAD.search(rest)
            if maff2 is None and rest.strip("() ,·•"):
                pass
        nm = _norm_ws(nm)
        nm = HONORIFIC.sub("", nm)
        # (2026-11-13 T-20261113-WB-FRONT-QUALITY) 边沿中黒/匕首/空白清洗(不改姓名内部空格)
        nm = _clean_author_name(nm)
        # (2026-12-02 T-20261202-JP-AUTHOR-VALUE) 条目形态闸: 剥 '非/正/学/院長' 角色前缀,
        # 剔掉地名/机构片段/小节词/句子片段(它们让整篇多重集不等, 值级被拉低)。
        nm = _author_entry_clean(nm)
        # 清洗须就地改 mk(后续占位符 token 追加到同一列表, 重建会丢掉后置 marker)
        mk[:] = [m for m in (_clean_marker(x) for x in mk) if m]
        if not nm or len(_fold(nm)) < 2:
            continue
        # (2026-11-24) 日文作者区常被扩到摘要/正文；不要把节标题和句子当作者。
        # 00008: '1. 緒論' / 'バの疲労感…予想される。' 曾被 repair_authors 误收。
        if re.match(u"^\\d+(?:\\.\\d+)*[.\\s]", nm):
            continue
        if re.search(u"[。！？!?]", nm):
            continue
        if len(_fold(nm)) > 40 and not mk:
            continue
        if ROLE_WORDS.fullmatch(nm):
            continue
        if JP_SECTION_TAG.match(nm):
            continue   # 栏目名(総説/解説/特集等)不作作者(42_185 实证)
        if affil is None and nm:
            maff3 = AFFIL_HEAD.search(nm) or JP_AFFIL_HEAD.search(nm)
            if maff3 and not re.fullmatch(u"[가-힣]{2,4}|[一-鿿々〆ぁ-ゖァ-ヶ]{2,8}", nm):
                if maff3.start() >= 2 and re.fullmatch(u"[가-힣]{2,4}|[一-鿿々〆ぁ-ゖァ-ヶ]{2,8}", nm[:maff3.start()]):
                    affil = nm[maff3.start():].strip()
                    nm = nm[:maff3.start()]
        out.append({"name": nm, "markers": mk, "affiliation": affil,
                    "role": role, "roman": roman})
    return out

def apply_title_fallback(meta):
    """Fill an empty title from title_en without overwriting an existing title."""
    if not (meta.get("title") or {}).get("value") and (meta.get("title_en") or {}).get("value"):
        meta["title"] = dict(meta["title_en"])
        meta["title"]["confidence"] = dict(meta["title"].get("confidence") or {})
        meta["title"]["confidence"]["source"] = "title_en_fallback"
        meta["title_fallback_from_en"] = True
        # normalize 可能已因旧 title 为空写入 title_missing；现在已有标题，清掉该标记。
        for holder in (meta.get("quality"), meta):
            if isinstance(holder, dict) and isinstance(holder.get("flags"), list):
                holder["flags"] = [f for f in holder["flags"] if f != "title_missing"]
        if isinstance(meta.get("quality_flags"), list):
            meta["quality_flags"] = [f for f in meta["quality_flags"] if f != "title_missing"]
        return True
    return False


def front_doc(doc, out_root):
    """单篇②: 首页 front-matter 的 标题(韩/英双字段分离) + 作者(上标集合+机构脚注配对) + 机构。
    作者区=标题下至 摘要/차례/Keywords 头之间; 机构脚注=首页 Footnote 型块内的 '标记) 机构' 行。"""
    doc_dir = os.path.join(out_root, doc)
    udir = os.path.join(doc_dir, "unified")
    if not os.path.isdir(udir):
        print("跳过 %s: 无 unified 产物" % doc)
        return None
    j0 = json.load(io.open(os.path.join(udir, "page_0.json"), encoding="utf-8"))
    # 标题(2026-11-11 扩展日文: 先按脚本判定首页主导脚本, 日文题归 title 字段)
    _jp_txt = _fold("".join((u["main_text"] or "") for u in j0["unified"]))
    # 2026-12-08[T-20261208-TITLE-JPLEAD] 拉丁较多的日文论文: 仮名占比会被拉低到 0.05 以下,
    # 于是按韩文题分支处理(要求谚文≥0.3) -> 日文题名全拒 -> title 空。
    # 补一条: 仮名字符数 >= KCI_JP_KANA_MIN(默认 8) 也算日文稿。
    _kana_min = int(os.environ.get("KCI_JP_KANA_MIN", "8"))
    jp_lead = (_japanese_ratio(_jp_txt) >= 0.05
               or len(_KANA_CHARS.findall(_jp_txt)) >= _kana_min)
    t_ko = _pick_title(j0, True, want_japanese=jp_lead)
    t_en = _pick_title(j0, False)
    H = float(j0["h"])
    # 作者区: 标题(韩/英)之下, 摘要/차례/키워드头 之上; 区块行级扫描(两个区: 韩题下 + 英题下)
    stops = []
    for u in j0["unified"]:
        t = (u["main_text"] or "").strip()
        if t_ko and u["uid"] == t_ko["uid"] or t_en and u["uid"] == t_en["uid"]:
            continue
        if HEAD_EXCLUDE.match(t.split("\n")[0].strip()) or \
           re.match(u"^(요\\s*약|·국문요약|Keywords?|중심어|차\\s*례|要\\s*旨|概\\s*要|抄\\s*録|要\\s*約)", t.strip()):
            stops.append(u["box"][1])

    # 作者区扫描须跳过另一标题块(英文题 t_en 下会扫到日文题 t_ko, 反之亦然)与栏目名 Section-header
    # (如日文「総 説/解説/特集」, 42_185 实证: 総説+日文题被误当作者)。
    # (2026-11-12 T-20261112-WB-META2) 但标题块可能含作者行(52_230725 实证: 英题名块 u0_3 内
    # 第二行即「小暮 敏博(Toshihiro KOGURE)」), 整块跳过会漏作者。改为「跳过标题首行, 仍扫后续行」。
    _title_uids = {u["uid"] for u in (t_ko, t_en) if u is not None}
    _title_head_lines = {u["uid"]: (u["main_text"] or "").split("\n")[0].strip()
                         for u in (t_ko, t_en) if u is not None}

    def _zone(top_u):
        if top_u is None:
            return []
        zstop = [y for y in stops if y > top_u["box"][3] + 2]
        limit = min(zstop) if zstop else top_u["box"][3] + 0.32 * H
        out = []
        for u in j0["unified"]:
            if u.get("cross_page", {}).get("role"):
                continue
            if u["type"] in ("Page-header", "Page-footer", "Page-number", "Footnote"):
                continue
            y1 = u["box"][1]
            if y1 < top_u["box"][3] - 4 or y1 >= limit - 2:
                continue
            # 栏目名 Section-header(総説/解説/特集等)整块跳过: 不是作者, 也非正文节头(标题区上沿)
            if u["type"] == "Section-header" and JP_SECTION_TAG.match((u["main_text"] or "").strip()):
                continue
            is_title_u = u["uid"] in _title_uids
            head_line = _title_head_lines.get(u["uid"])
            for ln in (u["main_text"] or "").split("\n"):
                s = ln.strip()
                if not s:
                    continue
                # 标题块: 只跳过标题首行本身, 后续行(作者行)仍入作者区(52_230725 实证)
                if is_title_u and head_line and s == head_line:
                    continue
                if ABSTRACT_START.match(s) or JP_ABS_INLINE.match(s):
                    # 内联摘要头(英/韩/日「要旨:」)即作者区边界: 作者行与要旨同块时(40_10569 实证
                    # OCR 把作者区+要旨合并进一个 Text 块), 到要旨即止, 后续摘要正文不入作者。
                    limit = min(limit, y1)
                    break
                if JP_SECTION_TAG.match(s):
                    continue   # 栏目名行(如「総 説」)不作作者
                out.append((s, u))
        return out

    zone_lines = _zone(t_ko)
    if t_en is not None:
        zone_lines += [z for z in _zone(t_en) if z not in zone_lines]
    affil_notes = {}      # marker -> affiliation(来自脚注)
    affil_notes_all = []  # (2026-11-13) 同号多值保留: 同一编号常有日/英两套脚注(2025_1 实证), dict 会被后者覆盖
    affil_foot_all = []   # (2026-11-11) 机构脚注去重列表(供无上标关联时的日文/机构兜底)

    def _affil_marker_line(s):
        """机构脚注行归一化: LaTeX 上标 '$ ^{1)} $熊本…'(40_10569 实证) 与裸上标 '^{1)} 京都…'
        (43_10814 实证) 折成 '1) 熊本…' 再匹配 MARKER_LINE。返回 (marker, 机构文本) 或 None。"""
        # 2026-12-01[T-20261202-JP-AFFIL-RECALL] HTML 上标标记 `<sup>1）</sup>福岡大学…` 归一成
        # '1) 福岡大学…'。旧写法只认 LaTeX/裸上标, 这类行整条进不了 affil_notes
        # (00796/01341/02091 等 31 处实证)。
        _html = re.match(r"^\s*<\s*sup\s*>\s*([^<]{1,12}?)\s*<\s*/\s*sup\s*>\s*", s)
        if _html and re.match(u"^[\\*†‡§\\d,，]+$", _html.group(1).strip().rstrip(u")）")):
            s = _html.group(1).strip().rstrip(u")）") + ") " + s[_html.end():].strip()
        _latex = SUP_LATEX.match(s)
        if _latex:
            s = _latex.group(1).strip().rstrip(")") + ") " + s[_latex.end():].strip()
        else:
            # (2026-11-12 T-20261112-WB-META2) 裸上标 '^{1)} 京都…' 归一为 '1) 京都…'(右括号在花括号内)
            _bare = re.match(r"^\^\{\s*([\*\d,，\)]+)\s*\}(\s*)", s)
            if _bare:
                s = _bare.group(1).rstrip(")") + ") " + s[_bare.end():].strip()
        # (2026-11-13) 星号+数字编号: '$ ^{*1} $同志社…' 归一成 '*1) 同志社…' 后被 MARKER_LINE 的
        # '\*{1,4}' 只吃到 '*' 就断, 机构文本被污染成 '1) 同志社…'(2025_1 实证, 5 人 affiliation 全空)。
        m2 = re.match(u"^\\*{1,4}\\s*\\d{1,2}\\)?\\s*(.+)$", s, re.S)
        if m2:
            return re.match(u"^(\\*{1,4}\\s*\\d{1,2})", s).group(1).replace(" ", ""), m2.group(1).strip()
        m = MARKER_LINE.match(s)
        if m:
            return m.group(1).strip(), m.group(2)
        # (2026-11-26 T-20261126-AFFIL-MAP) 无右括号的编号行: '1 独日本原子力研究開発機構 … 大洗駐在'
        # (00256 实证: MARKER_LINE 只认 '1)', 两条 JAEA 机构线整条漏收, 3 位作者全落到第 3 作者的东工大)。
        # 仅接受"1-2 位数字 + 空白/顿号"开头, 且调用方仍会要求机构头词, 正文编号列表不会误入。
        m3 = re.match(u"^(\\d{1,2})\\s*[.．、]?\\s+(.+)$", s, re.S)
        if m3:
            return m3.group(1), m3.group(2).strip()
        return None

    def _affil_nomarker(s):
        """无编号的机构行(2026-12-01[T-20261202-JP-AFFIL-RECALL])。

        日文期刊的脚注常把单位直接跟罗马拼音姓名写在一起:
        'Katsuhiro YAMAMOTO 大阪府教育センター科学教育部 主任研究員工学修士。'(00032 实证);
        也有 '著者所属：日本大学歯学部放射線学教室，…' 这类带前缀的。只在**行首姓名/前缀可剥离**
        且剥离后仍含日文机构头词时收录, 英文脚注(致谢/版权/编辑声明)不进这条。
        """
        t = (s or "").strip()
        if not t or len(t) > 160:
            return None
        t = re.sub(r"^\s*<\s*sup\s*>[^<]{0,12}<\s*/\s*sup\s*>\s*", "", t)
        t = re.sub(u"^(?:著者所属|所属|連絡先|Authors?'?\\s+affiliations?)\\s*[:：]\\s*", "", t, flags=re.I)
        t = re.sub(r"^[A-Z][A-Za-z.\-']*(?:\s+[A-Z][A-Za-z.\-']*)+\s+", "", t)
        t = re.sub(u"^[\\*†‡§＊]\\s*", "", t)
        t = t.strip(" ,，、·•")
        if not t or len(t) > 140:
            return None
        if re.match(u"^(?:Received|Accepted|Revised|Corresponding|E-?mail|DOI|©)", t, re.I):
            return None
        # 章节号/带引号的标题不是机构('4.3 「図書館が媒介しうる本」の概要', 00074 实证)
        if re.search(u"[「」『』]", t) or re.match(u"^\\d+(?:\.\\d+)+\\s", t):
            return None
        _mh = JP_AFFIL_HEAD.search(t) or _JP_AFFIL_EXTRA.search(t)
        if not _mh:
            return None
        # 机构头词必须靠前: 正文句子里的「…高等学校…」常在 40 字之后(02481 实证:
        # '私たちは，高校化学指導要領の範囲のテーマを…' 被当成机构)
        if _mh.start() > 60 or len(t) > 120:
            return None
        # 整行是句子(多处句末标点)时不当机构
        if len(re.findall(u"[。．]", t)) >= 2:
            return None
        return ("", t)

    # 机构脚注收集: 保留对「普通 Footnote」的跨页过滤, 但机构标记行('* 東京大学…' / '$ ^{1)} $熊本…')
    # 即使在跨页脚注块(cross_page.role='tail')里也应收录(日文综述机构常在跨页脚注, 52_230302/40_10569 实证)。
    for u in j0["unified"]:
        if u["type"] != "Footnote":
            continue
        if u.get("cross_page", {}).get("role") and not any(
                (AFFIL_HEAD.search(ln) or JP_AFFIL_HEAD.search(ln) or _JP_AFFIL_EXTRA.search(ln))
                and (_affil_marker_line(ln.strip()) or _affil_nomarker(ln.strip()))
                for ln in (u["main_text"] or "").split("\n")):
            continue
        _prev = ""
        for ln in (u["main_text"] or "").split("\n"):
            s = ln.strip()
            hit = _affil_marker_line(s)
            if not hit and not re.match(u"^(?:責任著者|著者連絡先|連絡先|Corresponding|Correspondence)",
                                        _prev, re.I):
                # '責任著者：〒…' 的下一行常是通讯地址(43_10814 实证), 不是署名机构
                hit = _affil_nomarker(s)
            _prev = s
            if not hit:
                continue
            # (2026-11-26 T-20261126-AFFIL-MAP) 一行并列多机构('…薬剤部、$ ^{2} $ネットワーク管理室')
            # 时按行内标记拆开, 各自入库; 否则第 2 个机构会被当成第 1 个的尾巴(02145/01529 实证)。
            _pieces = _affil_pieces(hit[1]) if _SUP_TOKEN.search(hit[1]) else [([hit[0]], hit[1])]
            for _mks, _raw in _pieces:
                val = (_raw or "").strip(" ,，、·•")
                if not val or not (AFFIL_HEAD.search(val) or JP_AFFIL_HEAD.search(val)
                                   or _JP_AFFIL_EXTRA.search(val) or ROLE_WORDS.search(val)):
                    continue
                # (2026-11-11 精确性) 机构行截断: 'Corresponding author' 之后常粘入正文
                # (unify 把正文误并入 Footnote 块, 52_230302 实证: '...E-mail: xxx, Corresponding
                #  author は，鉄一水素二元系に…'), 机构信息到 Corresponding author 即止。
                cut = re.search(r"Corresponding\s+author|E-mail\s*:", val, re.I)
                if cut:
                    # 保留 'Corresponding author' 前的机构主体; 若含 E-mail 则截到 E-mail
                    val = val[:cut.start()].rstrip(" ,·•")
                key = (_mks[0] if _mks else hit[0])
                affil_notes[key] = val
                affil_notes_all.append((key, val))
                if val not in affil_foot_all:
                    affil_foot_all.append(val)
    # 解析作者行(行内有 2-4 音节韩文名/日文名/罗马锚/上标残留 才算)
    authors = []
    affils_zone = []   # [{"markers": ["1"], "text": "東京大学…"}]  (2026-11-26: 由纯字符串改为带标记)
    affil_ambiguous = []   # 无法按编号定位、且区内机构不唯一的作者名(留空并留痕, 不瞎猜)
    affil_paren = []   # (2026-12-01[T-20261202-JP-AFFIL-RECALL]) 作者行内括注机构

    # 作者行内括注机构: '企画・司会・指定討論者 藤 田 哲 也 (法 政 大 学）' / '○新垣 和 (福島大学)' /
    # '金 江玟、… (産総研 太陽光発電研究センター)'。日文常被 OCR 逐字空格化('法 政 大 学'),
    # 判头词前先删空格; 括注里出现年月日/会员身份的是会务信息, 不是单位。
    _PAREN_AFFIL = re.compile(u"[（(]([^（）()]{2,60})[）)]")

    def _clean_affil_text(t):
        """机构串清洗: 去 <sup>/LaTeX 上标/装饰星号, 压空白, 只对逐字空格的 CJK 去空格。

        '法 政 大 学'(00010) 这类 OCR 逐字空格要还原成 '法政大学';
        'Meiji University of Integrative Medicine, Kyoto' 的词间空格必须保留。
        """
        t = re.sub(r"<\s*sup\s*>[^<]{0,12}<\s*/\s*sup\s*>", "", t or "")
        t = re.sub(r"\$\s*\^\{[^}]*\}\s*\$", "", t)
        t = re.sub(r"\^\{[^}]*\}", "", t)
        t = t.replace("$", "")
        # 地址/会员身份不是机构名的一部分(验收要求: 机构串不含地址/会员标记)
        t = re.sub(u"[（(][^（）()]{0,80}〒[^（）()]{0,120}[）)]", "", t)
        t = re.sub(u"〒\\s*\\d{3}[-－]\\d{4}.*$", "", t)
        t = re.sub(u"[（(]?\\s*〒.*$", "", t)
        t = re.sub(u"(?:正会員|学生会員|非会員|上級会員|名誉会員|特別会員|ジュニア会員|シニア会員)", "", t)
        t = re.sub(u"^[∗✱※＊\\*]+\\s*", "", t)
        t = re.sub(u"^(?:当時|現在)[、,]\\s*", "", t)
        # 英文机构的行内地址: 'Kubota Corporation, 64, Ishizukita-machi, …' → 截到门牌号
        t = re.split(u",\\s*\\d", t)[0]
        # 尾部 'City 606-8502, Japan.'
        t = re.sub(u",\\s*[A-Za-z\\-. ]{0,24}\\s*\\d{3}[-－]\\d{4},\\s*Japan\\.?$", "", t)
        t = re.sub(u",\\s*Japan\\.?$", "", t)
        # 邮箱不是机构名(00180 'Nihon University, mochi@bit…' 实证)
        t = re.sub(r",?\s*[^\s,，]*@[^\s,，]*", "", t)
        t = re.sub(u"\\s*[（(]\\s*[)）]\\s*$", "", t)
        t = re.sub(u"[\\s\u3000]+", " ", t).strip(" ,，、·•／/")
        # 带引号的串是标题/正文引用, 不是机构名(00074 '4.3 「図書館…」の概要'、01076 实证)
        if re.search(u"[「」『』]", t):
            return ""
        # 作者行(带括号单位)整行不是机构: '○長瀬 純太（信州大学） 浅野 良晴（信州大学'
        # (00235 实证: 8 条作者行整串进了 affiliations)。括号里的单位由 _paren_affils 单独收。
        if re.match(u"^(?:○|〇)?\\s*[^\\s（(]{1,12}\\s+[^\\s（(]{1,12}\\s*[（(]", t):
            return ""
        if re.fullmatch(u"(?:[\\u3040-\\u30ff\\u4e00-\\u9fff]\\s)+[\\u3040-\\u30ff\\u4e00-\\u9fff]", t):
            t = re.sub(u"[\\s\u3000]", "", t)
        return t

    def _paren_affils(s):
        out = []
        for m in _PAREN_AFFIL.finditer(s):
            inner = m.group(1).strip()
            if not inner or re.search(u"[年月日]|会員|申込|締切|参加費", inner):
                continue
            # 括注后紧跟邮箱/「まで」的是联络方式, 不是单位
            # (01076 实证: '…もしくは, 原(岐阜大学)まで:hara@info.gifu-u.ac.jp')
            _tail = s[m.end():m.end() + 25]
            if re.search(r"@|まで|迄|E-?mail", _tail, re.I):
                continue
            f = re.sub(u"[\\s\u3000]", "", inner)
            if len(f) < 3:
                continue
            if JP_AFFIL_HEAD.search(f) or _JP_AFFIL_EXTRA.search(f):
                out.append(_clean_affil_text(inner))
        return out

    def _push_affil_line(s):
        """机构行入区: 先剥行首上标并拆行内多编号, 再逐段入库(带编号)。"""
        for mks, txt in _affil_pieces(s):
            txt = re.sub(ROLE_WORDS, "", txt).strip("() （）").strip()
            if txt:
                affils_zone.append({"markers": mks, "text": txt})

    for s, u in zone_lines:
        # (2026-12-02 T-20261202-JP-AUTHOR-VALUE) 作者区被扩到摘要/关键词区时, 整行正文
        # (含「。」) 或关键词/小节标签行会被 _parse_author_line 切成伪作者
        # (00032 '屋久島は/亜熱帯…'、00028 'キーワード 大容量伝送…'、00539 摘要正文)。
        # 这类行恒不是作者行, 直接跳过; 机构行不含句末标点, 不受影响。
        if _AUTHOR_SKIP_LINE.search(s):
            continue
        # (2026-11-11 修复日文) 机构行判定: 命中日文机构头(株式会社/大学/研究科等)即归 affils_zone,
        # 不再要求低仮名比例——片假名公司名(フォーネスライフ株式会社)仮名比例高, 旧条件会漏判,
        # 导致机构行被 _parse_author_line 误当作者(5_55 实证)。英文机构仍要求低 CJK 比例。
        _jp_affil = JP_AFFIL_HEAD.search(s) and not AFFIL_HEAD.search(s)
        # (2026-11-12 T-20261112-WB-META2) 英文机构行(如 'Department of Anatomy, Showa Medical
        # University School of Medicine')含逗号, 旧条件 '无逗号' 会漏判, 被 _parse_author_line 误当
        # 英文作者(42_93 实证: 机构行被切成 'Department of Anatomy' + 'Showa Medical University
        # School of Medicine' 两个伪作者, 污染 roman_pool 数量)。改以「强机构词」判定: 纯英文行
        # 含强机构词(Department/University/School/Center 等)即归机构, 不再要求无逗号。
        _en_affil_strong = (_hangul_ratio(s) < 0.2 and _japanese_ratio(s) < 0.1
                            and bool(EN_AFFIL_STRONG.search(s)))
        # (2026-11-26 T-20261126-AFFIL-MAP) 土木学会式机构行: '^{1} 正会員 工修 東京電力(株) 工務部（〒…）'
        # —— 公司名不含大学/研究所等头词(旧 _jp_affil 判否), 但"上标 + 会员身份"是明确机构行标志;
        # 5 行里只有含"大学"的第 5 行入区, 其余 4 位作者全被挂到第 5 作者单位(01277 实证)。
        _sup_affil = False
        if re.match(u"^\\$?\\s*\\^\\{", s) or re.match(u"^<sup>", s):
            _ap = _affil_pieces(s)
            _sup_affil = bool(_ap) and bool(_ap[0][0]) and bool(
                re.match(u"^(?:正会員|学生会員|学生員|非会員|会員|名誉会員|特別会員|工博|工修|博（|修（)", _ap[0][1]))
        # (2026-12-09 T-20261209-FRONT-STAR) 学会抄録集『★ 姓名 (所属) 姓名 (所属)』行:
        # 必须先于机构行分支处理——整行含「大学」，旧逻辑会把它当机构行 push 进 affil 区并 continue，
        # 作者全丢（00560/00124/00099 实证）。
        _star_pairs = parse_star_affil_line(s) if _STAR_MARK.match(s) else []
        if _star_pairs:
            for _nm, _af in _star_pairs:
                authors.append({"name": _nm, "affiliation": _af, "markers": [],
                                "roman": None, "roman_source": False, "role": None,
                                "uid": u["uid"], "page": 1, "box": u["box"]})
                if _af not in affil_paren:
                    affil_paren.append(_af)
            continue
        if (re.fullmatch(u"[\\(（].+[\\)）]", s) and (AFFIL_HEAD.search(s) or JP_AFFIL_HEAD.search(s))) or \
           _jp_affil or \
           _en_affil_strong or \
           _sup_affil or \
           ((_hangul_ratio(s) < 0.2 and _japanese_ratio(s) < 0.1) and (AFFIL_HEAD.search(s) or JP_AFFIL_HEAD.search(s)) and "," not in s):
            _push_affil_line(s)
            continue
        # (2026-11-26) 非机构行里的表格说明/图注排除: 含冒号, 或以 凡例/図/表/注 起头, 或整行
        # 是无分隔符的长 CJK 短语(00619_jjsidre 实证: '凡例：新築'、
        # '水源增強等老朽化対策大規模地震対策等' 被 _parse_author_line 当作者)。
        # 必须放在机构行判定之后: 日文机构行本身常带全角冒号与长串地名
        # ('フォーネスライフ株式会社：103-0023 東京都…', 5_55/9_1/42_103 实证), 先排除会误伤机构。
        if re.search(u"[：:]", s) or re.match(u"^(?:凡\\s*例|図|表|注|資料|出典)", s):
            continue
        if not re.search(u"[\\s·•，,、]", s) and len(_fold(s)) > 12 \
                and _japanese_ratio(s) > 0.3:
            continue
        if len(_fold(s)) > 80 and not re.search(u"[·•]", s):
            # 长行无作者分隔符 → 更像正文/摘要, 仅取首段尝试。
            # (2026-11-12 修复日文) 日文作者行常以「空格 + 上标 marker」分隔多位作者(40_10569 实证:
            # '本田 省二 $ ^{1)} $ 徳永 誠 …' 13 位作者 >80 折叠字符, 无 '·'), 含上标 marker 即作者行, 放行。
            _has_sup = bool(re.search(u"\\^\\{?[\\*\\d]", s)) or bool(_STAR_MARK.match(s))
            if not _has_sup and not re.match(u"^[가-힣]{2,4}[一-鿿々〆ぁ-ゖァ-ヶ]{2,8}?[\\(（ ]", s):
                continue
        # (2026-11-11 扩展日文) 排除投稿/接收日期行(如 '(受付 2020 年 9 月 30 日…受理…)'),
        # 含'年/月/日'日期且被全角括号包裹, 非作者(5_55 实证)
        if re.search(u"[年月日]", s) and re.search(u"受付|改訂|受理|Received|Accepted|Revised|投稿", s):
            continue
        _pa = _paren_affils(s)
        parsed = _parse_author_line(s, u, affil_notes)
        if not parsed:
            # 学会抄録集『★ 姓名 (所属) 姓名 (所属)』式作者行兜底（00560 实证）
            for _nm, _af in parse_star_affil_line(s):
                parsed.append({"name": _nm, "affiliation": _af, "markers": []})
        if _pa:
            for _t in _pa:
                if _t not in affil_paren:
                    affil_paren.append(_t)
            if len(parsed) == 1 and not parsed[0].get("affiliation"):
                parsed[0]["affiliation"] = _pa[0]
        # (2026-11-11 修复) en_side 判定须与 _parse_author_line 的 en_line 一致: 含 CJK 汉字即非英文侧,
        # 否则纯汉字日文名(古市真木雄)被误标 roman_source, 在第 281 行被全部过滤(5_55 实证)
        en_side = _hangul_ratio(s) < 0.2 and _japanese_ratio(s) < 0.1 \
            and not re.search(u"[一-鿿々〆]", s)
        for p in parsed:
            p["uid"] = u["uid"]
            p["page"] = 1
            p["box"] = u["box"]
            if en_side:
                p["roman_source"] = True   # 英题下作者区=罗马拼音来源, 事后链接到韩文作者
        authors.extend(parsed)
        if not parsed and (AFFIL_HEAD.search(s) or JP_AFFIL_HEAD.search(s)):
            _push_affil_line(s)
    # (2026-11-26 T-20261126-AFFIL-MAP) 首条机构行无编号、后面几条有编号时, 首条按惯例就是 1 号
    # (01398_proee2005a 实证: 作者行下方紧跟 '独立行政法人土木研究所…交流研究員（〒…）' 无编号,
    # 后两条为 '²…上席研究員' / '$ ^{3} $…主任研究員')。仅当 1 号未被占用时补。
    if affils_zone and not affils_zone[0]["markers"]:
        _used = set(m for z in affils_zone[1:] for m in z["markers"])
        if "1" not in _used:
            affils_zone[0]["markers"] = ["1"]
    # 机构脚注配对(上标集合→机构) + 罗马拼音锚/序链接
    def _norm_roman(s):
        return re.sub(r"[^a-z]", "", (s or "").lower())

    def _nums_of_key(k):
        """标记键 → 数字列表: '1,*'→['1'], '2,3)'→['2','3'], '*1'→['1'], '1*'→['1']。"""
        out = []
        for part in re.split(u"[,，、;；\\s]+", (k or "").strip()):
            # (2026-11-26) 逐段找数字: '$ ^{1*} $'(通讯作者星号后置) 的 '1*' 也要能对上 1 号
            for n in re.findall(r"\d+", part):
                if n not in out:
                    out.append(n)
        return out

    # (2026-12-01[T-20261202-JP-AFFIL-RECALL]) 首页跨区机构扫描。
    # 有的刊把「1) 大阪府教育センター…」放在摘要之后(作者区之外), 有的把单位写在作者行尾的
    # 括注里, 有的标题块被 OCR 合并成整页导致作者区的上下界全错(00063 实证: 题名块 box 覆盖
    # 到 y=1100, 作者行 y=236 反而被判"在标题上方")。这里按**行级强信号**兜底收录:
    #   ① 行首带编号标记(LaTeX/裸上标/<sup>/*/†) 且带强机构头, 行 ≤160 字、无句末标点;
    #   ② 行内含括注且括注内是机构(00063 '…(産総研 太陽光発電研究センター)')。
    # 参考文献区之后不再扫(题名/出版社会误入), 只进 affiliations, 不参与作者配对。
    affil_sweep = []

    def _strip_trailing_author(txt):
        """机构串尾巴上粘的作者名去掉('長浜赤十字病院脳神経外科 伊藤清佳', 43_10814 实证)。

        只在尾 token 与已解析作者名(折叠后)全等或为其后缀时剥, 不猜。
        """
        toks = (txt or "").split()
        while len(toks) > 1:
            last = re.sub(u"[\\s\u3000]", "", toks[-1])
            hit = False
            for a in authors:
                an = re.sub(u"[\\s\u3000]", "", a.get("name") or "")
                if an and (an == last or (len(last) >= 2 and an.endswith(last))):
                    hit = True
                    break
            if not hit:
                break
            toks.pop()
        return " ".join(toks)

    _ref_y = None
    for _u in j0["unified"]:
        _hd = (_u["main_text"] or "").split("\n")[0].strip()
        if re.match(u"^(?:References|REFERENCES|Reference|参考文献|文\\s*献|引用文献|Literature\\s+Cited)", _hd):
            _ref_y = _u["box"][1] if _ref_y is None else min(_ref_y, _u["box"][1])
    for _u in j0["unified"]:
        if _u["type"] in ("Page-header", "Page-footer", "Page-number"):
            continue
        if _ref_y is not None and _u["box"][1] >= _ref_y - 2:
            continue
        for ln in (_u["main_text"] or "").split("\n"):
            s = ln.strip()
            if not s:
                continue
            if "<td>" in s:
                # 表格型首页(00811 研究会案内): 单元格里就是单位名, 只收短且像单位的格
                for _cell in re.findall(u"<td>([^<]{2,30})</td>", s):
                    _cf = re.sub(u"[\\s\u3000]", "", _cell).strip()
                    # 只要「单位本体」: 学会/协会/会報/讲座/研讨会字样说明这是活动通知或刊名
                    # (01298 '日本鱗翅目学会会報'、01351 '第326回 CBI学会研究講演会(東京大学山上会館)')
                    if re.search(u"[。．]", _cf) or re.search(
                            u"会報|講座|セミナー|シンポジウム|学会|協会|大会|講演会|研究会|討論会|講習会|総会|部会|例会|会館|賞", _cf):
                        continue
                    if re.search(u"大学|大学院|研究科|研究所|学校|病院|センター|機構|株式会社|法人|\\(株\\)", _cf):
                        if not any(_cf == re.sub(u"[\\s\u3000]", "", x) for x in affil_sweep):
                            affil_sweep.append(_cell.strip())
                continue
            if len(s) > 300:
                continue
            if len(re.findall(u"[。．]", s)) > 1:
                continue
            _cand = []
            if re.match(r"^(?:\$?\s*\^\{\s*[\*\d,，]+\s*\}?\s*\$?|<\s*sup\s*>|[\*†‡]|\d{1,2}[).、．])", s) and len(s) <= 160:
                _t = _affil_marker_line(s) or _affil_nomarker(s)
                if _t and _t[1]:
                    _cand.append(_t[1])
            _cand += _paren_affils(s)
            _cand = [_clean_affil_text(x) for x in _cand]
            for c in _cand:
                f = re.sub(u"[\\s\u3000]", "", c).strip(" ,，、·•")
                if len(f) < 4 or len(f) > 120:
                    continue
                if not (JP_AFFIL_HEAD.search(f) or _JP_AFFIL_EXTRA.search(f)):
                    continue
                if any(f == re.sub(u"[\\s\u3000]", "", x) for x in affil_sweep):
                    continue
                affil_sweep.append(_strip_trailing_author(c.strip(" ,，、·•")))

    for a in authors:
        _marker_nums = []
        for mk in a["markers"]:
            # (2026-11-13) 星号前缀归一: 日文作者上标 '*1' 与机构脚注 '1) 同志社…' 是同一编号体系
            # (2025_1 实证: 作者 '*1..*5' vs 脚注 '1)..5)' 直接全等比较不命中, 5 人 affiliation 全空)。
            # (2026-11-26 T-20261126-AFFIL-MAP) 逐编号配对: '$ ^{1,*} $'(通讯作者星号) 与 '2,3)'
            # 旧代码整串比对, '1,*' 既不是 '1' 也不是 '*', 一个脚注都配不上 → 全体落到 affils_zone[0]
            # (00256/01026/01398 实证)。按编号顺序取第一个能配上的, 即第一单位(=署名顺序主单位)。
            for n in _nums_of_key(_marker_key(str(mk).strip())):
                if int(n) not in _marker_nums:
                    _marker_nums.append(int(n))
        for n in _marker_nums:
            vals = [nv for (nk, nv) in affil_notes_all
                    if str(n) in _nums_of_key(_marker_key(nk.strip()))]
            if not vals:
                continue
            # 同一编号常有日/英两套脚注('*1 同志社…' 与 '*1 Graduate School…'), 取文档中后出现者
            # (2025_1 的日文脚注在后 → 得日文机构; 52_230302 的英文脚注在后 → 保持原英文结果不变)。
            _pick = vals[-1]
            mrole = ROLE_WORDS.search(_pick)
            a["affiliation"] = a["affiliation"] or _clean_affil_text(_strip_trailing_author(
                ROLE_WORDS.sub("", _pick).strip(" ,·•")))
            a["role"] = a["role"] or (mrole.group(1) if mrole else None)
            break
        if a["affiliation"] is None and any(str(mk).strip() == "*" for mk in a["markers"]):
            # 只写 '*' 的刊物('* 東京大学…'): 作者标记也是裸星号。
            # 注意: 无标记作者不走这条(页眉作者会被误挂到通讯作者单位, 52_230302 golden 实证)。
            _star = [nv for (nk, nv) in affil_notes_all if nk.strip() == "*"]
            if _star:
                a["affiliation"] = _strip_trailing_author(
                    ROLE_WORDS.sub("", _star[-1]).strip(" ,·•"))
        if a["affiliation"] is None and affils_zone:
            # (2026-11-11 扩展日文) 机构在正文而非脚注时(5_55 实证), 从 affils_zone 按编号匹配。
            # (2026-11-26) 区条目已带编号; 匹配不到时只在"全篇唯一机构"时兜底, 多机构一律留空留痕 ——
            # 旧行为 affils_zone[0] 会把第 1 作者的机构发给所有人(00856/01543/00167 实证)。
            _hits = [z["text"] for z in affils_zone
                     if set(z["markers"]) & set(str(n) for n in _marker_nums)]
            if _hits:
                a["affiliation"] = _hits[0]
            else:
                _uniq = []
                for z in affils_zone:
                    if z["text"] not in _uniq:
                        _uniq.append(z["text"])
                if len(_uniq) == 1:
                    a["affiliation"] = _uniq[0]
                elif not _marker_nums:
                    # 作者本身没有任何上标(页眉/连写作者): 无从核对, 沿用"首个机构"兜底
                    # (42_103/42_185/42_93 golden 实证: 这 3 篇的作者只在 running head 出现)
                    a["affiliation"] = affils_zone[0]["text"]
                else:
                    affil_ambiguous.append(a.get("name") or "")
    roman_pool = [a for a in authors if a.get("roman_source")]
    ko_authors = [a for a in authors if not a.get("roman_source")]
    # (2026-11-12 T-20261112-WB-META2) 连写姓名切分: 日文作者被 OCR 连写成一个 name
    # (42_93 实证: '本田 一穂 康 徳東 川西 邦夫' = 3 位作者无分隔符无上标), 而英文侧 roman_pool
    # 有 N 位罗马拼音作者。当日文侧仅 1 个连写作者、其 name 按空格切出 2N 个 CJK token 时,
    # 按「姓 名」两 token 一组切分成 N 位作者, 再与 roman_pool 顺序链接罗马拼音。
    if len(roman_pool) >= 2 and len(ko_authors) == 1 and not ko_authors[0].get("roman"):
        _nm = (ko_authors[0].get("name") or "").strip()
        _toks = re.findall(u"[一-鿿々〆ぁ-ゖァ-ヶ가-힣]+", _nm)
        if len(_toks) == 2 * len(roman_pool) and all(1 <= len(t) <= 4 for t in _toks):
            _pairs = [u" ".join(_toks[i:i + 2]) for i in range(0, len(_toks), 2)]
            _base = {k: v for k, v in ko_authors[0].items()}
            _new = []
            for _pr in _pairs:
                _a = dict(_base)
                _a["name"] = _pr
                _a["markers"] = []
                _new.append(_a)
            ko_authors = _new
    if roman_pool and ko_authors:
        if len(roman_pool) == len(ko_authors):          # 顺序链接(895567 同序实证)
            for ka, ra in zip(ko_authors, roman_pool):
                ka["roman"] = ka["roman"] or ra["name"]
        else:                                            # 锚链接(括号罗马拼音)
            for ka in ko_authors:
                if ka.get("roman"):
                    continue
                tgt = _norm_roman(ka.get("roman_hint") or "")
                for ra in roman_pool:
                    if tgt and tgt in _norm_roman(ra["name"]):
                        ka["roman"] = ra["name"]
                        break
    authors = ko_authors
    if affil_ambiguous:
        # 只留最终作者(解析期会有地址行/正文行被切成的候选作者, 后续被过滤掉, 不该留在留痕里)
        _names = set(a.get("name") or "" for a in authors)
        affil_ambiguous = [n for n in affil_ambiguous if n in _names]
    # (2026-11-11 扩展日文) 兜底: 首页无作者区时, 从全文档页眉 running head 识别
    # 「姓名・姓名」形态作者(日文综述「解説・資料」栏目: 作者在奇数页页眉, 如 '森 悠一郎・鍵 裕之')。
    # 保守约束: 仅当 authors 为空; 行由「・」分隔的 2-4 段 CJK 名组成; 且与标题/期刊名折叠值不同。
    if not authors:
        head_auth = []
        for p in sorted({int(re.match(r"page_(\d+)\.json$", f).group(1))
                         for f in os.listdir(udir) if re.match(r"page_\d+\.json$", f)}):
            try:
                pj = json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8"))
            except Exception:
                continue
            for u in pj.get("unified", []):
                if u.get("type") != "Page-header":
                    continue
                s = (u.get("main_text") or "").strip()
                if u"・" not in s and u"·" not in s:
                    continue
                parts = re.split(u"[・·]", s)
                parts = [p.strip() for p in parts if p.strip()]
                if not (2 <= len(parts) <= 4):
                    continue
                # 每段须是「2-8 字 CJK(汉字/仮名/谚文)名」(允许内含单个空格分隔姓与名)
                if not all(re.fullmatch(u"[一-鿿々〆ぁ-ゖァ-ヶ가-힣]{1,6}(?:\\s[一-鿿々〆ぁ-ゖァ-ヶ가-힣]{1,6})?", x)
                           for x in parts):
                    continue
                # 排除栏目标签(如 '解説・資料' 全段无空格, 无姓名结构): 至少一段含空格(姓 名分隔)
                if not any(u" " in x for x in parts):
                    continue
                fold_s = _fold(s)
                if fold_s in (t_ko and _fold(t_ko["main_text"] or ""), t_en and _fold(t_en["main_text"] or "")):
                    continue   # 排除标题型 running head
                if head_auth and _fold(head_auth[0]["name"]) != fold_s:
                    continue   # 只接受稳定复现的作者 running head
                head_auth = [{"name": _author_entry_clean(_clean_author_name(x)), "markers": [], "affiliation": None,
                              "role": None, "roman": None} for x in parts]
                head_auth = [h for h in head_auth if h["name"]]
                break
        if head_auth:
            authors = head_auth
    # (2026-12-02 T-20261202-JP-AUTHOR-VALUE) 最终闸门: 关键词词条不是作者。
    # 关键词取自本目录已有 metadata(m3 阶段已写), 缺失时这道闸自动失效。
    try:
        _ctx = json.load(io.open(os.path.join(doc_dir, "metadata.json"), encoding="utf-8"))
    except Exception:
        _ctx = {}
    authors = filter_author_entries(authors, collect_keyword_set(_ctx))
    affils = []
    for a in authors:
        if a["affiliation"] and a["affiliation"] not in affils:
            affils.append(a["affiliation"])
    for _z in affils_zone:
        # (2026-11-11) 去上标前缀(^{1})再收录, 与作者关联的去前缀机构对齐去重
        # (2026-11-26) 入区时已剥前缀; 此处保留一道兜底(旧审计/外部调用可能仍传带前缀的串)
        v = _strip_trailing_author(
            re.sub(u"^(?:\\$\\s*)?\\^\\{?\\d+\\}?\\s*(?:\\$)?\\s*", "", _z["text"]).strip())
        if v and v not in affils:
            affils.append(v)
    for v in affil_paren:
        # (2026-12-01[T-20261202-JP-AFFIL-RECALL]) 作者行内括注机构(00010/00063/00133 等)
        if v and v not in affils:
            affils.append(v)
    for v in affil_sweep:
        # (2026-12-01[T-20261202-JP-AFFIL-RECALL]) 首页跨区扫描到的机构行
        if v and v not in affils:
            affils.append(v)
    # (2026-11-11 扩展日文) 机构兜底: 首页脚注里 '标记) 机构' 行(如 '* 東京大学大学院理学系研究科…')
    # 即便作者来自页眉、无上标关联, 也把脚注机构收录进 affiliations(用去重列表, 避免同标记覆盖)。
    for v in affil_foot_all:
        v = _strip_trailing_author(v)
        if v and v not in affils:
            affils.append(v)
    # (2026-11-26) 剥 LaTeX 上标前缀/投稿历程尾巴, 并剔掉整条其实是摘要/正文/参考文献的
    # 假机构(首页脚注区解析错位: 'あらまし …' / '[1] H. Amitsuka…' 被当成机构)
    # (2026-12-01[T-20261202-JP-AFFIL-RECALL]) 统一清洗: 所有来源(脚注/区内/括注/扫描)都过一遍
    # 去地址、去会员身份、压空白, 再交给 clean_affiliations 做最终过滤。
    _seen_a, _clean_a = set(), []
    for _v in affils:
        _v = _clean_affil_text(_v)
        if _v and _v not in _seen_a:
            _seen_a.add(_v)
            _clean_a.append(_v)
    affils = clean_affiliations(_clean_a)

    def _best_text(u):
        """题名取值: 主读法之外, 若各渠道 dice 与主读法≥0.8, 取断行/空格最多者(dots 断行='\n' 版
        本即带空格的正确形态); 多行块按主读法首行的折叠长度截前缀(英题名+韩作者行同块形态)。"""
        mt = u.get("main_text") or ""
        cands = [r["text"] for r in (u.get("readings") or [])
                 if (r.get("text") or "").strip() and _gdice(r["text"], mt) >= TITLE_READING_DICE] or [mt]
        best = max(cands, key=lambda t: t.count(" ") + t.count("\n") * 2)
        val = re.sub(r"\s*\n\s*", " ", best).strip()
        val = re.sub(r"^#+\s*", "", val)
        if len(mt.split("\n")) > 1:
            # 多行块只留题名首行: 在主读法首行长附近找'第一个词尾空格'截断(rfind 会落到
            # 次行更远的空格上——实证 1892171 题名尾被切进 '김 진 경' 作者行)
            raw_len = len(mt.split("\n")[0])
            if len(val) > raw_len:
                cut = -1
                for mm in re.finditer(r"\s", val):
                    if mm.start() >= raw_len - 2:
                        cut = mm.start()
                        break
                if cut > raw_len * 0.5:
                    val = val[:cut].strip()
        return val

    def _conf(u, extra=""):
        if u is None:
            return {"level": "low", "basis": "未定位" + extra, "source": "regex"}
        lvl = "high"
        basis = []
        # 2026-12-08: 容错 —— 合成块/测试夹具可能没有 review/confidence 键
        # （12-08 标题区改版后 _conf 被用于夹具块，旧代码 u["review"] 直接 KeyError，
        #  test_front_roles 3 例红）。缺失时按未复检处理，不影响真实 unified 块。
        if u.get("review"):
            lvl = "mid" if (u.get("confidence") or {}).get("level") != "low" else "low"
            basis.append("块级%s" % ((u.get("confidence") or {}).get("level") or "?"))
        rs = [r for r in (u.get("readings") or []) if (r.get("text") or "").strip()]
        if rs:
            mt = u.get("main_text") or ""
            ag = sum(1 for r in rs if _gdice(r["text"], mt) >= TITLE_READING_DICE) / float(len(rs))
            if ag < 0.67:
                lvl = "low"
            basis.append("渠道一致%.0f%%" % (ag * 100))
        return {"level": lvl, "basis": "; ".join(basis) or "三家一致", "source": "regex",
                "page": 1, "box": u.get("box"), "uid": u.get("uid")}

    def _clean_title(t):
        t = SUP_LATEX.sub("", t or "").strip()
        t = re.sub(r"^#+\s*", "", t)
        t = re.sub(r"(\*{1,4}|†|‡|§)+(?=$|\s)", "", t).strip()
        return t

    meta_fp = os.path.join(doc_dir, "metadata.json")
    meta = json.load(io.open(meta_fp, encoding="utf-8")) if os.path.exists(meta_fp) else {}
    meta.pop("front_notes", None)   # 遗留诊断键清理(§38 已迁 audit)
    t_ko_c, t_en_c = _conf(t_ko), _conf(t_en)
    meta.update({
        "doc": doc,
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        # 产品: 五元组 + confidence{level, source}; basis 见 metadata_audit.json
        "title": {"value": _clean_title(_best_text(t_ko)) if t_ko else None,
                  "page": t_ko_c.get("page"), "box": t_ko_c.get("box"), "uid": t_ko_c.get("uid"),
                  "confidence": {"level": t_ko_c["level"], "source": t_ko_c["source"]}},
        "title_en": {"value": _clean_title(_best_text(t_en)) if t_en else None,
                     "page": t_en_c.get("page"), "box": t_en_c.get("box"), "uid": t_en_c.get("uid"),
                     "confidence": {"level": t_en_c["level"], "source": t_en_c["source"]}},
        "authors": authors,
        "affiliations": affils,
    })
    # 日文/中文题名定位失败但英文题名可靠时，用 title_en 兜底；只填空值。
    apply_title_fallback(meta)
    io.open(meta_fp, "w", encoding="utf-8").write(json.dumps(meta, ensure_ascii=False, indent=1))
    audit = load_audit(doc_dir)
    audit.update({"doc": doc,
                  "title": {"basis": t_ko_c["basis"]},
                  "title_en": {"basis": t_en_c["basis"]},
                  "front_notes": {"author_zone_lines": [s for s, _ in zone_lines],
                                  "affil_footnotes": affil_notes,
                                  "affil_ambiguous": affil_ambiguous}})
    save_audit(doc_dir, audit)
    print("== ② %s ==" % doc)
    print("  title    : %s" % ((meta["title"]["value"] or "")[:56]))
    print("  title_en : %s" % ((meta["title_en"]["value"] or "(未定位→③尾页检索)")[:56]))
    for a in authors:
        print("  author   : %-12s sup=%s roman=%s affil=%s role=%s" % (
            a["name"], "/".join(a["markers"]) or "-", a["roman"] or "-",
            (a["affiliation"] or "-")[:30], a["role"] or "-"))
    for v in affils:
        print("  affil    : %s" % v[:60])
    return meta


def _selftest():
    """纯函数自检: 作者标记/罗马拼音/机构粘连与标题评分。"""
    marked = _parse_author_line(r"홍영식$^{1)}$", None, {})
    ok1 = len(marked) == 1 and marked[0]["name"] == "홍영식" and marked[0]["markers"] == ["1)"]
    roman = _parse_author_line("김진경(Kim Jin-Kyoung)", None, {})
    ok2 = len(roman) == 1 and roman[0]["name"] == "김진경" \
        and roman[0]["roman"] == "Kim Jin-Kyoung"
    glued = _parse_author_line("홍영식서울교육대학교", None, {})
    ok3 = len(glued) == 1 and glued[0]["name"] == "홍영식" \
        and glued[0]["affiliation"] == "서울교육대학교"
    header = {"uid": "h", "type": "Section-header", "main_text": "창의정보 문화연구의 방법론",
              "box": [20, 200, 460, 240], "cross_page": {}}
    text = {"uid": "t", "type": "Text", "main_text": "창의정보 문화연구의 방법론",
            "box": [20, 260, 460, 300], "cross_page": {}}
    picked = _pick_title({"h": 1000, "w": 500, "unified": [header, text]}, True)
    ok4 = picked is header
    html_marked = _parse_author_line(u"신성환<sup>●</sup>", None, {})
    ok5 = len(html_marked) == 1 and html_marked[0]["name"] == u"신성환" \
        and html_marked[0]["markers"] == [u"●"]
    # 日文作者行(2026-11-11 扩展): 全角括号罗马拼音锚「森 悠一郎(Yuichiro MORI)」
    jp = _parse_author_line("森 悠一郎(Yuichiro MORI)", None, {})
    ok6 = len(jp) == 1 and jp[0]["name"] == "森 悠一郎" and jp[0]["roman"] == "Yuichiro MORI"
    # 日文标题脚本判定(纯汉字无仮名不影响韩文路径, 含仮名判定为 ja)
    ok7 = _script_kind("中性子回折実験で探る") == "ja" and _script_kind("한글") == "ko"
    # (2026-11-13 T-20261113-WB-FRONT-QUALITY) 2025_1 实证作者行: '・' 分隔 + '*1\dagger' 标记,
    # 换行处残留前导 '・' —— 清洗后 5 位作者, 无前导中黒/匕首残留, 多人不被合并
    jq = _parse_author_line(
        u"川嶋涉造  $ ^{*1\\dagger} $ ・木村治夫  $ ^{*2} $ ・谷口 薫  $ ^{*3} $ ・\n"
        u"中西利典  $ ^{*4} $ ·堤 浩之  $ ^{*5} $", None, {})
    ok8 = ([x["name"] for x in jq] == [u"川嶋涉造", u"木村治夫", u"谷口 薫", u"中西利典", u"堤 浩之"]
           and [x["markers"] for x in jq] == [[u"*1"], [u"*2"], [u"*3"], [u"*4"], [u"*5"]])
    # 外来名中缀 '・' 不切(两侧皆片假名), 尾部 '・' 与重复空白剥净
    jk = _parse_author_line(u"ジョン・スミス ・", None, {})
    ok9 = len(jk) == 1 and jk[0]["name"] == u"ジョン・スミス"
    # 名尾匕首残留直接剥离
    jd = _parse_author_line(u"山田 太郎†", None, {})
    ok10 = len(jd) == 1 and jd[0]["name"] == u"山田 太郎"
    # (2026-11-13) 标记编号归一: '*1'/'1)'/'1' 同键, 裸 '*'(脚注只写星号)另算
    ok11 = (_marker_key(u"*1") == _marker_key(u"1)") == _marker_key(u"1") == u"1"
            and _marker_key(u"*") == u"" and _marker_key(u"*1\\dagger") == u"1\\dagger")
    oks = (ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10, ok11)
    for i, ok in enumerate(oks, 1):
        if not ok:
            print("FAIL [front case %d]" % i)
    print("front selftest: %d/%d PASS" % (sum(oks), len(oks)))
    return all(oks)


if __name__ == "__main__":
    raise SystemExit(0 if _selftest() else 1)
