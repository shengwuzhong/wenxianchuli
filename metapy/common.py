# -*- coding: utf-8 -*-
r"""metapy 各 stage 共享的阈值、正则、文本折叠与 metadata/audit sidecar 工具。

只提供共享实现，不承担 m3 跨页拼接流程；m3.py 与 unify.py 均为冻结文件。
pipeline 的 _fold_sym/_gdice 在此 re-export，保持既有 `from .common import *` 调用契约。
"""

__all__ = ['ABSTRACT_START', 'ABS_HEAD_EN', 'ABS_HEAD_KO', 'ABS_INLINE_KO', 'AFFIL_HEAD', 'AGREE_CHARS', 'AUDIT_NAME', 'AY_HEAD', 'BOUND_DICE', 'CITE_HINT', 'CONTENT_TYPES', 'CONT_GAP', 'DEGREE', 'DOI_RE', 'ENTRY_MIN_LEN', 'FOOTNOTE_CITE', 'HEAD_EXCLUDE', 'HEAD_ZONE_LINES', 'HONORIFIC', 'ITALIC_TITLE', 'KNAME', 'KW_LINE', 'KW_NO', 'KW_VOL', 'LIST_MARK', 'LV_COLOR', 'MARGIN_X', 'MARKER_LINE', 'MIN_GLUE_LEN', 'NARROW_W', 'NEW_START', 'NEW_WORDS', 'NOTE_LINE', 'NOTE_WORDS', 'NO_RE', 'NUMERIC_CITE_MIN', 'NUM_MARK', 'PGNO_LINE', 'PG_RANGE', 'PP_RE', 'QUOTE_TITLE', 'RAW_HEAD_LEN', 'ROLE_WORDS', 'ROOT', 'STRUCT_TYPES', 'SUP_LATEX', 'TAIL_SOFT_LINES', 'TERM', 'TITLE_EN_ZONE', 'TITLE_READING_DICE', 'TITLE_ZONE', 'URL_LINE', 'VOL_RE', 'YEAR_OK', 'YEAR_RE', '_BIO_MARK', '_clean_lines', '_col_blocks', '_col_of', '_col_of_b', '_complete', '_content_blocks', '_dh_core', '_doc_heads', '_fold', '_foldv', '_frag_ok', '_gdice', '_group_from_members', '_hangul_ratio', '_head_agree', '_is_margin', '_is_running', '_join_sep', '_lang_mismatch', '_line_h', '_norm_ws', '_page_col_boundary', '_rebuild', '_standalone_note', '_strip_glued', '_struct_texts', 'load_audit', 'save_audit', '_japanese_ratio', '_script_kind', 'JP_KW_HEAD', 'JP_ABS_HEAD', 'JP_ABS_INLINE', 'JP_REF_HEAD', 'JP_AFFIL_HEAD', 'JP_KW', 'JP_SECTION_TAG', 'EN_AFFIL_STRONG', 'looks_like_author_line', 'is_address_line', 'is_formula_line', 'is_reference_line', 'is_contact_line',
              'clean_affiliation_text', 'is_fake_affiliation', 'clean_affiliations',
              'has_jp_role_mark']

import os, re, io, json, collections, datetime

from pipeline import _fold_sym, _gdice

import unify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # metapy/ 之上即 pipeline/

RAW_HEAD_LEN = 48          # 双渠道选择/回显的折叠 raw 锚长度
NUMERIC_CITE_MIN = 3       # cspan 数字式引文开启所需的正文候选下限
TITLE_READING_DICE = 0.8   # front 采用渠道题名读法/统计一致率的 dice 门槛

TAIL_SOFT_LINES = 2.2   # 页尾软 zone: 栏内容底边容差(行高倍数; 页尾块常被引擎粘上页脚/页码拉长几何, 只作信息记录)

HEAD_ZONE_LINES = 3.0   # 页首 zone: 栏顶首个内容块容差(行高倍数)

MIN_GLUE_LEN = 25       # 页脚/页眉型块中"粘入正文"的最小折叠长度

BOUND_DICE = 0.25       # 信号③: 尾头边界 24 字 dice 连续门槛

AGREE_CHARS = 10        # 信号③: 页首块头部渠道一致的最小折叠前缀长度

CONT_GAP = 1.6          # 栏内续接最大垂直间距(倍行高, 同 unify 段块续接口径)

NARROW_W = 0.07         # 栏外竖条判定: 块宽 < 7% 页宽(如 1632041 "군역사 및 역사일반" 侧边条)

MARGIN_X = 0.93         # 且 x0 > 93% 页宽(页缘)

STRUCT_TYPES = {"Page-header", "Page-footer", "Page-number"}

CONTENT_TYPES = {"Text", "Footnote"}          # 可跨页续接的类型(图/表/题注/标题不参与)

TERM = unify.TERM                              # 终止标点口径与 unify 一致

PGNO_LINE = re.compile(r"^\s*[-–—]?\s*\d{1,3}\s*[-–—]?\s*$")

URL_LINE = re.compile(r"^(www\.|https?://|kci\.go)", re.I)

NOTE_LINE = re.compile(r"^\s*[\*∗†‡§¶※]+")     # 独立注记行(* 이 연구는…研究费): 无句点即完整, 非截断

NOTE_WORDS = re.compile(u"(교신저자|제\\s*\\d\\s*저자|연구비|지원을\\s*받아|이\\s*연구는)")

FOOTNOTE_CITE = re.compile(r"^\s*(\d{1,2}\)|\[\d{1,3}\]|〔\d+〕)")

CITE_HINT = re.compile(r"(19|20)\d{2}|pp?\.\s?\d|학회|회지|Vol\.?\s?\d|제\s*\d+\s*(권|집|호)|출판사")

NEW_START = re.compile(
    r"^\s*(\[\s*\d{1,3}\s*\]|\d{1,2}[\).、]\s|\d{1,3}\s(?!\d)|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+[.、]\s|"
    r"(Fig(ure)?|Table|Chart|표|그\s*림)\s*\.?\s*\d|<[표그림]|〈그림|#{1,6}\s|"
    r"Abstract|요\s*약|초\s*록|Keywords?|참고\s*문헌|인용\s*문헌|References|REFERENCES|"
    r"Bibliography|저자\s*소개|머리말|서\s*문|English\s*Abstract|[•·ㆍ∙]|[“\"'『「(（<])", re.I)

NEW_WORDS = re.compile(
    u"^(그러나|그런데|그러므로|그럼에도|그리고|따라서|또한|또는|한편|이러한|이는|이를|이와|이에|이처럼|"
    u"그것은|즉|및|첫째|둘째|셋째|넷째|다섯째|그러면|먼저|마지막으로|결론적으로|요약하면|특히|심지어|"
    u"반면|더욱이|예를 들면|예를 들어|살펴 본|조사한|연구의|본 연구|이번 연구|향후|결론|요약)")

def _fold(s):
    return re.sub(r"\s+", "", _fold_sym(s or ""))

# 批次3.5 异体折叠表(证据制, §54 归档): 全语料字符级伪差异扫描定表——
# 显式等价类: 郷/鄕(§41 u35_12 原始动机), 硏/研·離/離·歷/歷/歴·鬪/鬥/闘(扫描实证);
#  principled 扩展: CJK 兼容表意文字块(U+F900–FAFF)整体 NFKC 折——该块 Unicode 定义即"同字异体", 无损;
#  刻意不折: 全量 NFKC(上下标/全角拉丁不折, 同 _gdice 隐患约定), 跨词形近(貊/貓), 跨脚本(의/の), 韩文音节 OCR 差异(곽/곡)。
_HANZI_VARIANTS = {
    u"郷": u"鄕", u"硏": u"研", u"離": u"離",
    u"歷": u"歷", u"歴": u"歷",
    u"鬪": u"鬥", u"闘": u"鬥",
}
import unicodedata as _ud
_COMPAT_FOLD = {chr(c): _ud.normalize("NFKC", chr(c)) for c in range(0xF900, 0xFB00)}
_VTRAN = {ord(k): v for k, v in {**_COMPAT_FOLD, **_HANZI_VARIANTS}.items()}

def _foldv(s):
    """异体折叠(匹配口径): _fold + 汉字异体表, 只用于 refs 互证/校验比对——
    绝不改原始文本与产品字段(忠实度评估用原文, 比较口径折叠, 两条口径物理分离, 同 _fold_sym 纪律)。"""
    return _fold(s).translate(_VTRAN)

def _line_h(unified_list):
    """行高=P20 小高度分位(同 unify 口径, 中位数会被大段块推高)。"""
    hs = sorted(max(1.0, u["box"][3] - u["box"][1]) for u in unified_list)
    return hs[min(len(hs) - 1, int(len(hs) * 0.2))] if hs else 18.0

def _col_of(u, W):
    return 0 if (u["box"][0] + u["box"][2]) / 2.0 < W / 2.0 else 1

def _is_margin(u, W):
    """栏外竖条(学会侧标/书脊标签): 窄且贴页缘, 不是正文流。"""
    return (u["box"][2] - u["box"][0]) < NARROW_W * W and u["box"][0] > MARGIN_X * W

def _struct_texts(unified_list):
    """该页页眉/页脚/页码块的文本(折叠集合)——页尾清洗时的剔除依据。"""
    return [_fold(u["main_text"]) for u in unified_list
            if u["type"] in STRUCT_TYPES and (u["main_text"] or "").strip()]

def _clean_lines(t, stexts, doc_heads=()):
    """剔页码行/URL行/页眉页脚行(折叠全等或包含running脚+页码残差, 含文档级 running 头/脚)。"""
    kept, dropped = [], []
    for ln in (t or "").split("\n"):
        s = ln.strip()
        if not s:
            continue
        f = _fold(s)
        if PGNO_LINE.match(s) or URL_LINE.match(s) or f in stexts or f in doc_heads:
            dropped.append(s)
            continue
        if any(dh in f and len(f) - len(dh) <= 5 for dh in doc_heads):
            dropped.append(s)  # running 脚带页号残差(如 '208 군사연구 제130집')
            continue
        kept.append(ln.rstrip())
    return "\n".join(kept).rstrip(), dropped

def _strip_glued(raw, head_fold):
    """从渠道读法尾部剥掉"已粘入的下页段首"(折叠前缀匹配, 须紧贴读法末尾)。"""
    hf = head_fold[:48]
    if len(hf) < 6:
        return raw, False
    fr = _fold(raw)
    idx = fr.find(hf)
    if idx <= 0:
        return raw, False
    # 后缀锚定: 粘入段必在末尾(后面只容忍残差 15%), 防块内合法重复文本被误剥
    if idx + len(hf) < len(fr) - max(8, int(len(fr) * 0.15)):
        return raw, False
    n = 0
    for i, ch in enumerate(raw):
        if not ch.isspace():
            if n >= idx:
                return raw[:i].rstrip(), True
            n += 1
    return raw, False

def _complete(t):
    t = (t or "").rstrip()
    # (2026-11-12 T-20261112-WB-REFS-JA) 网址/文件扩展名结尾的日文文献条目也算完整
    # ('神田公生(1997): ...edu/se059369.html' 无句点, 52_230725 实证——不补会被误并下一条)。
    if re.search(r"\.(?:html?|pdf|jpg|jpeg|png|gif|docx?|xlsx?|pptx?)\s*$", t, re.I):
        return True
    return bool(t) and t[-1] in TERM

def _standalone_note(t):
    """独立注记(研究费/作者贡献/隶属脚注): 单行 * 起, 或含 교신저자/연구비 等词——无句点即完整。"""
    s = (t or "").strip()
    if not s:
        return False
    if NOTE_LINE.match(s) and len(s) < 90:
        return True
    if NOTE_WORDS.search(s) and len(s) < 200:
        return True
    return False

def _lang_mismatch(tail, head):
    """拼接点语言错位(韩尾英头/英尾韩头): 无粘入证据时判不连续(句中换语必带终止标点或空格)。"""
    a, b = (tail or "").rstrip(), (head or "").lstrip()
    if not a or not b:
        return False
    def _k(ch):
        return u"가" <= ch <= u"힣" or u"一" <= ch <= u"鿿" or ch in u"々〆"
    return _k(a[-1]) != _k(b[0])

def _join_sep(tail, head):
    a, b = (tail or "").rstrip(), (head or "").lstrip()
    if not a or not b:
        return ""
    def _k(ch):
        return u"가" <= ch <= u"힣" or u"一" <= ch <= u"鿿" or ch in u"々〆"
    return "" if (_k(a[-1]) and _k(b[0])) else " "

def _head_agree(head_u):
    starts = [_fold(r.get("text") or "")[:AGREE_CHARS] for r in head_u["readings"]
              if (r.get("text") or "").strip()]
    return max([starts.count(s) for s in set(starts)] + [0])

def _frag_ok(tail_clean, head_u):
    """片段头判定: 页首块以"句中片段"起(非新元素/非独立连接词、渠道头一致、拼接点语言不错位)。"""
    head = (head_u["main_text"] or "").strip()
    return bool(head) and not NEW_START.match(head) and not NEW_WORDS.match(head) \
        and _head_agree(head_u) >= 2 and not _lang_mismatch(tail_clean, head)

def _rebuild(g, pno, W, H, in_ref, uid, h_line):
    """以重构组 g 重跑 unify.make_unified(置信/分歧/主读法全链路口径一致)。"""
    return unify.make_unified(g, pno, W, H, in_ref, uid, h_line)

def _group_from_members(a_u, b_u, texts_a=None, texts_b=None):
    """把统一对象的 members 还原成 make_unified 的组结构; 可逐渠道替换文本(剥离粘入段用)。"""
    g = {}
    for u, repl in ((a_u, texts_a), (b_u, texts_b)):
        if u is None:
            continue
        for ch, units in u["members"].items():
            for m in units:
                mm = dict(m)
                if repl and ch in repl:
                    mm["text"] = repl[ch]
                g.setdefault(ch, []).append(mm)
    return g

def _content_blocks(unified_list, W):
    """参与文本流判定内容块: Text/Footnote, 排除已并入跨页块的 head 与栏外竖条。"""
    return [u for u in unified_list
            if u["type"] in CONTENT_TYPES
            and not u.get("cross_page", {}).get("role")
            and not _is_margin(u, W)]

def _col_blocks(unified_list, W):
    cols = {}
    for u in _content_blocks(unified_list, W):
        cols.setdefault(_col_of(u, W), []).append(u)
    return cols

def _dh_core(f):
    """running 头/脚核心: 折叠后剥去首/尾数字串(页码随页变化, '군사연구 제130집 211'->'군사연구제130집')。"""
    return re.sub(r"^\d+|\d+$", "", f or "")

def _doc_heads(pdata, pages):
    """文档级 running 头/脚/侧标核心集合: 顶/底带块(顶12%/底20%, 任意类型)逐行取核心,
    4~22 折叠字符、无终止标点、>=3 页出现。覆盖误标 Text 的刊名头/学会脚/卷期脚/页脚品牌。"""
    cnt = collections.Counter()
    for p in pages:
        j = pdata[p]
        seen = set()
        for u in j["unified"]:
            if not (u["box"][1] < 0.12 * j["h"] or u["box"][1] > 0.80 * j["h"]):
                continue
            for ln in (u["main_text"] or "").split("\n"):
                s = ln.strip()
                if not s or PGNO_LINE.match(s):
                    continue
                core = _dh_core(_fold(s))
                if 4 <= len(core) <= 22 and core[-1] not in TERM:
                    seen.add(core)
        for c in seen:
            cnt[c] += 1
    return set(k for k, v in cnt.items() if v >= 3)

def _is_running(text, doc_heads):
    """整段判定为 running 头/脚: 每个非空行(页码行豁免)的核心都命中 doc_heads。"""
    lines = [ln.strip() for ln in (text or "").split("\n") if ln.strip()]
    if not lines:
        return False
    body = [ln for ln in lines if not PGNO_LINE.match(ln)]
    if not body:
        return True
    return all(_dh_core(_fold(ln)) in doc_heads for ln in body)

ENTRY_MIN_LEN = 15          # 条目最短折叠长度(防碎片)

YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")

YEAR_OK = range(1900, 2027)

DOI_RE = re.compile(r"10\.\d{4,}/[^\s\"”’]+", re.I)

QUOTE_TITLE = re.compile(u"[“\"『「](.+?)[”\"』」]")

ITALIC_TITLE = re.compile(r"\*([^*\n]{4,})\*")

NUM_MARK = re.compile(r"^\s*\[\s*(\d{1,3})\s*\]")

# 2026-12-07[T-20261207-JP-REF-NUMPAREN] 允许行首带左括号的编号：「(1) …」「（1）…」。
# 00141 的文献条目就是 `(1) 著者, “題名”, (1990), pp.53-55.`：编号取不到 → num=None →
# 后续「无编号条目必须行首是作者名」的准入把它整条丢掉 → references=0。
# 2026-12-08[T-20261208-REF-NOSPACE] 编号后允许无空白（`1)著者…` / `12.題名`）：
# 逐篇定位单「编号后缺空」4 篇（00777/00600/01178/38_0）因硬要求 \s 而整块不切。
LIST_MARK = re.compile(
    u"^\\s*[\\(（]?\\s*(\\d{1,3})\\s*[.、)）]"
    u"(?=\\s|[^\\s]|[ぁ-ゖァ-ヶ一-鿿])")

AY_HEAD = re.compile(
    r"(?m)^(?=[A-Z가-힣])[^\n]{0,200}?(?:\((?:19|20)\d{2}[a-z]?|,\s*(?:19|20)\d{2}[a-z]?(?=[,.]))"
    # 2026-12-07[T-20261207-REF-DOTYEAR] 裸点号年份形态：`Boyer R.F. 2006. 題名`
    # 「姓 + 首字母. + 空格 + 四位年 + 句点」（日文刊的英文文献/农林畜产类最常见）。
    # 旧 AY_HEAD 只认 (2006) 与 , 2006，导致 5 篇 88 条整块粘成 1 段后被丢（WB REF-ZERO-19 实证）。
    r"|^(?=[A-Z])[^\n]{0,120}?[A-Z]\.\s*(?:19|20)\d{2}[a-z]?\."
    # 2026-12-08[T-20261208-REF-2DIGIT] 方括号标签 + 两位年：`[blender.org 21] …(2021)`
    r"|^\[[^\]]{2,40}\s\d{2}\]"
    # 2026-12-08[T-20261208-REF-YEARSHAPE] 拓展年份形态（逐篇定位：无编号纯行式 20 篇主因）：
    # ① 全角括号年 `（2015）`；② 年后冒号/全角句点 `, 1977:` `．2004．`；③ 姓 空格 年 空格 名。
    r"|^[^\n]{0,200}?（(?:19|20)\d{2}[a-z]?）"
    r"|,\s*(?:19|20)\d{2}[a-z]?\s*[:：．]"
    r"|^(?=[A-Z])[A-Za-züöäéèñç'\-]{2,20}\s(?:19|20)\d{2}\s"
    # ④ 日文全角句点年：青柳真智子編．2004．『国勢調査の文化人類学』
    r"|^[^\n]{0,60}．(?:19|20)\d{2}[a-z]?．")

VOL_RE = re.compile(r"(?:vol\.?|V\.?)\s*(\d+)", re.I)

NO_RE = re.compile(r"(?:no\.?|No\.?)\s*(\d+)", re.I)

KW_VOL = re.compile(r"제\s*(\d+)\s*권")

KW_NO = re.compile(r"제\s*(\d+)\s*호")

PP_RE = re.compile(r"pp?\.?\s*(\d{1,4})\s*[-–~～]\s*(\d{1,4})\s*쪽?", re.I)

PG_RANGE = re.compile(r"(?:^|[\s,(])((?:\d{1,4}))\s*[-–~～]\s*(\d{1,4})(?=[.,)\s쪽]|$)")

HONORIFIC = re.compile(
    u"(교수|부교수|조교수|연구원|박사|정회원|우수회원|특별회원|학회장|이사장|명예교수|객원교수)$")

KNAME = re.compile(u"[가-힣]{2,4}")

def _norm_ws(t):
    """空白归一: OCR 会把 '홍 영 식' 切成孤立音节, 拼接成 '홍영식' 前先看整体(逐 token 判孤立音节)。"""
    toks = (t or "").split()
    out, buf = [], []
    for tk in toks:
        if len(tk) == 1 and u"가" <= tk <= u"힣":
            buf.append(tk)
            continue
        if buf:
            out.append("".join(buf))
            buf = []
        out.append(tk)
    if buf:
        out.append("".join(buf))
    return " ".join(out)

_BIO_MARK = re.compile(r"[▪■•]|현재|e-mail|@|월\s*[:：]|년\s*월|정회원|우수회원|본\s*연구는|연구비|지원을\s*받아|감사")

def _page_col_boundary(j):
    """页栏判定: 内容块左边缘的最大空隙分两栏(>0.15W 且两侧各>=2块)才认双栏,
    否则单栏(返回 None)。防 1632041 单栏变宽行被中心点切分误认双栏(条目顺序被打乱)。"""
    W = j["w"]
    xs = sorted(u["box"][0] for u in j["unified"]
                if u["type"] in CONTENT_TYPES and not u.get("cross_page", {}).get("role")
                and not _is_margin(u, W))
    if len(xs) < 4 or xs[-1] - xs[0] <= 0.30 * W:
        return None
    gap, gi = 0.0, -1
    for i in range(len(xs) - 1):
        g = xs[i + 1] - xs[i]
        if g > gap:
            gap, gi = g, i
    if gap > 0.15 * W and (gi + 1) >= 2 and (len(xs) - gi - 1) >= 2:
        return (xs[gi] + xs[gi + 1]) / 2.0
    return None

def _col_of_b(u, boundary, W):
    if boundary is None:
        return 0
    return 0 if (u["box"][0] + u["box"][2]) / 2.0 < boundary else 1

_tz = os.environ.get("KCI_TITLE_ZONE", "0.03,0.58").split(",")
TITLE_ZONE = (float(_tz[0]), float(_tz[1]))   # 可通过 KCI_TITLE_ZONE="0.03,0.58" 调整      # 标题区(页高比例, 打分因子非硬切——running头/专题可能更大)

TITLE_EN_ZONE = (0.06, 0.62)

ABSTRACT_START = re.compile(u"^(본 연구|이 연구|본 논문|The purpose|This (study|paper|article|research)|In this|In the present|The present|We (compared|investigated|examined)|Abstract\\s*[:：])", re.I)

HEAD_EXCLUDE = re.compile(u"^(차\\s*례|목\\s*차|요\\s*약|국문\\s*요약|·?국문요약|Abstract|ABSTRACT|Key\\s*[Ww]ords?|키\\s*워드|キー\\s*ワード|中心\\s*语|중심\\s*어|핵심\\s*어|서\\s*론|머리\\|Ⅰ\\.|I\\.)", re.I)

SUP_LATEX = re.compile(r"\$\s*\^\{([^}]*)\}\s*\$")

AFFIL_HEAD = re.compile(u"(대학교|대학원|대학|학과|학부|연구소|연구원|박물관|학회|학원|병원|공사|학교|위원회|재단|센터|기업체|관|University|College|Institute|Laboratory|Dept\\.|School of|Hospital)")

ROLE_WORDS = re.compile(u"(교신저자|제\\s*\\d+\\s*저자|공동저자|책임저자|선행\\s*연구)")

DEGREE = re.compile(u"\\((?:문학|이학|교육|법학|정치|경제|역사)?박사\\)")

MARKER_LINE = re.compile(u"^(\\*{1,4}|\\d{1,2}\\)|†|‡|§)\\s*(.+)$", re.S)

ABS_HEAD_KO = re.compile(u"^(요\\s*약|·?국문\\s*요약|국문\\s*요약|초\\s*록)$")

ABS_INLINE_KO = re.compile(u"^(요\\s*약|국문\\s*요약|초\\s*록)\\s*[:：]")

ABS_HEAD_EN = re.compile(r"^(<\s*)?(Abstract|ABSTRACT)(\s*>)?$|^\(Abstract\)$")

KW_LINE = re.compile(u"^(?:[■◆]\\s*)?(키\\s*워드|중심\\s*어|핵심\\s*어|주요\\s*어|주제\\s*어|"
                     u"Key\\s*words?|Keywords?|Keyword\\s*:|"
                     u"キー\\s*ワード|キーワード|キー\\s*ワーズ|鍵\\s*語|キイ\\s*ワード)", re.I)
# 2026-11-09: 增 주제어 与 ■/◆ 通用符号前缀(B3: FI001892171 '◆ 주제어(Key Words)' 实证);
# 2026-11-11: 增日文头词 キーワード/キー・ワード/鍵語/キイワード(52_230302 日文文献实证);
# group(1)=头词(不含符号前缀), issue 阶段按头词是否含 ASCII 字母区分英/日韩组——改动需同步
# abs.py(keywords_lines/摘要边界守卫)与 issue.py 自检

# ---------------------------------------------------------------------------
# 英文作者行判定(2026-11-26, 用户口径: 英文只能是补充项, 不能占原文语种字段的位置)
#
# 形态实证(00256_taesj): 首页排 日题 → 日作者 → 英题 → 英作者, 英作者行
#   'Hiroyasu ISHIKAWA , Shinya MIYAHARA and Yoshio YOSHIZAWA $ ^{3}'
# 全拉丁、位于题名区、单行长度也像题名, front._pick_title 按字号/位置打分把它选成
# title_en; 摘要回退英文时又以该块为起点, 连带把后面两行机构地址收进 abstract_en。
#
# 判据: ①带上标/投稿历程标记(题名不会有) ②≥2 个「名 + 全大写姓」组合且这些串占
# 行内字符过半(题名里的大小写词占比远低于此)。单纯看 ', ' 或 'and' 不行——
# 'Effects of Sodium and Carbon Dioxide' 是正常题名。
# ---------------------------------------------------------------------------
_EN_NAME_PAIR = re.compile(
    r"\b[A-Z][a-z\u00c0-\u024f][\w\u00c0-\u024f\-']*\s+[A-Z]{2,}(?:\s+[A-Z]{2,})?\b")
# 「名 姓」两段式(含首字母缩写 'Y. Inose'): 只在有作者上标时才作作者行证据
_EN_NAME_TC = re.compile(
    r"\b(?:[A-Z][a-z\u00c0-\u024f]{1,20}|[A-Z]\.(?:\s*[A-Z]\.)?)\s+[A-Z][A-Za-z\u00c0-\u024f\-']{1,25}\b")
# 姓在前的国际惯例行: 'HASEGAWA, M.' / 'AZEGAMI, K.'
_EN_SURNAME_INITIAL = re.compile(r"\b[A-Z]{2,}\s*,\s*[A-Z]\.")
_EN_AUTHOR_MARKS = re.compile(r"\$\s*\^|\^\s*\{")
# 投稿历程行: 'Received March 24, 2008 and accepted in revised form August 12, 2008'
# 不能只认 Received 这个词——正题名里也有('…Using Received Signal Powers', 01005 实测误杀)。
# 只认"整行以投稿历程开头"的形态: 题名里的括号注释('… (revised August 20, 2006)')不算(01195 实测)。
_EN_HISTORY_LINE = re.compile(
    r"(?i)^\s*(?:[\[(（]\s*)?(?:received|accepted|revised)\b.{0,60}\b\d{4}\b")


def looks_like_author_line(s):
    """英文行是否为作者行(而非题名/摘要首句)。返回 bool, 空串返回 False。

    只看"姓名证据 + 上标/逗号列表结构", 不看单个上标: 正题名也常带 LaTeX 上标
    ('…analyzer “HM-JACKarc $ ^{\\circledR} $”'、化学式 'Li_{2}Pd_{3}B'),
    用上标单独判会误杀正题名(实测 4 篇)。
    """
    s = (s or "").strip()
    if not s:
        return False
    # ⓪ 投稿历程行(受理/修订日期)不是题名
    if _EN_HISTORY_LINE.search(s):
        return True
    # ① 「名 + 全大写姓」成串且占行内字符近半 —— 不需要上标就是作者行
    pairs = _EN_NAME_PAIR.findall(s)
    if len(pairs) >= 2 and sum(len(p) for p in pairs) >= len(s) * 0.45:
        return True
    # ② 姓前式 'HASEGAWA, M. … AZEGAMI, K.' (日本英文期刊常见)
    if len(_EN_SURNAME_INITIAL.findall(s)) >= 2:
        return True
    # ③ 带上标/投稿历程: 需姓名串占行内比例很高才算作者行 — 正题名也是 Title Case,
    #    但词数多、占比低('Algorithm to Derive Optimal Mask and Movement Patterns…' 实测误杀)。
    if _EN_AUTHOR_MARKS.search(s):
        tc = _EN_NAME_TC.findall(s)
        # 覆盖率按"剥掉上标后"的正文长度算: 上标本身占十几个字符, 直接除以原串会把真作者行
        # 压到阈值以下('Y. Inose ^{A}, T. Ohtsuki ^{A,B}…' 实测)。
        base = re.sub(r"\$\s*\^\{[^}]*\}\s*\$|\^\{[^}]*\}|\*{1,4}\d*", " ", s)
        denom = max(1, len(re.sub(r"\s+", " ", base).strip()))
        cov = sum(len(p) for p in tc) / float(denom)
        if len(tc) >= 3 and s.count(",") >= 2 and cov >= 0.5:
            return True
        if len(tc) >= 2 and cov >= 0.62:
            return True
    # ④ 纯全大写姓串: 'ISHIKAWA, MIYAHARA, YOSHIZAWA'(逗号分隔单姓, 2-6 个)
    segs = [x.strip() for x in s.split(",") if x.strip()]
    if 2 <= len(segs) <= 6 and all(re.fullmatch(r"[A-Z][A-Z\-']{2,15}", x) for x in segs):
        return True
    return False


# 日文/英文机构地址行(2026-11-26): 摘要无头时, 英题下常先排机构地址。
# 00256 实证: '4002 Narita-cho, Oarai-machi, Higashi-ibaraki-gun Ibaraki 311-1393, Japan'
# 无机构强词、无句末标点, 被判成英文摘要开头, 于是 abstract_en 前两行是地址。
_ADDR_LINE = re.compile(
    u"(?:〒\\s*\\d{3}(?:-\\d{4})?"          # 日本邮编(〒)
    r"|(?<!\d)\d{3}-\d{4}(?!\d)"          # 裸邮编 311-1393
    r"|(?i:\b(?:Japan|JAPAN)\b\.?\s*$)"   # 行末国名
    r"|(?:[\u4e00-\u9fff]{2,}(?:県|市|町|村|区|郡).{0,20}?(?:丁目|番地|\d+)))")  # 日文地址
_ADDR_MAXLEN = 140                         # 地址行都很短; 超长行不判(防摘要长句误伤)


def is_address_line(s):
    """是否机构/地址行(短行 + 邮编/国名/日文地址特征)。"""
    s = (s or "").strip()
    return bool(s) and len(s) <= _ADDR_MAXLEN and bool(_ADDR_LINE.search(s))


# 公式/参考文献行也不是题名(2026-11-26): 题名候选放宽到块内逐行后, 这两类会冒充英文题名
# (00890 '$$ (u_{B},\\nu_{B})=… $$'、00007 '[1] R. Vrijen and E. Yablonovitch, Physica E 10…')。
_FORMULA_CMD = re.compile(
    r"\$\$|\\(?:frac|mathrm|left|right|sum|int|partial|cdot|times|alpha|beta|gamma|"
    r"eta|nu|Psi|phi|sigma|Delta|nabla|theta|lambda|omega)")
_REF_LINE = re.compile(r"^\[\s*\d+\s*(?:[,–\-]\s*\d+)*\s*\]")


def is_formula_line(s):
    """是否公式/LaTeX 片段(题名候选要排除)。"""
    s = (s or "").strip()
    if not s:
        return False
    return bool(_FORMULA_CMD.search(s)) or s.count("\\") >= 3


def is_reference_line(s):
    """是否参考文献条目('[1] Author, Journal 10, 123-130 (2001)' 之类)。"""
    return bool(_REF_LINE.match((s or "").strip()))


# 通讯/联系信息行: '^{\\dagger} Corresponding author, E-mail: …' / 'FAX: 075-…'
_CONTACT_LINE = re.compile(r"(?i)corresponding\s+author|e-?mail\s*[:：]|fax\s*[:：]|"
                           r"tel(?:ephone)?\s*[:：]|\b\S+@\S+\.\S+")


def is_contact_line(s):
    """是否通讯作者/邮箱/传真行(不是摘要正文)。"""
    return bool(_CONTACT_LINE.search((s or "").strip()))


# ——— 机构串清洗(2026-11-26) ———
# 存量 affiliations 有三类脏值(全库 334 篇): ①LaTeX 上标前缀 '$ ^{1} $'(241 篇, 标记可能是
# 数字/星号/剑标/字母); ②投稿历程尾巴 '(Received … and accepted …)'(19 篇); ③整条其实是
# 摘要/正文/参考文献(100 篇) —— 首页脚注区解析错位, 把 'あらまし …' / '[1] H. Amitsuka…'
# 当成了机构。
_AFFIL_MARK_PREFIX = re.compile(r"^\s*(?:\$\s*)?\^\{[^}]*\}\s*(?:\$)?\s*")
# 2026-11-30[T-20261130-JP-AUTHORS] 日文机构串的**会员/学位标记**。日文论文的机构行前后
# 常挂「正会員」「学生会員」「技術フェロー」「工博」这类学会身份或学位, 属作者属性而非机构名
# (全库实测 39 篇/1.96%, 正会員最多; 例 00078「正会員 湘南工科大学…」、02099「学生員，東北大学…」)。
# 三类分开列, **顺序即优先级**: 「技術フェロー会員」必须排在「フェロー」之前, 否则只吃掉前半截、
# 剩个「会員」反而更难认(00531「フェロー会員 広島大学…」实证)。
_AFFIL_FELLOW = (u"技術フェロー会員|技術フェロー|名誉フェロー|シニアフェロー|フェロー会員|"
                 u"技術ﾌｪﾛｰ|ﾌｪﾛｰ|フェロー|フエロー|フエロ—|フェロ—")
_AFFIL_MEMBER = (u"正会員|学生会員|正會員|普通会員|名誉会員|特別会員|賛助会員|準会員|"
                 u"シニア会員|ジュニア会員|上級会員|学生員|正員|非会員|"
                 # 2026-12-01[JP-AUTHORS-FIX] 简体「会员」与不带前缀的裸「会員/会员」:
                 # 简体论文写「正会员 博（工） 東京海洋大学…」(00716 实证), 繁体词表匹配不到;
                 # 裸词用于「会員, 国立研究開発法人…」(01409) 这种只写身份不写前缀的。
                 # 顺序: 带前缀的在前, 裸词在最后 —— 否则「正会員」只被吃掉「会員」剩个「正」。
                 u"正会员|学生会员|名誉会员|特别会员|准会员|普通会员|非会员|"
                 u"会員|会员")
_AFFIL_DEGREE = (u"工学博士|理学博士|農学博士|医学博士|薬学博士|文学博士|学術博士|"
                 u"博士（工学）|博士\\(工学\\)|博士（理学）|博士\\(理学\\)|"
                 u"修士（工学）|修士\\(工学\\)|修士（理学）|修士\\(理学\\)|"
                 u"工博|農博|理博|医博|薬博|学博|文博|工修|農修|理修|工学士|理学士|農学士")
# 2026-12-01[JP-AUTHORS-FIX] 学位**括号缩写**(「博（工）」= 博士（工学）的略记)。
# 全角/半角括号都出现; 学科限 1~2 字, 免得把作者名「吉野 博（東北大学）」当学位。
# 右括号**可选**只放宽给「博」—— 01305 的 OCR 把右括号截掉了(`主任研究員 博士(工学`)。
# 若对「学」也放宽, `大学（工学部）` 会被「学（工」吃掉半截。
_AFFIL_DEGREE_ABBR = (u"[博修学][（(][工学理農医薬文獣水]{1,2}[）)]"
                      u"|博士[（(][工学理農医薬文獣水]{1,2}[）)]?"
                      u"|博[（(][工学理農医薬文獣水]{1,2}[）)]?")
# 裸学位: 右界要比 _AFFIL_B_RIGHT 更严 —— 后面不能跟「課程/論文/学生/後期/前期/括号」。
# 「博士後期課程」「修士課程」是课程名不是身份(00817/01570/01665/01797/02310 实证),
# 不能用宽右界剥; 「博士(工学」交给上面的缩写式, 这里让位。要剥的是
# 「学士 中央大学大学院…」(00766) 这种真身份标记。
_AFFIL_DEGREE_BARE = u"(?:学士|修士|博士)(?![課程論文学後前（(])"
_AFFIL_JP_ROLE = u"%s|%s|%s|%s|%s" % (_AFFIL_FELLOW, _AFFIL_MEMBER, _AFFIL_DEGREE,
                                       _AFFIL_DEGREE_ABBR, _AFFIL_DEGREE_BARE)
# 标记右界: 空白/全角逗号/句读/括号/结尾, 或**紧接汉字假名**(「…学会正会員」「正会員○鍋島」)
_AFFIL_B_RIGHT = (u"(?=[\\s\\u3000，,、；;。．)）(（]|$|"
                  u"[一-鿿々〆ぁ-ヶ가-힣]|[○●◎◇◆])")
# 四种位置各一条: HEAD 行首(可带 1/*/† 类脚注标记与学位缩写)、DOT「・」之后、MID 空白或逗号/
# 右括号之后、TAIL 紧贴汉字串末尾。只剥行首会漏掉「○長瀬 純太（信州大学） 技術フェロー 浅野…」
# 这类多作者合并行里的第二个标记, 故四处都剥。
_AFFIL_JP_HEAD = re.compile(
    u"^[\\s\\u3000\\d$*\\-–—•·■◆★☆●○◎◇□※#†‡＊]*(?:%s|PhD|Ph\\.?\\s?D\\.?)" % _AFFIL_JP_ROLE
    + _AFFIL_B_RIGHT)
_AFFIL_JP_DOT = re.compile(u"[・·]\\s*(?:%s)" % _AFFIL_JP_ROLE + _AFFIL_B_RIGHT)
_AFFIL_JP_MID = re.compile(u"(?<=[\\s\\u3000，,、；;）)])(?:%s)" % _AFFIL_JP_ROLE + _AFFIL_B_RIGHT)
_AFFIL_JP_TAIL = re.compile(u"(?<=[一-鿿々〆ぁ-ヶ])(?:%s)$" % _AFFIL_JP_ROLE)
_AFFIL_SUB_TAG = re.compile(u"</?sub>")            # OCR 残留 技術ﾌ<sub>ｪ</sub>ﾛ<sub>ｰ</sub>
_AFFIL_WS = re.compile(u"[ \\t\\u3000]{2,}")
_AFFIL_LEAD_JUNK = re.compile(u"^[)）\\s\\u3000，,、；;・·]+")
_AFFIL_TAIL_JUNK = re.compile(u"[\\s\\u3000・·，,、；;]+$")
# 投稿規定/会員案内的整句(「…に限る．」)——不是机构, 属上述第③类
# 2026-12-01[JP-AUTHORS-FIX] 句号类补半角「.」: 02467 的「…に限る.ただし,共著者は会員外も可.」
# 用半角点, 旧判据只认。． , 于是整条投稿規定被当成机构留下, 里头的「正会員」也跟着残留。
_AFFIL_JP_PROSE = re.compile(u"(?:に限る|に限られ|ください|下さい|お願いします|ご参照|ご案内)[。．.]")
# 2026-12-01[JP-AUTHORS-FIX] 两类「整条不是机构」的漏网:
#   ①OCR 漏出的 HTML 表格(01868 的 '<table><tr><td>事務局…' 整块);
#   ②讲体句(「…下記のとおりです。」01206)—— 机构名不会用です/ます。
_AFFIL_HTML = re.compile(r"(?i)^\s*<(?:table|tr|td|div|p)\b")
_AFFIL_POLITE = re.compile(u"(?:です|ます|でした|ました)[。．.]")
# 验收判据: 「机构串里还剩不剩会员/学位标记」。判据本身就是上面那套词表+右界, 以免
# 量具与清洗器各说各话(残留篇数只能用它算, 不能另写一条宽正则)。
_AFFIL_JP_MARK = re.compile(u"(?:%s)%s" % (_AFFIL_JP_ROLE, _AFFIL_B_RIGHT))
_AFFIL_HISTORY_TAIL = re.compile(
    r"(?i)\s*[(（]?\s*(?:received|accepted|revised)\b.{0,120}$")
_AFFIL_PROSE_HEAD = re.compile(
    u"^(?:あらまし|要\s*旨|概\s*要|抄\s*録|はじめに|緒\s*言|ま\s*え\s*が\s*き|"
    u"キーワード|キー\s*ワード|\[\d+\])")
_AFFIL_EN_SENTENCE = re.compile(r"\.\s+(?:The|This|We|In|It|These|A|An|Although|However)\b")


def clean_affiliation_text(s):
    """剥机构串的 LaTeX 上标前缀、日文会员/学位标记与投稿历程尾巴。

    日文标记分四种位置剥(HEAD/DOT/MID/TAIL), 每轮从最左走到最右, 最多 6 轮 ——
    「フエロー Ph.D 工博 中央大学…」要 3 轮才剥净(00766 实证)。DOT 位置把「・」连
    替换成空格而非空串, 免得「助教授・工博日本建築」剥完黏成「助教授日本建築」。
    """
    s = _AFFIL_SUB_TAG.sub("", s or "").strip()
    for _ in range(6):
        t = _AFFIL_MARK_PREFIX.sub("", s)
        t = _AFFIL_JP_HEAD.sub("", t)
        t = _AFFIL_JP_DOT.sub(" ", t)
        t = _AFFIL_JP_MID.sub("", t)
        t = _AFFIL_JP_TAIL.sub("", t)
        if t == s:
            break
        s = t
    s = _AFFIL_WS.sub(" ", s)
    s = _AFFIL_TAIL_JUNK.sub("", _AFFIL_LEAD_JUNK.sub("", s))
    s = _AFFIL_HISTORY_TAIL.sub("", s)
    return s.strip(" \u3000;,，、|・·")


def has_jp_role_mark(s):
    """机构串里是否还残留日文会员/学位标记(正会員/学生員/技術フェロー/工博/博士(工学) …)。

    只用于验收计量: 判据与清洗器共用同一套词表与右界, 避免量具宽于清洗器造成假残留。
    """
    return bool(_AFFIL_JP_MARK.search(s or ""))


# ---- 机构条目「本体」判定 / 同义英译截断 (2026-12-02 T-20261202-JP-AFFIL-VALUE) ----
# 值级只有 36%: 金标记的是「原文那一行的机构串」, 而 pred 里混着两种东西 ——
#   ①「日文机构 + 同义英译」粘成的一条('東京農工大学 Tokyo University of Agriculture and
#     Technology', 00141 实证); ② 压根不是机构的条(纯人名行/正文句/「論文別刷請求先」)。
# 只做这两件事。**不按「有没有机构词」剔条目**: 实测那样会连 'CEAサクレー'、'レフライト'
# (无大学/センター后缀的真机构)一起删掉, 那是拿真实数据换指标。
_AFFIL_UNIT_HEAD = re.compile(
    u"大学|大学院|研究科|研究院|研究所|研究センター|研究部門|研究施設|学部|学科|学系|学域|"
    u"学校|高等専門学校|高専|専攻|課程|センター|機構|株式会社|有限会社|会社|事業所|事業部|"
    u"工場|病院|クリニック|医院|財団|法人|協会|学会|研究室|施設|実験所|部門|部|課|室|局|庁|"
    u"省|署|校|園|館|所|院|グループ|ユニット|チーム|ラボ|ミュージアム|美術館|図書館|博物館|"
    u"資料館|事務所|ジャパン|銀行|新聞社|放送|鉄道|電機|製作所|工業|研究会|科|大[理工程医]|"
    u"대학교|대학원|대학|학과|학부|연구소|연구원|병원|박물관|학회|학교|센터|기업체|"
    u"University|Univ\\.?|College|Institute|Laborator|Department|Dept|Faculty|School|Center|"
    u"Centre|Hospital|Corporation|Corp|Inc|Ltd|Co\\.|Agency|Organization|Foundation|Academy|"
    u"Group|JASRI|RIKEN|NIMS|AIST|JAXA|NICT|SPring", re.I)
# 纯人名行: 'Yusuke TAKAHASHI, Takashi NAKAZAWA'(00052 实证, 是人不是机构)
_AFFIL_NAME_ROW = re.compile(
    u"^(?:[A-Z][A-Za-z'\\-]+(?:\\s+[A-Z][A-Za-z'\\-]+)?)"
    u"(?:\\s*[,，、]\\s*[A-Z][A-Za-z'\\-]+(?:\\s+[A-Z][A-Za-z'\\-]+)?)+$")
# 前导人名/职称 + 逗号
_AFFIL_LEAD_PERSON = re.compile(
    u"^(?:[A-Z][a-z]+\\s+[A-Z][A-Za-z'\\-]+|Professor Emeritus|Associate Professor|"
    u"Assistant Professor|Professor|Dr\\.?)\\s*[,，]\\s*")
# 别刷请求先/联络方式标签: 整条都不是机构
_AFFIL_LABEL_ROW = re.compile(u"^(?:論文別刷請求先|別刷請求先|著者連絡先|連絡先|©|\\.)\s*[:：]?")


def is_affil_noise(s):
    """整条明显不是机构: 纯标点 / 纯人名行 / 别刷请求先 / 长正文句。

    只认这几类**强信号**, 不用「有没有机构词」判 —— 那会误删没有后缀的真机构名。
    """
    t = (s or "").strip()
    if not t:
        return True
    if not re.search(u"[一-鿿々〆\u30a1-\u30fa가-힣A-Za-z]", t):
        return True
    # 纯人名行: 每段都像人名且**整条没有任何机构词**
    # ('Shin-ichi TAKEHIRO, Kyoto University' 也是 2 段拉丁词, 但它是机构条)
    if _AFFIL_NAME_ROW.match(t) and not _AFFIL_UNIT_HEAD.search(t):
        return True
    if _AFFIL_LABEL_ROW.match(t) and len(t) <= 12:
        return True
    if len(t) > 60 and re.search(u"[。．]", t):
        return True
    return False


def affil_unit_body(s):
    """日文/韩文机构后面粘着同义英译时只留本体; 英文机构不动。

    '東京農工大学 Tokyo University of Agriculture and Technology' → '東京農工大学'
    'Department of Chemistry, Faculty of …, The University of Tokushima' → 原样
    (英文机构本身就是本体, 砍了会把 00054 这类英文金标对不上)
    """
    t = (s or "").strip()
    if not t:
        return t
    # 前导「人名/职称 + 逗号」不是机构的一部分('Atsushi Yoshida, 南山大学国際教養学部' 00461;
    # 'Professor, Tsukuba University of Technology' 00152)。只认拉丁形态, 日文人名不做猜测。
    _m = _AFFIL_LEAD_PERSON.match(t)
    # 前导两段若含机构词('Dental School, …' / 'Rehabilitation Department, …')就不是人名, 不能剥
    if _m and not _AFFIL_UNIT_HEAD.search(_m.group(0)):
        t = t[_m.end():].strip() or t
    if not re.search(u"[一-鿿々〆가-힣]", t):
        return t
    m = re.search(u"[一-鿿々〆가-힣][)）]?\\s*[,，]?\\s*([A-Z][A-Za-z].{11,})$", t)
    if m:
        tail = m.group(1)
        pre = t[:m.start(1)].strip(u" 　,，、・.。")
        # 尾巴必须是**纯拉丁**的同义英译: 'IHI フォイトペーパーテクノロジー'(00570) 这种
        # 公司名里的拉丁词不是英译, 砍了只剩 '株式会社'; 前缀也得自己是一个完整机构。
        if not re.search(u"[一-鿿々〆\u3041-\u30fa가-힣]", tail) and re.search(u"[A-Za-z]{8,}", tail) \
                and re.search(u"[一-鿿々〆가-힣]", pre) and _AFFIL_UNIT_HEAD.search(pre):
            return pre
    return t


def is_fake_affiliation(s):
    """整条是否为混入的摘要/正文/参考文献(而非机构)。判据保守, 只认明显信号。"""
    s = (s or "").strip()
    if not s:
        return False
    if _AFFIL_PROSE_HEAD.match(s):
        return True
    if _AFFIL_JP_PROSE.search(s):               # 「…に限る．」= 投稿規定/会員案内
        return True
    if _AFFIL_HTML.match(s):                    # OCR 漏出的 <table><tr><td> 表格块
        return True
    if _AFFIL_POLITE.search(s):                 # 讲体句(です。/ます。)= 正文, 不是机构名
        return True
    if s.count("$") >= 4:                       # 数学式密集(json 里的 260 GeV/$c^2$ 类)
        return True
    if len(s) > 120 and re.search(u"[。．]", s):
        return True
    if len(s) > 100 and _AFFIL_EN_SENTENCE.search(s):
        return True
    return False


def clean_affiliations(affs):
    """清洗 + 去假机构 + 去重, 保持原顺序。接受 str 或 {value:…} 两种形态。

    去重按**折叠(_fold)后完全相同**判(空白、全半角符号、异体字差异视同一条, 如
    'Univ.  of  Tokyo' 与 'Univ. of Tokyo'(双空格) 合并; **不折大小写**) —— `_fold` 的
    折表是 §54 证据制定下的, 这里不另扩。也不做包含式: 实测包含式会把 'Univ. of Tokyo'
    当成 'KYOKUGEN, Osaka Univ., ISSP, the Univ. of Tokyo' 的重复项误删, 那是两所学校。
    """
    out, seen = [], set()
    for a in affs or []:
        s = a if isinstance(a, str) else (
            (a.get("value") if isinstance(a, dict) else "") or str(a))
        s = clean_affiliation_text(s)
        # (2026-12-02 T-20261202-JP-AFFIL-VALUE) 只留本体: 砍同义英译尾巴;
        # 连一个机构词都没有的条(纯人名行/正文句/别刷请求先)不是机构。
        # 迭代到不动点: 砍掉英译后可能露出前导人名/职称，再砍一次才稳定（回刷脚本实证，
        # 单次调用不收敛会让 normalize 链与回刷脚本产出不同）。
        for _ in range(3):
            _nxt = affil_unit_body(s)
            if _nxt == s:
                break
            s = _nxt
        if not s or is_affil_noise(s) or is_fake_affiliation(s):
            continue
        k = _fold(s)
        if s in out or (k and k in seen):
            continue
        if k:
            seen.add(k)
        out.append(s)
    return out


LV_COLOR = {"high": "#16a34a", "mid": "#d97706", "low": "#dc2626"}

AUDIT_NAME = "metadata_audit.json"   # 诊断 sidecar(§38 分层输出): review_comment/ch_agree/basis/block_review/L1 校验/llm 队列——评审工具读它, 下游只拿 metadata.json

def load_audit(doc_dir):
    """读诊断 sidecar(metadata_audit.json); 不存在返回 {}(旧产物/未跑 refs 时报告端容忍)。"""
    fp = os.path.join(doc_dir, AUDIT_NAME)
    if os.path.exists(fp):
        return json.load(io.open(fp, encoding="utf-8"))
    return {}

def save_audit(doc_dir, audit):
    """写诊断 sidecar(带 generated 时间戳)。"""
    audit["generated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    io.open(os.path.join(doc_dir, AUDIT_NAME), "w", encoding="utf-8").write(
        json.dumps(audit, ensure_ascii=False, indent=1))

def _hangul_ratio(t):
    h = len(re.findall(u"[가-힣]", t or ""))
    a = len(re.findall(r"[A-Za-z]", t or ""))
    return h / max(1.0, h + a)


# ============ 日文支持(2026-11-11 扩展) ============
# 语言判定从「韩文 vs 非韩文」二元, 扩展为「韩文 / 日文 / 英文」三元。仅新增, 不改动既有韩文语义。
# 判定依据: 日文文本含平假名[ぁ-ゖ]或片假名[ァ-ヶ](或长音・), 而韩文文本含谚文音节[가-힣]。
# 中日共用汉字(漢字)本身不参与脚本区分——由仮名 vs 谚文决定。

_JP_KANA = u"[ぁ-ゖァ-ヶ・ー]"
_JP_KANA_RE = re.compile(_JP_KANA)


def _japanese_ratio(t):
    """日文比例: 仮名(含长音符/中黒)在「仮名+韩文+拉丁」中的占比。汉字不计入分母(中日共用)。
    纯英文→0; 纯韩文→0; 日文(含仮名)→>0。"""
    kana = len(_JP_KANA_RE.findall(t or ""))
    hangul = len(re.findall(u"[가-힣]", t or ""))
    alpha = len(re.findall(r"[A-Za-z]", t or ""))
    return kana / max(1.0, kana + hangul + alpha)


def _script_kind(t):
    """脚本判定: 'ko'=韩文 / 'ja'=日文 / 'en'=拉丁。优先级: 仮名>谚文>拉丁。
    返回的 kind 供标题/作者/摘要各 stage 分流使用, 不改动既有 _hangul_ratio 调用点。"""
    s = t or ""
    if _JP_KANA_RE.search(s):
        return "ja"
    if re.search(u"[가-힣]", s):
        return "ko"
    if re.search(r"[A-Za-z]", s):
        return "en"
    return "en"


# 日文特征词正则(与韩文/英文对照, 供各 stage 补充识别)
JP_KW_HEAD = re.compile(u"^(?:キー\\s*ワード|キーワード|キー\\s*ワーズ|鍵\\s*語|キイ\\s*ワード)\\s*[:：]?", re.I)
JP_ABS_HEAD = re.compile(u"^(?:[【〔\\[■◆]\\s*)?(?:要\\s*旨|和\\s*文\\s*要\\s*旨|摘\\s*要|概\\s*要|梗\\s*概|"
                         u"(?:著者|和文)?\\s*抄\\s*録|要\\s*約|あらまし|アブストラクト)\\s*[】〕\\]]?\\s*[:：]?$")
# 2026-12-07[T-20261207-JP-ABS-BRACKET] 允许「【要旨】」方括号式与无冒号内联：
# 00109 的摘要块是 `【要旨】原発性進行性失語症（以下、PPA=…`，既无冒号也不在行首单词形式，
# 旧正则只认「要旨：」→ 整篇 abstract 为空。
# 2026-12-09[T-20261209-ABS-VALUE] 补日文摘要标签词：あらまし(00028)/著者抄録(01096)/【あらまし】(01150)/
# 梗概/和文要旨/アブストラクト——这些是日文期刊对摘要的正式叫法，旧词表只认 要旨/概要/抄録/要約。
JP_ABS_INLINE = re.compile(
    u"^(?:[【〔\\[■◆]\\s*)?(?:要\\s*旨|和\\s*文\\s*要\\s*旨|摘\\s*要|概\\s*要|梗\\s*概|(?:著者|和文)?\\s*抄\\s*録|"
    u"要\\s*約|あらまし|アブストラクト)\\s*(?:[】〕\\]]|[:：])\\s*")
JP_REF_HEAD = re.compile(u"^(?:参\\s*考\\s*文\\s*献|引\\s*用\\s*文\\s*献|References|REFERENCES|Bibliography)\\s*$", re.I)
JP_AFFIL_HEAD = re.compile(u"(大学|大学院|研究科|研究部|研究所|研究センター|研究会|研究ネットワーク|学部|学科|病院|学会|協会|株式会社|財団|センター|機構|部門|駐在|事業所|支社|本社|University|College|Institute|Laboratory|Dept\\.|School of|Hospital"
                            # 2026-12-01[T-20261202-JP-AFFIL-RECALL] 日文机构名的其余常见尾词:
                            # 医院/クリニック(00064 '野村内科クリニック 院長 野村良彦')、大学校、高専、
                            # 法人('NPO 法人ロッコ')、事業団、保健所、中/高/小/幼稚園。
                            u"|法人|大学校|高等専門学校|高専|事業団|保健所|診療所|医院|クリニック"
                            u"|中学校|高等学校|高校|小学校|幼稚園|保育園"
                            # 简称/(株)体例: '滋賀県立大'(00124)、'スズキ (株)'(00160)
                            u"|県立大|市立大|都立大|国立大|\\(株\\)|（株）)")
JP_KW = re.compile(u"キーワード|キー\\s*ワード|鍵\\s*語|キイ\\s*ワード")
JP_SECTION_TAG = re.compile(u"^(?:総\\s*説|総説|解\\s*説|特\\s*集|原\\s*著|症\\s*例\\s*報告|症\\s*例|短\\s*報|資\\s*料|研究\\s*報告|報\\s*告|話題|連\\s*載|背景\\s*および\\s*目的|背景\\s*と\\s*目的|対象\\s*と\\s*方法|対象\\s*及び\\s*方法|方法|結果|考察|結\\s*論|緒\\s*言|はじめに|おわりに|ま\\s*と\\s*め)\\s*$")

# (2026-11-12 T-20261112-WB-META2) 英文强机构词: 纯英文机构行判定用(含逗号也归机构, 避免
# 被误当英文作者/摘要 — 42_93/42_103/42_185 实证)。人名行(逗号分隔 '名 姓' 词)不含这些词, 不误伤。
EN_AFFIL_STRONG = re.compile(
    r"\b(?:Department|Dept\.?|University|Univ\.?|College|School|Center|Centre|"
    r"Hospital|Institute|Laboratory|Lab\.?|Corporation|Corp\.?|Inc\.?|Ltd\.?|Co\.?|"
    # (2026-11-26 T-20261126-AFFIL-MAP) 日本独法/官厅类机构没有 University/Institute 等词:
    # 'Advanced Nuclear System R&D Directorate, Japan Atomic Energy Agency,' 旧词表不认,
    # 整行被当作者行丢掉, 机构只能靠第 3 条(含 Institute)兜底 → 全员挂到第 3 作者单位(00256 实证)。
    r"Agency|Directorate|Authority|Organization|Organisation|Foundation|Academy|"
    r"Secretariat|Bureau|Ministry|Administration)\b", re.I)


def _selftest():
    import shutil
    import tempfile

    ok1 = _fold(" A \nB") == "AB"
    ok2 = _foldv("郷 鄕 歷") == "鄕鄕歷"
    cleaned, dropped = _clean_lines("34\nwww.kci.go.kr\n군사연구 211\n본문", (),
                                    {_dh_core(_fold("군사연구 211"))})
    ok3 = cleaned == "본문" and dropped == ["34", "www.kci.go.kr", "군사연구 211"]
    tmp = tempfile.mkdtemp()
    try:
        save_audit(tmp, {"doc": "d", "references": []})
        loaded = load_audit(tmp)
        ok4 = loaded["doc"] == "d" and loaded["references"] == [] and bool(loaded.get("generated"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok5 = (RAW_HEAD_LEN, NUMERIC_CITE_MIN, TITLE_READING_DICE) == (48, 3, 0.8)
    ok6 = _hangul_ratio("한글 ABC") == 0.4
    # 日文脚本判定(2026-11-11 扩展)
    ok7 = _script_kind("中性子回折実験で探る") == "ja" and _script_kind("한글 텍스트") == "ko" \
        and _script_kind("English text") == "en"
    ok8 = _japanese_ratio("実験を探る ABC") > 0 and _japanese_ratio("한글") == 0 \
        and _japanese_ratio("English") == 0
    oks = (ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8)
    for i, ok in enumerate(oks, 1):
        if not ok:
            print("FAIL [common case %d]" % i)
    print("common selftest: %d/8 PASS" % sum(oks))
    return all(oks)


if __name__ == "__main__":
    raise SystemExit(0 if _selftest() else 1)
