# -*- coding: utf-8 -*-
"""行内引文抽取(--stage cspan): 正文 Text 块 → 切句 → 三种形态 → 与 references[] 对号。
规格(用户九条+第十条替换版, 全部经代码核实):
① 收集: type=="Text" 且页不在 ref_pages(含 §44 回退, 本文件重跑该 8 行逻辑——与 refs.py
   refs_doc 同口径, 改一处必须同步另一处); Footnote 块排除——行内引文本就在 Text 块, 且
   Footnote 块行首的 [\\d] 是脚注编号(FOOTNOTE_CITE 形态, m3 共享不许动), 排除同时防这层误报。
② 三形态: 叙述式=通用候选+本篇 references 同年作者键反向定位(精确优先, 长键允许 1 次 OCR 编辑);
   括注式=平衡括号扫描+顶层分号拆分, 多引逐单元生成独立原文 offset; 数字式仍=严格单数字+≤max num。
③ 数字式总开关(文档级, 由正文分布决定, 与文献表格式解耦): N_num(宽松内腔 [\\d,\\s\\-]+ 采样)
   >=3 且 > N_fn(脚注块 FOOTNOTE_CITE 计数) 才开; N_num==0 关; 其余关+audit 记 num_mode_ambiguous。
④ 对号: (作者,年份) 与 references[].authors_raw/_foldv 比对; 完整年份后缀优先于前四位,
   多候选按页距升序取最近, n_candidates 落 audit; 把握三档 exact(双命中)/partial(单命中)/unlinked。
⑤ 产出: citation_spans[]{page,uid,sentence,raw,citation_text,offset,kind,authors,year,
   linked_refs,confidence}; 跨页块 page=块首页, audit 记 cross_page(页不精确, 先不追求完美)。
不用 LLM(封闭语法+机器可对号); 不碰 unify/m3/FOOTNOTE_CITE; 脚注引文归 frefs 不重复计。
"""
import os, re, io, json, datetime, collections
import regress
from .common import *


def _sentences(t):
    """切句(一套规则): 句末标点(.。．!?)后随空白/行尾才切; 小数 \\d.\\d 与常见缩写
    (Fig. et al. p. pp. vol. no. Dr. Prof. Mr. Ms. St. vs. etc.) 不切; 失败兜底整块。"""
    t = (t or "").strip()
    if not t:
        return []
    prot = re.sub(r"\d\.\d", lambda m: m.group(0).replace(".", u"\x00"), t)
    prot = re.sub(r"(?i)\b(fig|et al|p|pp|vol|no|dr|prof|mr|ms|st|vs|etc)\.",
                  lambda m: m.group(0).replace(".", u"\x00"), prot)
    parts = re.split(r"(?<=[.。．!?])\s+", prot)
    return [p.replace(u"\x00", ".").strip() for p in parts if p.strip()]


# 叙述式: 作者段(允许 ·/・/全角空格/et al.) + 可选 ほか/ら/等 + 括号年份。
# 括号兼容半角 () 与日文全角 （）——日文正文大量使用全角括注。
NARR = re.compile(
    u"([0-9A-Za-z가-힣一-鿿\u30a0-\u30ff\u30fb·.'\\-]{1,40}?)[ \u3000]?"
    u"(?:(?:ほか|ら|等)[ \u3000]?)?"
    u"([（(](?:19|20)\\d{2}[a-z]?"
    u"(?:[ \u3000]*[,，、][ \u3000]*(?:[a-z]|(?:19|20)\\d{2}[a-z]?))*[）)])")
YEAR_SEG = re.compile(r"(?<![\d\-–—])(?:19|20)\d{2}[a-z]?(?![年月日度\d\-])")
# 括注内作者/年份分隔: 半角逗号、全角逗号(，)、日文顿号(、)
SEG_SEP = re.compile(u"[,，、]")
_OPEN_PAREN = {u"(": u")", u"（": u"）"}
_CLOSE_PAREN = set(_OPEN_PAREN.values())
_ETAL_TAIL = re.compile(u"(?:\\bet\\s*al\\.?|\\betc\\.?|외|ほか|ら|等)\\s*$", re.I)
_ABBREV = re.compile(u"(?i)^(?:e\\.?g|i\\.?e|cf|fig|figs|ref|refs|no|pp?|vol|vols|"
                     u"tab|eq|sec|chap|al|etal|et)$")
# 括注里的非作者引导词(日文常见): 例如/参照/注/浏览日 等
_NOT_AUTHOR = re.compile(u"^(?:例えば|例|cf\\.?|参照|注記|注|最終閲覧日|閲覧日|"
                         u"アクセス日|最終更新日|掲載日)")
# 合著作者串内的分隔: and / & / ・ / · / 逗号(半角·全角·顿号)
_AUTHOR_SPLIT = re.compile(u"(?:\\band\\b|&|\u30fb|·|[,，、;；])")
# 作者键与括号之间允许的残留: et al./etal./etc./외/ほか/ら/等 与分隔符、空白
_BETWEEN_CITE = u"(?:etal\\.?|etc\\.?|외|ほか|ら|等|[·・*\\s])*"
NUM_LOOSE = re.compile(r"\[\s*\d{1,3}(?:[,\-\s]\d{1,3})*\s*\]")
NUM_STRICT = re.compile(r"(?<![\[\d])\[\s*(\d{1,3})\s*\]")
# 上标数字引文(日文文献): 形态 '$ ^{n} $' / '$^{n,m)}$' / '^{n)}' / '^{n}'。
# 负向前瞻(?<!\d) 排除科学计数法 '10^{3}'; 内腔数字+逗号/连字符; ')' 在 '}' 内(OCR 实况 '{7)}')。
SUP_LOOSE = re.compile(r"(?<!\d)(?:\$[ ]?)?\^\{(\d{1,3}(?:[,\-\s]\d{1,3})*)\)?\}(?:[ ]?\$)?")
SUP_STRICT = re.compile(r"(?<!\d)(?:\$[ ]?)?\^\{(\d{1,3}(?:[,\-\s]\d{1,3})*)\)?\}(?:[ ]?\$)?")

# ===========================================================================
# 2026-12-01[JP-CITE-SUP] 上标形态扩展（T-20261130-JP-CITE 阶段2 · 提案 A）
#
# 实测：双空篇里 SUP_STRICT 只认 '^{n}'，而 MinerU 输出的上标残留有 5 种写法：
#   ① HTML      <sup>1)</sup> / <sup>1,2)</sup> / <sup>2～6）</sup>
#   ② 括号入花括号  ^{(1)} / ^{(1-3)}
#   ③ $ 与 ^ 带空格  $ ^{1,2} $ / $ ^{12} $
#   ④ 松散花括号     ^ { 3 ) }
#   ⑤ Unicode   ¹ / ⁶） / ⁽²⁾ / ①（带圈）
# 做法：一条 SUP_ANY 覆盖五形态 + 原 '^{n}'；原 SUP_STRICT 保留在 _SENT_CITE 最前，
# 同位置命中时按「先加入者胜」的重叠去重保留 STRICT，从而**原形态的守卫完全不变**，
# 只有新增形态受下面的 >=3 条守卫（见 num_tail_ok），不会造成回退。
# ===========================================================================
SUP_ANY = re.compile(
    u"(?<![\\d])"
    u"(?:"
    u"<sup[^>]{0,40}>[ \\u3000]*[\\(（]?[ \\u3000]*"
    u"(?P<s_html>[0-9０-９][0-9０-９,，、\\-\u2013~\uff5e \\u3000\\)）]*?)"
    u"[ \\u3000]*[\\)）]?[ \\u3000]*</sup>"
    u"|\\$?[ \\u3000]*\\^[ \\u3000]*\\{[ \\u3000]*\\(?[ \\u3000]*"
    u"(?P<s_tex>[0-9０-９][0-9０-９,，、\\-\u2013~\uff5e \\u3000\\)）]*?)"
    u"[ \\u3000]*\\)?[ \\u3000]*\\}[ \\u3000]*\\$?"
    u"|(?P<s_uni>[⁰¹²³⁴⁵⁶⁷⁸⁹]+)"
    u")")
_SUP_FW = dict(zip(u"０１２３４５６７８９", u"0123456789"))
_SUP_UNI = dict(zip(u"⁰¹²³⁴⁵⁶⁷⁸⁹", u"0123456789"))
# 带圈数字 ①=1 … ⑨=9、⑩=10（显式写，不能用 zip 对齐：① 不是 0）
_SUP_CIRCLED = {u"①": u"1", u"②": u"2", u"③": u"3", u"④": u"4", u"⑤": u"5",
                u"⑥": u"6", u"⑦": u"7", u"⑧": u"8", u"⑨": u"9", u"⑩": u"10"}


_HTML_SUP = re.compile(r"</?sup[^>]{0,40}>", re.I)


# 2026-12-07[T-20261207-JP-CITE-CAP] 上标编号是否豁免「文献表最大编号」上限。
# 默认豁免（旧行为）：文献表常抽缺条目，上标 1..N 里超出表号的不在少数，硬砍会丢召回。
# KCI_CSPAN_SUP_CAP=1 时上标也受 max_num 限制（A/B 实验用）。
_SUP_OVER_CAP_OK = os.environ.get("KCI_CSPAN_SUP_CAP") != "1"

# 2026-12-07[T-20261207-JP-CITE-NOLINK] 文献表「没有编号条目」(max_num=0) 时，
# 上标是否仍作为引文标记输出（作者-年体的表本来就没有数字编号，但正文用 ^{n)} 标引文）。
# KCI_CSPAN_SUP_NOLINK=0 关闭（回到旧行为）。
_SUP_NOLINK_OK = os.environ.get("KCI_CSPAN_SUP_NOLINK") != "0"

# 2026-12-07[T-20261207-JP-CITE-PAGELOC] citation_text 是否剥掉尾部页位标。
_STRIP_PAGELOC = os.environ.get("KCI_CSPAN_KEEP_PAGELOC") != "1"
_PAGELOC_TAIL = re.compile(
    u"(?:[\\s,，、]*(?:pp?\\.?|頁|page|pages)\\s*\\d{1,5}(?:\\s*[-–~～]\\s*\\d{1,5})?)+\\s*$", re.I)

# 2026-12-07[T-20261207-JP-CITE-BARECAP] 裸编号（`27)` 等）的上限放宽。
# WB GOLDCITE-MISS90 实证：refs 只抽到 23 条，正文编号连续到 34，24~34 被当越界整批丢掉（17 条）。
# 放宽到 max(max_num*1.5, max_num+5)，仍挡住离谱大数；KCI_CSPAN_BARE_STRICT=1 回到旧行为。
_BARE_SLACK_OK = os.environ.get("KCI_CSPAN_BARE_STRICT") != "1"


def _num_cap_ok(kind, n0, max_num):
    """编号是否在允许范围内（上标另有一套 _SUP_OVER_CAP_OK 口径）。"""
    if not max_num:
        return True
    if kind == "superscript":
        return (not _SUP_OVER_CAP_OK) or n0 <= max_num
    if _BARE_SLACK_OK:
        return n0 <= max(int(max_num * 1.5), max_num + 5)
    return n0 <= max_num


_UNI_TO_DIGIT = dict(list(zip(u"⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")) +
                     list(zip(u"①②③④⑤⑥⑦⑧⑨⑩", ["1", "2", "3", "4", "5",
                                                 "6", "7", "8", "9", "10"])))


def _clean_cite_text(s):
    """引文原文去掉 <sup> 标签外壳，并把 Unicode 上标/带圈数字归一成 ASCII。

    值级口径按 citation_text 里的数字比，'¹' 若不归一就会被判成"这条引文没抓到"
    （00383 的 gold `^{(1)}` vs pred `¹` 实证）。

    2026-12-07[T-20261207-JP-CITE-PAGELOC] 去掉尾部的页位标（`p.13` / `pp.43-44` / `頁13`）：
    gold 的 marker 只记「著者+年」，页位不是引文标记；带页位会让编号集合多出 13/43/44 这类
    假编号（00084 实证：pred `(池尾［2010］pp.43-44)` vs gold `池尾［2010］`）。
    """
    t = _HTML_SUP.sub("", s or "").strip()
    if _STRIP_PAGELOC:
        t = _PAGELOC_TAIL.sub("", t).strip()
    return u"".join(_UNI_TO_DIGIT.get(c, c) for c in t)


def _sup_nums(m):
    """SUP_ANY 匹配 → 编号 int 列表；不合法的形态返回 []。"""
    g = m.groupdict()
    if g.get("s_uni"):
        out = []
        for c in g["s_uni"]:
            v = _SUP_CIRCLED.get(c) or _SUP_UNI.get(c)
            if v is None:
                return []
            out.append(int(v))
        return out
    s = g.get("s_html") or g.get("s_tex") or u""
    s = u"".join(_SUP_FW.get(c, c) for c in s)
    return [int(x) for x in re.findall(r"\d+", s)]


def _sup_unit_guard(m):
    """上标紧跟在 ASCII 字母/数字之后时不收：km² / m³ / 10⁵ / m<sup>3</sup>。
    汉字（cm³ 之外的日文）、假名之后的上标不做此限制。"""
    if m.start() == 0:
        return True
    prev = m.string[m.start() - 1]
    if prev.isascii() and (prev.isalpha() or prev.isdigit()):
        return False
    return True


# ===========================================================================
# 2026-12-01[JP-CITE-BARE] 裸编号引文（提案 B）
# 日文理工科正文大量用行内裸编号 `1)` `2)`，无方括号、无上标。三规则全不覆盖。
# 收窄靠三重条件：① 1~2 位（排除年份）② 前接必须是汉字/假名/句读/右括号
# （排除行首列举「1) 目的」与公式号「(1)」）③ 文末编号条目 >=3（见 num_tail_ok）。
# 另收带前缀形态：[注12] / 文献3) / 文献(1)
# ===========================================================================
BARE_NUM = re.compile(
    u"(?<![\\u56f3\\u8868\\u5f0f])"   # 排除 図N) 表N) 式N)：图号/式号不是引文
    u"(?<=[\\u4e00-\\u9fff\\u3040-\\u30ff\\u3001\\u3002\\uff0c\\uff0e\\)\\uff09])"
    u"[ \\u3000]?"
    u"([0-9０-９]{1,2}(?:[ \\u3000]*[,，、][ \\u3000]*[0-9０-９]{1,2})*"
    u"(?:[ \\u3000]*[\\-\u2013~\uff5e][ \\u3000]*[0-9０-９]{1,2})?)"
    u"[ \\u3000]*[\\)）]")
LIT_NUM = re.compile(
    u"\\[\\s*注\\s*([0-9０-９]{1,3})\\s*\\]"
    u"|文献\\s*[\\(（]?\\s*([0-9０-９]{1,3})\\s*[\\)）]")

_SENT_CITE = (
    (u"narrative", NARR),
    (u"numeric", NUM_STRICT),
    (u"superscript", SUP_STRICT),   # 占位；实际匹配用 SUP_ANY（见 cspan_doc 的 sup_use）
    (u"bare", BARE_NUM),            # 新形态，仅双空篇 + max_num>=3
    (u"lit", LIT_NUM),              # 新形态，仅双空篇 + max_num>=3
)
_NEW_KINDS = (u"bare", u"lit")
# 2026-12-01[JP-CITE-BLOCK] 作者机构上标不是引文: 「前川 透 $^{1}$ 島田隆男 $^{2}$」
# 的 1/2 是机构序号。整块含机构词且短(<160 字)时判作者块, 块内上标不出 span。
# 实测 96 篇双空篇的上标共 221 条, 其中 218 条在正文块、3 条在作者块(仅 2 篇)。
_ORG_TXT = re.compile(u"大学|大学院|研究科|学部|研究所|株式会社|会社|センター|"
                      u"(?i:Inc\\.|Ltd\\.|Univ|Institute|College|Corp)|㈱|（株）|\\(株\\)")

# ===========================================================================
# 2026-12-01[JP-CITE-GUARD] 守卫①: 署名/作者块整块排除。
#
# 误报抽检（两轮 40 篇）里 21 条假 span 有 12 条来自署名块：`氏名1) 氏名1,2) … 所属1)`
# 这类行既没有机构词、也没有句读，原 _author_block 只认「≥2 个上标且短」，
# 遇到 `<sup>` 形态（STRICT 计数为 0）或裸编号形态就漏判，整块当正文。
# ===========================================================================
_SIGN_PAIR = re.compile(u"[\\u4e00-\\u9fff\\u3040-\\u30ff]{1,12}[ \\u3000]*[0-9]{1,2}[)）]")
# 拉丁署名行：`Gotouda,<sup>1</sup> Okamoto,<sup>2</sup> …` / `Departments of <sup>1</sup>…`
# （00930 实证：整块 1308 字、15 作者 + 6 单位，CJK 判据全失效，一次灌 22 条假 span）
_LATIN_SIGN = re.compile(u"[A-Za-z\\.]\\s*[,，]?\\s*(?:<sup[^>]{0,60}>|\\^\\{[^}]{0,12}\\})")
# 分类/步骤标签前导词：`カテゴリ 1)` `Step 2)` —— 是正文内的分类标签，不是引文
_ENUM_LEAD = re.compile(u"(?:カテゴリ|カテゴリー|区分|分類|項目|クラス|グループ|段階|"
                        u"条件|パターン|タイプ|Case|Step|Phase)[ \\u3000]*$", re.I)
_AFFIL_HINT = re.compile(u"大学|大学院|研究科|学部|学科|研究所|研究センター|"
                         u"株式会社|会社|独立行政法人|機構|財団|協会|"
                         u"(?i:Univ|Institute|College|Corp|Inc|Ltd|Dept|Laborator)")

# 守卫③: 图号/表号/式号。`図2)` `表3)` `Photo. 1)` `Fig. 2` `Table 4)` `式(3)`
# 都在正文里与引文同形，抽检 3 例全部误收。命中时该处不收 span。
_FIG_TAB = re.compile(u"(?:図|表|式|写真|付表|付図|Photo|Fig|Tab|Table|Eq|Eqs|"
                      u"Equation|Chart|Appendix|Ref)[\\.\\)]?[ \\u3000]*[0-9]{0,2}"
                      u"[\\.\\)）]?[ \\u3000]*$", re.I)


# 2026-12-01[JP-CITE-BLOCK] 公式句里的上标是数学指数(x^{2}/\frac 等), 不是引文 ——
# 00945 抽检实证: `$$ \frac{\partial u_{i}}{\partial x_{i}}=0 $$` 里的 ^{2} 被当成引文。
_MATH_SENT = re.compile(r"\\(?:frac|partial|sum|int|sqrt|left|right|mathrm|cdot|big|Big|chi|"
                         r"lambda|sigma|alpha|beta|gamma|times|leq|geq|approx)|\\$\\$")


def _author_block(t, n_sup_blk, n_bare_blk=0, sig=False):
    """整块是否为署名/作者行(块内编号是机构序号, 不是引文)。

    sig=False：**原判据**（①②），产物与改造前逐字节一致 —— 严格路径只走这一档。
    sig=True ：追加③署名块、④列表形态，只给扩展路径用（新形态本来没有基线）。

    ① 含机构词且块短（「（〒674-…）明石工業高等専門学校…」）
    ② 多作者行：≥2 个标记且**无任何句读**（「前川 透 $^{1}$ 島田隆男 $^{2}$」）
    ③ 署名块：名+编号成对 ≥2（`氏名1) 氏名1,2) … 所属1)`）——原判据对 `<sup>`（STRICT
       计数 0）与裸编号完全失效，是两轮抽检 12/21 条误报的唯一来源
    ④ 列表形态：≥3 行、过半行以 `编号)` 开头（署名/所属/项目清单）

    前置闸: 块里有句末标点(`。．！？`)就**一定不是**署名行 —— 署名行是名册不是句子。
    42_103 实证: 正文句「大学病院モデル：…できるはずである ^{16,17}。」因含「大学」被
    ①误判成作者块, 一次吃掉 2 条真引文(16/17)。
    """
    if re.search(u"[。．！？]", t):
        return False
    if _ORG_TXT.search(t) and len(t) < 160:
        return True
    n_mark = n_sup_blk + (n_bare_blk if sig else 0)
    if sig and len(t) <= 600 and n_mark >= 2:
        if len(_SIGN_PAIR.findall(t)) >= 2 and (_AFFIL_HINT.search(t) or n_mark >= 2):
            return True
    if n_mark >= 2 and len(t) < 120 and not re.search(u"[。．，,、]", t):
        return True
    if sig and not re.search(u"[。．！？]", t) and len(_LATIN_SIGN.findall(t)) >= 3:
        return True   # 拉丁署名行：名+上标成串（00930）
    if sig and n_mark >= 2:
        lines = [x for x in t.split(u"\n") if x.strip()]
        if len(lines) >= 3:
            n_lead = sum(1 for x in lines if re.match(u"^[ \u3000]*[0-9]{1,2}[)）]", x))
            if n_lead * 2 >= len(lines):
                return True
    return False


def _year_ok(y):
    return y[:4].isdigit() and int(y[:4]) in YEAR_OK


def _at_line_start(s, pos):
    """句内 pos 是否处于行首（前面只有空白或换行）。用于排除清单项符号 `1) 目的`。"""
    if pos == 0:
        return True
    j = pos - 1
    while j >= 0 and s[j] in u" \u3000\t":
        j -= 1
    return j < 0 or s[j] == u"\n"


def _is_enumeration(sent, bare_hits):
    """守卫②：句内裸编号是否构成「清单枚举」而不是引文簇。

    判据必须同时成立，缺一不可（否则会误伤真实引文簇）：
      ① ≥3 个裸编号
      ② 编号从 1 起**严格连续**（1,2,3…）——引文簇几乎不会恰好从 1 连排
         （00074 实证：`もの21)の他…もの22)が` 是 21~26，`<sup>1）2）3）</sup>` 是 1,2,3
          但紧跟 `）` 而非分隔符，见③）
      ③ 每个编号后紧跟空格/顿号/逗号（`1) 人件費`、`2)、旅費`）——引文标记后面
         直接接正文（`21)の他`、`12)では`），不插分隔符

    正例（应判枚举）：`補助対象経費は 1) 人件費、2) 旅費、3) 外注費`
    反例（应判引文）：`…を調査したもの21)の他、…もの22)がある`（21 起、无分隔符）
    """
    if len(bare_hits) < 3:
        return False
    vals = []
    for h in bare_hits:
        m = h[3]
        grp = u"".join(_SUP_FW.get(c, c) for c in (m.group(1) or u""))
        ds = re.findall(r"\d+", grp)
        if len(ds) != 1:
            return False
        sep_after = sent[m.end():m.end() + 1] in (u" ", u"\u3000", u"\u3001", u",",
                                                 u"\u201c", u"\u201d", u"\"")
        lead_before = bool(_ENUM_LEAD.search(sent[:m.start()]))
        if not (sep_after or lead_before):
            return False
        vals.append(int(ds[0]))
    return vals == list(range(1, len(vals) + 1))


def _strip_etal(s):
    return _ETAL_TAIL.sub("", (s or "").strip()).strip()


def _author_ok(s):
    """括注作者段是否成立: 汉字/韩文 1 字起(日文「堤ほか」), 拉丁至少 2 字母;
    e.g./i.e./Fig./al. 等缩写与纯年份段出局; 例如/参照/浏览日 等引导词出局。"""
    t = _strip_etal(s)
    if _NOT_AUTHOR.match(t.strip()):
        return False
    core = re.sub(u"[^0-9A-Za-z가-힣一-鿿\u30a0-\u30ff]", "", t).strip(".")
    if not core or _ABBREV.match(core):
        return False
    if re.search(u"[가-힣一-鿿]", core):
        return True
    if re.search(u"[\u30a0-\u30ff]", core):
        return True          # 片假名姓氏（デュレット/スミス）最少 2 字
    return len(core) >= 2


def _author_parts(s):
    """合著串拆成单个作者(保留原序), 供首作者回链兜底。"""
    return [p.strip() for p in _AUTHOR_SPLIT.split(_strip_etal(s or "")) if p.strip()]


def _paren_cite(inner):
    """括注式判定: 括号内必须同时有(作者段)与(四位年份段)——只含年份的括号(如
    '(2015 개정교육과정)')在此自然出局, 回链比对兼任误报过滤器。返回 (author_token, year) 或 None。
    作者/年份分隔兼容 ',' '，' '、'; 无逗号的 '山田 2018' 从年份段剥离年份后取作者。"""
    if not inner:
        return None
    segs = [s.strip() for s in SEG_SEP.split(inner) if s.strip()]
    year = None
    for s in segs:
        for m in YEAR_SEG.finditer(s):
            if _year_ok(m.group(0)):
                year = m.group(0)
    if year is None:
        return None
    for s in segs:
        m = YEAR_SEG.search(s)
        if m:
            rest = s[:m.start()].strip(u" ,，、;；")   # 年份前才是作者; 年份打头(2015 改革)出局
        else:
            rest = s.strip()
        if rest and _author_ok(rest):
            return rest, year
    return None


def _narr_name_ok(name):
    """叙述式名字段: 汉字/韩文/拉丁; 单个汉字(日文姓氏「堤ほか」)成立,
    单个韩文虚词('는'/'과')仍出局; 纯拉丁至少 2 字母。"""
    core = re.sub(u"[^0-9A-Za-z가-힣一-鿿\u30a0-\u30ff]", "", _strip_etal(name))
    if not core or _ABBREV.match(core):
        return False
    if re.search(u"[一-鿿\u30a0-\u30ff]", core):
        return True
    return len(core) >= 2


def _author_fold(s):
    value = re.sub(r"\*", "", s or "").strip()
    value = _strip_etal(value)
    return _foldv(value)


def _edit_distance_le1(a, b):
    """有界 OCR 容错：只允许一次替换或单字符插入/删除。"""
    if a == b:
        return True
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if len(a) > len(b):
        a, b = b, a
    if len(b) != len(a) + 1:
        return False
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
        else:
            j += 1
            if j - i > 1:
                return False
    return True


def _author_matches(value, row):
    key = _author_fold(value)
    if key and key in row["af"]:
        return True
    for part in _author_parts(value):
        pk = _author_fold(part)
        if len(pk) >= 2 and pk in row["af"]:
            return True
    if len(key) < 5:
        return False
    return any(_edit_distance_le1(key, _author_fold(k)) for k in row["akeys"])


def _fold_map(text):
    """返回折叠文本及每个折叠字符对应的原文下标，匹配后仍可精确切原文。"""
    folded, positions = [], []
    for i, ch in enumerate(text or ""):
        for out in _foldv(ch):
            folded.append(out)
            positions.append(i)
    return "".join(folded), positions


def _author_keys(r):
    """由本篇 references 生成作者定位键；机构只留全名，人名补常见姓氏形态。"""
    authors = [a for a in (r.get("authors") or []) if a]
    raw = (r.get("authors_raw") or "").strip()
    vals = list(authors)
    if raw and len(authors) <= 1:
        vals.append(raw)
    keys = set()
    for value in vals:
        value = _strip_etal(value.strip())
        value = value.strip(" ,.;·*")
        if len(_author_fold(value)) >= 2:
            keys.add(value)
        if not AFFIL_HEAD.search(value):
            tokens = [x for x in re.findall(r"[A-Za-z]+", value) if len(x) >= 2]
            for token in {tokens[0] if tokens else "", tokens[-1] if tokens else ""}:
                if len(token) >= 2:
                    keys.add(token)
    return sorted(keys, key=lambda x: (-len(_author_fold(x)), x))


def _narrative_reverse(sent, m, ridx):
    """用本篇同年作者键向左锚定叙述式边界，返回 (原文起点, 完整作者段)。"""
    year = m.group(2).strip(u"()（）")[:5]
    if not _year_ok(year):
        return None
    left = sent[:m.start(2)]
    folded, positions = _fold_map(left)
    best = None
    for row in ridx.rows:
        if row["y4"] != year[:4]:
            continue
        for key in row["akeys"]:
            k = _author_fold(key)
            if len(k) < 2:
                continue
            idx = folded.rfind(k)
            while idx >= 0:
                between = folded[idx + len(k):]
                if re.fullmatch(_BETWEEN_CITE, between, re.I):
                    start = positions[idx]
                    name = left[start:].strip()
                    score = (row["yfull"] == year, len(k), idx)
                    if best is None or score > best[0]:
                        best = (score, start, name)
                    break
                idx = folded.rfind(k, 0, idx)
    if best is None:
        for token in re.finditer(r"[A-Za-z가-힣一-鿿]{5,}", left):
            key = _author_fold(token.group(0))
            between = _foldv(left[token.end():])
            if not re.fullmatch(_BETWEEN_CITE, between, re.I):
                continue
            for row in ridx.rows:
                if row["y4"] != year[:4] or not _author_matches(key, row):
                    continue
                score = (row["yfull"] == year, len(key), token.start())
                if best is None or score > best[0]:
                    best = (score, token.start(), left[token.start():].strip())
    return (best[1], best[2]) if best else None


def _split_top_level(text, separators=";；"):
    """按非嵌套分号切分，返回 (文本, 起点, 终点)。括号深度兼容全角 （）［］｛｝。"""
    out, start, depth = [], 0, 0
    for i, ch in enumerate(text):
        if ch in u"([{（［｛":
            depth += 1
        elif ch in u")]}）］｝":
            depth = max(0, depth - 1)
        elif ch in separators and depth == 0:
            out.append((text[start:i], start, i))
            start = i + 1
    out.append((text[start:], start, len(text)))
    return out


def _split_units(text):
    """多引括注拆分: 先按顶层分号, 再把「两侧都带年份」的中点段(・)拆开——
    作者内部的 ・(如 木村・中西, 2013) 左侧无年份, 不会被拆。"""
    out = []
    for part, a, b in _split_top_level(text):
        segs, start = [], 0
        for m in re.finditer(u"\u30fb", part):
            left, right = part[start:m.start()], part[m.end():]
            if YEAR_SEG.search(left) and YEAR_SEG.search(right):
                segs.append((left, start, m.start()))
                start = m.end()
        if not segs:
            out.append((part, a, b))
            continue
        segs.append((part[start:], start, len(part)))
        out.extend((t, a + s, a + e) for t, s, e in segs)
    # 「（町田；1962）」：分号在这里是作者-年份分隔，不是多引分隔。把「只含年份」的
    # 单元并回前一个单元（前一个不含年份时），否则两半都判不成引文（02254 实证）。
    merged = []
    for text, a, b in out:
        if merged and YEAR_SEG.search(text) and not re.search(
                u"[^\d\s\-–~〜,，、；;]", YEAR_SEG.sub("", text)):
            ptext, pa, pb = merged[-1]
            if not YEAR_SEG.search(ptext):
                merged[-1] = (ptext + "；" + text, pa, b)
                continue
        merged.append((text, a, b))
    return merged


def _paren_hits(sent):
    """平衡括号扫描(半角 () 与日文全角 （）)；多引括注逐单元返回不重叠的
    (start,end,kind,(author,year))。"""
    hits, stack = [], []
    for i, ch in enumerate(sent):
        if ch in _OPEN_PAREN:
            stack.append((i, ch))
        elif ch in _CLOSE_PAREN and stack:
            start, opener = stack.pop()
            # OCR 常把「（… ）」写成「（… )」，混用括号按同一对处理（01511 实证：
            # 严格配对会让整串四组作者-年份引文一起丢失）
            if ch != _OPEN_PAREN[opener] and not (opener in u"（(" and ch in u"）)"):
                continue
            if stack:
                continue
            inner = sent[start + 1:i]
            units = _split_units(inner)
            parsed = []
            for text, a, b in units:
                got = _paren_cite(text)
                if got:
                    parsed.append((a, b, text, got))
            if not parsed:
                continue
            if len(units) == 1 and len(parsed) == 1:
                hits.append((start, i + 1, "parenthetical", parsed[0][3]))
                continue
            for a, b, text, got in parsed:
                lead = len(text) - len(text.lstrip())
                trail = len(text) - len(text.rstrip())
                hits.append((start + 1 + a + lead, start + 1 + b - trail,
                             "parenthetical", got))
    return hits


class _RefIndex(object):
    """references[] 对号索引: 作者键、原文折叠文本与完整年份。"""

    def __init__(self, refs):
        self.refs = refs or []
        self.rows = []
        for i, r in enumerate(self.refs):
            self.rows.append({
                "index": i, "num": r.get("num"), "uid": r.get("uid"),
                "page": (r.get("page") or 1),
                "af": _author_fold(r.get("authors_raw") or "; ".join(r.get("authors") or [])),
                "akeys": _author_keys(r),
                "yfull": r.get("year") or "",
                "y4": (r.get("year") or "")[:4],
            })
        self.max_num = max([r["num"] for r in self.rows if isinstance(r["num"], int)] or [0])

    def link_ay(self, author_tok, year, page):
        """作者+年份对号：完整年份后缀优先，再退四年前四位；多候选仍按页距取最近。
        返回 (best_row, n_candidates, matched_author, matched_year)。"""
        key = _author_fold(author_tok)
        y4 = year[:4]
        a_hits = [r for r in self.rows if key and key in r["af"]]
        if not a_hits:
            # 合著串(and/&/・/·/逗号)按首作者兜底:「Kimura and Tsutsumi」「三田村・吉川」
            for part in _author_parts(author_tok):
                pk = _author_fold(part)
                if len(pk) < 2:
                    continue
                hits = [r for r in self.rows if pk in r["af"]]
                if hits:
                    key, a_hits = pk, hits
                    break
        if not a_hits:
            a_hits = [r for r in self.rows if r["y4"] == y4 and _author_matches(key, r)]
        full = [r for r in a_hits if r["yfull"] == year]
        exact = [r for r in a_hits if r["y4"] == y4]
        pool = full or exact or a_hits or [r for r in self.rows if r["y4"] == y4]
        if not pool:
            return None, 0, False, False
        best = min(pool, key=lambda r: abs((r["page"] or 1) - (page or 1)))
        return best, len(pool), bool(a_hits), any(r["y4"] == y4 for r in self.rows)

    def link_num(self, num, page):
        """数字式对号: 按 num 过滤(1632041 两段重复 1..13/1..14 由此消歧), 页距升序取最近。"""
        pool = [r for r in self.rows if r["num"] == num]
        if not pool:
            return None, 0
        return min(pool, key=lambda r: abs((r["page"] or 1) - (page or 1))), len(pool)


def _ref_pages(pdata, pages):
    """文献区页集合(含 §44 回退)——与 refs.py refs_doc 同口径重跑(那边是局部变量拿不到;
    改一处必须同步另一处)。"""
    ref_pages = [p for p in pages if pdata[p].get("in_ref")]
    if not ref_pages:
        # 2026-12-03[T-20261203-JP-REFRESH] 回退①: refs==[] 时 in_ref 全空, 参考文献页会被当正文
        # (00857/00481 的 "A69, 033805 (2004)." 就是这么进 citation_spans 的)。改按页标题识别。
        # 只在多页文档生效: 单页予稿集的文献表与正文同页, 把整页标成文献页会把正文全吞掉。
        if len(pages) > 1:
            for p in pages:
                if p == 0:
                    continue
                for u in pdata[p].get("unified") or []:
                    head = ((u.get("main_text") or "").strip().split("\n") or [""])[0]
                    if _REF_HEAD_LINE.match(head.strip()):
                        return sorted(set(range(p, max(pages) + 1)))
        return []
    p0 = min(ref_pages) - 1
    if p0 >= 0 and any(u["type"] == "Section-header"
                       and regress.REF_HEAD.search((u["main_text"] or "").split("\n")[0] or "")
                       for u in pdata[p0]["unified"]):
        ref_pages = sorted(set(ref_pages) | set(range(p0, max(ref_pages) + 1)))
    return ref_pages


# 文献页标题（行首匹配，避免正文里的「文献[2]において」误判）
_REF_HEAD_LINE = re.compile(
    u"^(?:参\\s*考\\s*文\\s*献|引\\s*用\\s*文\\s*献|文\\s*献\\s*リ\\s*ス\\s*ト|References?|REFERENCES|"
    u"Bibliography|Works\\s+Cited|Literature\\s+Cited)", re.I)
# 文献条目行首: '[1] …' / '1) …' / '1. …'
_REF_ENTRY_LINE = re.compile(u"^\\s*(?:\\[\\d{1,3}\\]|\\d{1,3}[)）.．])\\s*\\S")
_REF_YEARISH = re.compile(u"[(（]\\s*(?:19|20)\\d{2}[a-z]?\\s*[)）]|(?:19|20)\\d{2}[.．]\\s*$")
_REF_JOURNAL_HINT = re.compile(
    u"et\\s+al|\\bVol\\.?\\s*\\d+|\\d+\\s*,\\s*\\d+|\\bpp?\\.\\s*\\d+|"
    u"学会|論文集|研究|誌|Journal|Phys\\.|Chem\\.|Proc\\.|Lett\\.|Rev\\.", re.I)


def _looks_like_ref_block(t):
    """整块是不是文献表的条目列表（无 in_ref 标注时唯一的证据）。

    00857 的 `1) T. Kawachi et al. Phys. Rev. A69, 033805 (2004).`、
    00481 的 `[1] G. Peleckis, et al., Appl. Phys. Lett. 88, 132507 (2006).`、
    29_0_29_91 的 `[1] 梅田信・桑原亮: …, Vol. 71, I_127 ~ I_134, 2015.`
    —— 都是「编号 + 作者 + 刊名卷页 + 年份」，正文句子不长这样。

    **别把正文里的编号行当文献**：`1) Bligh & Dyer 法にて抽出した…`（9_1）、
    `1) 学会賞選考委員（2003, 2004年度…）`（00844）都曾因为「行首编号 + 有年份/刊名词」
    被整块跳过，一篇丢 5~7 条真引文（40_10569/9_1 实证）。所以：
      · 方括号 `[n]` 条目 —— 强信号，只要有年份收尾即可；
      · `n)` 条目 —— 必须无日文助词、无句号，且同时有 et al/Vol./pp/卷页 与 (年)。
    """
    lines = [x for x in (t or "").split("\n") if x.strip()]
    if not lines:
        return False
    hits = [x for x in lines if _REF_ENTRY_LINE.match(x)]
    if len(hits) >= 2:
        # 多个「编号行」≠ 文献表：正文里的「1) … 2) …」步骤列表也长这样
        # （9_1 的 "1) Bligh & Dyer 法にて…" 段被整块跳过，一篇丢 7 条真引文）。
        # 要求：至少 2 条命中行带年份收尾，且命中行占全块多数。
        yearish = [x for x in hits if _REF_YEARISH.search(x)]
        return len(yearish) >= 2 and len(hits) * 2 >= len(lines)
    if not hits:
        return False
    h = hits[0]
    if re.match(u"^\\s*\\[\\d{1,3}\\]", h):
        return bool(_REF_YEARISH.search(h) or _REF_JOURNAL_HINT.search(h))
    if _HIRA_PARTICLE.search(h) or u"。" in h or u"．" in h:
        return False          # 日文正文句子
    return bool(_REF_YEARISH.search(h)) and bool(_REF_STRONG.search(h))


# 日文助词/句末（正文句的强信号，文献条目里一般没有）
_HIRA_PARTICLE = re.compile(u"[はがをにでとものへや]")
# 文献条目的强信号：et al / Vol. / pp. / 卷页「卷,页」
_REF_STRONG = re.compile(u"et\\s+al|\\bVol\\.?\\s*\\d+|\\bpp?\\.\\s*\\d+|\\d+\\s*,\\s*\\d+", re.I)


# 无链接 span 的「非引文」形态：纯日期 / 表图号 / 期間·年度说明 / 书刊条目残片
_CITE_DATE_ONLY = re.compile(
    u"^[（(]?\\s*(?:19|20)\\d\\d\\s*[./年-]\\s*\\d{1,2}\\s*(?:[./月-]\\s*\\d{1,2}\\s*日?)?"
    u"(?:\\s*[)）]?\\s*(?:編成|現在|時点|版|年度))?\\s*[)）]?$")
_CITE_TABLE = re.compile(u"^[（(]?\\s*(?:表|図|Fig\\.?|Table|式)\\s*\\d+", re.I)
_CITE_PERIOD = re.compile(u"期間|年度|月\\s*\\d+\\s*日号|受付|受理|投稿日|掲載|巻\\s*\\d+\\s*号")
# 括注里带完整日期（00057「（…調査の1/10,000発生地（2004.10.24 編成））」）
_CITE_FULL_DATE = re.compile(u"(?:19|20)\\d\\d\\s*[./]\\s*\\d{1,2}\\s*[./]\\s*\\d{1,2}")
# 年开头的事件说明（02180「（1992年、IT振興策「IT2000」計画発表）」）
_CITE_YEAR_LEAD = re.compile(u"^[（(]?\\s*(?:19|20)\\d{2}\\s*[年.,、]")
# 刊名卷(期), 年 / 卷 (年)：文献条目残片（00864「（科博研報B 類 18(4), 1992）」/「87 (1997)」）
_CITE_VOL_YEAR = re.compile(u"\\d+\\s*\\(\\s*\\d+\\s*\\),?\\s*(?:19|20)\\d{2}|^[（(]?\\s*\\d{1,4}\\s*[（(]\\s*(?:19|20)\\d{2}\\s*[)）]\\s*$")
# 出版者+年（00191「（誠文堂新光社1992）」）：汉字/假名串紧贴 4 位年份、中间无逗号
_CITE_CJK_PUB_YEAR = re.compile(u"^[（(]?\\s*[一-鿿ァ-ヶ]{2,}\\s*(?:19|20)\\d{2}\\s*[)）]?$")


# 「卷页(年)」残片：'132507 (2006)' / '441 (1993)'（00481/00857 的文献条目被切句后剩下的）
_CITE_VOL_PAGE = re.compile(u"^\\d{1,7}\\s*[（(]\\s*(?:19|20)\\d{2}\\s*[)）]\\s*\\.?$")


def _unlinked_is_noise(span):
    """无链接 span 里明显不是引文的形态（日期/表图号/期間·年度/文献条目行/卷页残片）。

    只挡这些**强形态**，不按「无链接」一刀切：gold 里有 26 篇的引文是纯散文式
    （`Bradford (1976)` / `Hanson et al., 2006`），一体丢弃会让引文句召回掉 9pp。
    """
    ct = (span.get("citation_text") or "").strip()
    s = (span.get("sentence") or span.get("raw") or "").strip()
    if ct and (_CITE_DATE_ONLY.match(ct) or _CITE_TABLE.match(ct) or _CITE_PERIOD.search(ct)
               or _CITE_FULL_DATE.search(ct) or _CITE_YEAR_LEAD.match(ct)
               or _CITE_VOL_YEAR.search(ct) or _CITE_CJK_PUB_YEAR.match(ct)):
        return True
    # 卷页残片：整个引文文本就是「数字 (年)」，且所在句没有日文助词（不是正文句）
    if ct and _CITE_VOL_PAGE.match(ct) and not re.search(u"[はがをにでとものへや]", s):
        return True
    return bool(_REF_ENTRY_LINE.match(s))


# 2026-12-07[T-20261207-JP-CITE-REF-FRAGMENT]
# 投稿/受理/改訂等**编辑流程日期**：永不是引文，且常带链接（00054 的 Received 有 linked_refs）。
_EDITORIAL_DATE = re.compile(
    u"(?:Received|Accepted|Revised|Published|受理|改訂|掲載|采録|採録|受付|"
    u"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    u"[ \\u3000]*\\d{1,2}[ \\u3000]*,?[ \\u3000]*\\d{4})", re.I)

# 文献表行的强形态（整条引文就是片段时才判）：
#   JPSJ.71.162-173(2002)   刊名缩写.卷.页(年)
#   4986 (2000) / 036405 (2007)   文献首页(年)
#   55 (1986) 2457          卷(年) 首页
_REF_FRAG_LATIN = re.compile(
    r"^[A-Z][A-Za-z\.\-]{1,14}\.?\s*\d{1,3}\s*[.:]\s*\d{1,5}(?:\s*[-\u2013]\s*\d{1,5})?"
    r"\s*\(\s*(?:19|20)\d{2}\s*\)")
_REF_FRAG_PAGE_YEAR = re.compile(r"^\d{3,6}\s*\(\s*(?:19|20)\d{2}\s*\)\s*$")
_REF_FRAG_VOL_YEAR = re.compile(
    r"^\d{1,4}\s*\(\s*(?:19|20)\d{2}\s*\)\s*[\d\-]{1,8}\s*$")
_REF_FRAG_VOL_PAGE = re.compile(r"^\d{1,3}\s*[:\uff1a]\s*\d{1,5}(?:\s*[-\u2013]\s*\d{1,5})?$")


def _is_ref_or_editorial(span):
    """文献表残片 / 编辑流程日期 —— 不是引文，有无链接都剔。"""
    ct = (span.get("citation_text") or "").strip()
    if not ct:
        return False
    if _EDITORIAL_DATE.search(ct):
        return True
    c = ct.strip(u"()\uff08\uff09[]\uff3b\uff3d ")
    return bool(_REF_FRAG_LATIN.match(c) or _REF_FRAG_PAGE_YEAR.match(c)
                or _REF_FRAG_VOL_YEAR.match(c) or _REF_FRAG_VOL_PAGE.match(c))




# ===========================================================================
# 2026-12-02[T-20261202-JP-CITE-UNLINKED] 未链接的文本标记（方案 A）
# 有文本标记、但没有文献表 / 没有对号目标的篇：单列 citation_markers_unlinked，
# **绝不写进 citation_spans** —— 后者是"已对号引文"，混进来等于虚报召回。
# 只收两种形态（方括号 [n] 与上标 ^{n}/<sup>n</sup>）；裸编号「n)」与「(n)」不收：
# 日文清单/图号/式号大量使用这两形，靠守卫区分成本高、收益低。
# 守卫沿用扩展路径那三道：作者/机构行整块跳过、行首连续枚举、图/表/式号、单位幂次、数学句。
# ===========================================================================
# 作者-年份方括号「[Ghiasi 20]」「［鎌形 他 2006］」：无文献表时也是引文标记，
# 只是没有可对号的编号。gold 把年份当编号记（02340/01150/01979 实证），不单独收这类，
# 这几篇的覆盖率恒为 0。
_AY_MARK = re.compile(u"[\\[［]\\s*([^\\]］]{2,60}?)\\s*([12]\\d{3}|'?\\d{2})\\s*[\\]］]")


_LAT_AUTHOR_SUP = re.compile(
    r"[A-Z][A-Za-z\-\u00C0-\u024F\.]{1,20}(?:[ \u3000]+[A-Z][A-Za-z\-\u00C0-\u024F\.]{1,20}){0,2}"
    r"[ \u3000]*\$?[ \u3000]*\^[ \u3000]*\{")


_AUTHOR_SUP_PAIR = re.compile(
    u"[\u4e00-\u9fff\u3040-\u30ff]{1,16}\\s*\\$?[ \u3000]*\\^[ \u3000]*\\{[ \u3000]*[0-9０-９]")


def _unlinked_markers(blocks):
    """返回 [{page, uid, raw, kind, linked: False}]，按 (page,uid,编号) 去重。"""
    out, seen = [], set()

    def _fig_pre(sent, pos):
        return bool(_FIG_TAB.search(sent[max(0, pos - 6):pos]))

    for p, u, t, n_sup_blk, n_bare_blk, _strict in blocks:
        if _author_block(t, n_sup_blk, n_bare_blk, sig=True):
            continue          # ① 作者/机构行整块跳过（编号是序号不是引文）
        # ①b 署名行（「籔内和真 ^{1)} 横島潤紀 ^{2)(3)} …」）：名+上标成串、整块无句末标点。
        # _author_block 的 ④ 只认「名1)」形态，`$ ^{1)} $` 中间隔着 $ 与空格，认不出来
        # （01297/01274/02235/00583 抽检实证：整块 3~8 条全是作者序号）。
        if len(_AUTHOR_SUP_PAIR.findall(t)) >= 3 and not re.search(u"[。．]", t):
            continue
        # 拉丁署名行（`Tosifusa Toda ^{1}, Megumi Nakamura ^{1}`，00334 实证）：
        # _LATIN_SIGN 要求标点紧跟标号，`Toda $ ^{1} $` 中间隔着 $ 与空格，认不出，
        # 这里用「拉丁姓氏 + 可选 $ + ^{」成串另判。
        if len(_LAT_AUTHOR_SUP.findall(t)) >= 3 and not re.search(u"[。．]", t):
            continue
        for sent in _sentences(t):
            if not sent.strip() or _MATH_SENT.search(sent):
                continue
            # 上标/方括号本身就是引文标记，不做图号守卫：日文正文常见
            # 「図1 ^{(1)} に示すように」（00809），按前 6 字判会把正文引文全挡掉。
            # 图号/表号守卫只留给裸编号（`図12)` 那种）。
            sups = [m for m in SUP_ANY.finditer(sent) if _sup_unit_guard(m)]
            # ② 行首连续枚举（1) 2) 3)）—— 上标形态同样可能是清单
            if sups and _is_enumeration(sent, [(0, 0, 0, m) for m in sups]):
                sups = []
            # 「[001] [010] [100]」是晶向指数不是引文（01723 实证）；带前导零的三位方括号一律不收
            brackets = list(NUM_LOOSE.finditer(sent))
            # 三位方括号成串（[100] [010] [001]）是晶向指数，整串都不是引文
            if len([m for m in brackets if re.fullmatch(r"[\[\s]*\d{3}\s*\]", m.group(0))]) >= 3:
                brackets = []
            # 带前导零的三位方括号（[001]/[010]）单独出现也不是引文编号
            brackets = [m for m in brackets
                        if not re.fullmatch(r"\[\s*0\d{1,2}\s*\]", m.group(0))]
            # 裸编号「n)」：日文理工科的主力形态（BARE_NUM 已排除行首/図表式前缀），
            # 再叠 _is_enumeration 挡「1) 人件費、2) 旅費」这类清单。
            bares = []
            for m in BARE_NUM.finditer(sent):
                pre12 = sent[max(0, m.start() - 12):m.start()]
                # 图/表号（`(図1、2)` 的 2）、年号（`（昭和25）年` 的 25）、条文章节号/点号
                if re.search(u"[図表式]\\s*\\d", pre12) or re.search(u"[昭和平成令和]\\s*$", pre12):
                    continue
                if re.search(u"[点番頁行条項節章]\\s*$", pre12):
                    continue
                bares.append(m)
            if bares and _is_enumeration(sent, [(0, 0, 0, m) for m in bares]):
                bares = []
            # 收稿/受理/DOI 也是方括号包着年份，不是引文（02191/02561/00201 实证）
            ay = [m for m in _AY_MARK.finditer(sent)
                  if re.search(u"[A-Za-z\\u3040-\\u30ff\\u4e00-\\u9fff]", m.group(1))
                  and not re.search(u"(?i)received|accepted|published|online|doi|issn|©", m.group(0))]
            for kind, ms in (("superscript", sups), ("bracket", brackets),
                             ("author_year", ay), ("bare", bares)):
                for m in ms:
                    nums = re.findall(r"\d+", m.group(0))
                    if not nums:
                        continue
                    key = (p, u.get("uid"), nums[0])
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append({"page": p + 1, "uid": u.get("uid"),
                                "raw": _clean_cite_text(m.group(0)),
                                "kind": kind, "linked": False})
    out.sort(key=lambda x: (x["page"], x["raw"]))
    return out


def cspan_doc(doc, out_root):
    """单篇: 收集正文 Text 块 → 切句 → 三形态 → 对号 → 产物 citation_spans[] + audit.cspan。"""
    doc_dir = os.path.join(out_root, doc)
    meta_fp = os.path.join(doc_dir, "metadata.json")
    udir = os.path.join(doc_dir, "unified")
    if not os.path.exists(meta_fp) or not os.path.isdir(udir):
        print("跳过 cspan %s: 缺 metadata/unified" % doc)
        return None
    meta = json.load(io.open(meta_fp, encoding="utf-8"))
    refs = meta.get("references") or []
    # 2026-12-02[T-20261202-JP-CITE-SPAN] 无文献表不再整篇跳过：作者-年份/括注形态
    # 不依赖对号（linked_refs 为空，confidence=unlinked），而这类篇的正文引文照样存在
    # （00043 的「（山田，1988）」）。数字式/上标仍有闸门（无 max_num 不开），不会灌噪声。
    refs_less = not refs
    pages = sorted(int(re.match(r"page_(\d+)\.json$", f).group(1))
                   for f in os.listdir(udir) if re.match(r"page_\d+\.json$", f))
    pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8"))
             for p in pages}
    ref_pages = set(_ref_pages(pdata, pages))
    ridx = _RefIndex(refs)
    # 2026-12-01[JP-CITE-UNCOND] 规则**无条件生效**：不再读 metadata 里的 citation_spans
    # 来判断「这篇以前抽到过没有」。旧做法（expand_ok）让同一篇 PDF 的产物依赖历史状态，
    # 从零重跑与增量回刷结果不同，也造成 golden 重跑把新 span 抽空（00074 实证 42→0）。
    # 不回退改由三道守卫保证：①署名块排除 ②枚举守卫 ③图/表/式号守卫（见下）。
    # —— 数字式总开关: 正文分布决定, 与文献表格式解耦 ——
    # 日文文献上标数字引文(^{n}/^{n,m})也计入数字式信号, 与方括号[n]合并判定。
    n_num, n_sup, n_fn, blocks = 0, 0, 0, []
    # 2026-12-01[JP-CITE-SUP] 分开计：strict=原 '^{n}' 形态（守卫不变），
    # any=含新增 5 形态（守卫要求文末编号条目 >=3）。
    n_sup_strict, n_bare, n_lit = 0, 0, 0
    for p in pages:
        if p in ref_pages:
            continue
        for u in pdata[p]["unified"]:
            if u.get("cross_page", {}).get("role") == "head":
                continue   # 与 refs_doc 同口径: 跨页块只收 tail 侧
            if u["type"] == "Footnote":
                n_fn += len(FOOTNOTE_CITE.findall((u["main_text"] or "")))
                continue   # 脚注归 frefs; 行内引文在 Text 块
            if u["type"] != "Text":
                continue
            t = (u["main_text"] or "").strip()
            if not t:
                continue
            if _looks_like_ref_block(t):
                continue      # 文献表条目块(无 in_ref 标注时的兜底), 详见 _looks_like_ref_block
            n_num += len(NUM_LOOSE.findall(t))
            n_sup_blk_strict = len(SUP_STRICT.findall(t))
            n_sup_strict += n_sup_blk_strict
            n_sup_blk = len(SUP_ANY.findall(t))
            n_sup += n_sup_blk
            n_bare_blk = len(BARE_NUM.findall(t))
            n_bare += n_bare_blk
            n_lit += len(LIT_NUM.findall(t))
            # _author_block 入参：上标用**本块** SUP_ANY 计数（HTML <sup> 在 STRICT 下
            # 计 0，会把「Hiroya Gotouda,<sup>1</sup> …」整块作者行当正文，00930 实证
            # 22 条全假）；裸编号也计入（`氏名1) 氏名1,2)` 形态，见守卫①）。
            # 注意必须传本块计数、不能传累计值：42_103 实证传累计值会把后段任意块
            # 在累计到 2 之后全判成作者块（`$ ^{3} $` 被吃掉，15→14）。
            blocks.append((p, u, t, n_sup_blk, n_bare_blk, n_sup_blk_strict))
    # 数字式开启 = (方括号 + 上标)候选足够多, 且超过脚注引用数
    numeric_on = (n_num + n_sup) >= NUMERIC_CITE_MIN and (n_num + n_sup) > n_fn
    # 2026-12-01[JP-CITE-BLOCK] 上标型单独开闸(工单 §4.2「挑占比最高的一类先做」)。
    # ^{n} 是 LaTeX 上标残渣, 日文正文用它标「文献n」而非脚注(脚注块由 FOOTNOTE_CITE
    # 单独计, 所以要求 n_fn==0), 因此不该被「候选 >=3」的总开关卡住 —— 实测 96 篇双空篇
    # 的正文上标全是 1~2 条, 全被压成双空。文献表无编号(max_num=0)时不开: 对号无目标。
    # 2026-12-01[JP-CITE-SUP] 守卫分两档：原 strict 形态沿用 max_num>=1（**不许回退**），
    # 新增 5 形态额外要求 num_tail_ok（文末编号条目 >=3）。
    # 2026-12-02[T-20261202-JP-CITE-SPAN] 闸门从 strict 放宽到 any：MinerU 的正文上标
    # 主力形态是 HTML `<sup>1)</sup>`（00011 实证 15 处），只按 `^{n}` 计会把它整篇判成
    # 「无上标」。max_num>=1 与 n_fn==0 两道仍在，产物侧改用 SUP_ANY。
    # 作者-年份体的文献表没有编号（max_num=0），但正文仍用 <sup>1)</sup> 标脚注式引文；
    # 这种篇只要「有文献表 + 无脚注编号体系」就开上标闸，编号上限交给 _FIG_TAB 与署名块守卫。
    # 无文献表的篇不再整篇跳过（作者-年份形态不依赖对号），但上标仍要求有文献表：
    # 完全没有文献表的篇里 <sup>n</sup> 多半是作者/机构序号，灌进来就是脏 span。
    sup_on = not n_fn and bool(n_sup) and (bool(ridx.max_num) or bool(refs))
    # 2026-12-01[JP-CITE-BLOCK] 方括号型同理单独开闸: `[n]` 是明确引文标记(不像日文
    # 「N)」会与「手順 1) 2)」列举混淆), 29 篇双空篇的正文只有 1~2 条 `[n]`, 同样被
    # 「候选 >=3」压掉。条件与 sup_on 同构: 有候选 + 无脚注候选 + 文献表有编号。
    # span 侧仍受 `n0 > ridx.max_num` 上限保护, 超表编号不会出。
    # 2026-12-07[T-20261207-JP-CITE-FN] 放开「有脚注编号就整篇禁用」：
    # 00026 实证：正文引文写成 (3) (4) (5)…，只因该篇另有脚注编号体系(n_fn>0)，
    # numeric/bare 两道闸门全关 → 整篇 0 条。改为**整篇放开 + 逐条要求对号命中**
    # （见下方 `n_fn and kind != "superscript" and not best` 守卫），
    # 脚注编号对不上文献表时仍然不收。
    # KCI_CSPAN_FN_NEW=1 才启用「有脚注编号也放行 + 逐条要求对号」的新行为。
    # A/B 实测(gold 237): 42→42 中性（3 篇变对、3 篇变错），且 00026 那族真正的瓶颈是
    # references=0（无对号目标），不是闸门，故默认保持旧行为，避免未验证的噪声。
    # 2026-12-07[T-20261207-JP-CITE-FN] 默认放宽：脚注编号篇(n_fn>0)也开上标/数字标记，
    # 逐条要求对号命中。A/B(gold 232): 召回 57.7->58.5(+0.8pp)，多余率不变(37.3%)。
    # KCI_CSPAN_FN_OLD=1 回到旧行为（整篇禁用）。
    _fn_relax = os.environ.get("KCI_CSPAN_FN_OLD") != "1"
    num_on = bool(n_num) and bool(ridx.max_num) and (_fn_relax or not n_fn)
    # 提案 B 的跨页守卫：文末存在 >=3 条编号条目才收新形态（裸编号/带前缀/上标变体）。
    # ridx.max_num 是本篇文献表最大编号，>=3 即「至少 3 条编号条目」；n_fn>0 说明脚注
    # 另有编号体系，混用会灌噪声，故一并排除。
    # 提案 B 的跨页守卫：文末存在 >=3 条编号条目才收新形态（裸编号/带前缀/上标变体）。
    # 2026-12-07[T-20261207-JP-CITE-FN] 去掉 `not n_fn`：有脚注编号的篇同样要收，
    # 由逐条「必须对号命中」守卫挡掉真实脚注编号。
    num_tail_ok = (ridx.max_num >= 3) and (_fn_relax or not n_fn)
    ambiguous = (not numeric_on) and (not sup_on) and (not num_on) and (n_num + n_sup) > 0

    def _extract(extended):
        """extended=False 走原路径（SUP_STRICT + 原 _author_block + 无新守卫）：
        产物与改造前逐字节一致，已有引文的篇不被改动。
        extended=True 才启用六形态 SUP_ANY、裸编号/[注N] 与三道守卫。
        走不走扩展路径**只看本次严格路径的产物是否为空**，不读 metadata 历史。"""
        new_on = extended and num_tail_ok
        # 上标形态一律用 SUP_ANY：HTML <sup> / $^{n}$ / Unicode 上标是同一个语义；
        # 只在 extended 时启用会让「已经抽到 1 条 ^{n}」的篇整篇丢掉 <sup> 引文。
        sup_use = SUP_ANY
        out = []
        for p, u, t, n_sup_any, n_bare_blk, n_sup_str in blocks:
            author_blk = (_author_block(t, n_sup_any, n_bare_blk, True) if extended
                          else _author_block(t, n_sup_str, 0, False))
            # 2026-12-02[T-20261202-JP-CITE-SPAN] 署名头守卫：块首句常是
            # 「Nao Konagai,<sup>1,2</sup> MD, …」「波戸岡俊三¹・森 正一¹・…」
            # 这类作者行，后面紧跟正文/要旨，含「。」使 _author_block 整块判否 → 上标被当引文
            # （00623 一次灌 39 条、00930 20 条、00658 9 条实证）。这里按**块首句**单独判：
            # 首句内有 ≥2 个编号标记且带逗号/中点 → 判为署名行，跳过该句。
            _head = t
            for _sep in (u"。", u"．"):
                _i = t.find(_sep)
                if _i >= 0:
                    _head = t[:_i]
            _n_head = len(SUP_ANY.findall(_head)) + len(BARE_NUM.findall(_head))
            _author_head = (_n_head >= 2 and bool(re.search(u"[,，、・]", _head))) or _n_head >= 3
            # 机构清单：块里出现邮编/「大学・研究所・会社」且很短 → 编号是机构序号
            _affil_blk = (len(t) <= 300 and (
                bool(re.search(u"〒", t)) or
                bool(re.match(u"^[\s\d]{0,3}\d[\s]*[\)）.．][\s\S]{0,80}"
                              u"(?:大学|大学院|研究所|研究センター|株式会社|会社)", t)) or
                bool(re.search(u"(?:Tel|TEL|E-mail|e-mail)[:：]?\s*[\d\w]", t))))
            for sent in _sentences(t):
                _sent_in_head = _author_head and t.startswith(sent)
                if _author_head and not _sent_in_head and sent.strip() and sent.strip() in _head:
                    continue   # 署名头首句（含句读被切开时）
                # 署名头很短（一行作者+机构）；首句若长于 200 字，说明句读没切开或
                # 首句本身就是正文，不能整段当署名头（否则一次吃掉整页引文）
                _head_len = len(_head) if (_sent_in_head and len(_head) <= 200) else 0
                # 公式句整句跳过: 里面的 ^{n} 是数学指数, 不是引文(见 _MATH_SENT)
                math_sent = bool(_MATH_SENT.search(sent))
                hits = []
                for kind, rx in _SENT_CITE:
                    if kind == "numeric" and not (numeric_on or num_on):
                        continue   # 方括号闸门: 见上 num_on 注释
                    if kind == "superscript":
                        if not (numeric_on or sup_on or new_on):
                            continue   # 上标闸门: 原形态看 sup_on, 扩展形态看 new_on
                        rx = sup_use     # 双空篇用 SUP_ANY, 其余用 SUP_STRICT（产物不变）
                    if kind in _NEW_KINDS and not new_on:
                        continue   # 裸编号/[注N] 只在双空篇 + 文末编号>=3 时收
                    for m in rx.finditer(sent):
                        if kind == "superscript" and not _sup_unit_guard(m):
                            continue   # km² / m³ / 10⁵ 这类单位/幂次上标不收
                        if extended and _FIG_TAB.search(sent[:m.start()]):
                            continue   # 守卫③: 図2) 表3) Fig. 2 Photo. 1 式(3) 是图/表/式号
                        hits.append((m.start(), m.end(), kind, m))
                hits.extend(_paren_hits(sent))
                # 守卫②: 枚举（仅扩展路径）。只在「清单式枚举」时整句丢弃裸编号，
                # 判据见 _is_enumeration（从 1 连续 + 每项后接分隔符）；真实引文簇
                # （`もの21)の他`、`<sup>1）2）3）</sup>`）保留。行首裸编号是清单项符号
                # （「1) 目的」），一律不收。
                if extended and _affil_blk:
                    hits = [h for h in hits if h[2] not in ("bare", "superscript")]
                if extended:
                    bars = [h for h in hits if h[2] == "bare"]
                    if _is_enumeration(sent, bars):
                        hits = [h for h in hits if h[2] != "bare"]
                    else:
                        hits = [h for h in hits
                                if not (h[2] == "bare" and (
                                    _at_line_start(sent, h[0]) or
                                    # 分类/步骤标签：`カテゴリ 1)` `Step 2)` —— 单条即判，
                                    # 不要求同句 ≥3（00699 实证：三档标签被换行切成三句）
                                    _ENUM_LEAD.search(sent[:h[0]])))]
                hits.sort(key=lambda x: x[0])
                last_end = -1
                for s0, e0, kind, m in hits:
                    if _head_len and s0 < _head_len:
                        continue   # 署名头区域内的编号（作者/机构上标）不是引文
                    previous_end = last_end
                    if s0 < last_end:
                        continue   # 重叠去重(取先出现者)
                    last_end = e0
                    authors, year, best, ncand = None, None, None, 0
                    if kind == "narrative":
                        name = m.group(1)
                        year = m.group(2).strip(u"()（）")[:5]
                        if not _year_ok(year):
                            continue
                        reverse = _narrative_reverse(sent, m, ridx)
                        if reverse:
                            s0, name = reverse
                            if s0 < previous_end:
                                continue
                            if not _narr_name_ok(name):
                                continue
                        elif not _author_ok(name):
                            continue   # 无回链时按括注口径过滤 al./例如 等碎片
                        authors = [name]
                        best, ncand, ma, my = ridx.link_ay(name, year, p + 1)
                        conf = "exact" if (best and ma and my and best in
                                           [r for r in ridx.rows if _author_matches(name, r) and r["y4"] == year[:4]]) \
                            else ("partial" if (best and (ma or my)) else "unlinked")
                    elif kind == "parenthetical":
                        author_tok, year = m
                        authors = [author_tok]
                        best, ncand, ma, my = ridx.link_ay(author_tok, year, p + 1)
                        conf = "exact" if (best and ma and my and best["y4"] == year[:4]
                                           and _author_matches(author_tok, best)) \
                            else ("partial" if (best and (ma or my)) else "unlinked")
                    else:
                        # numeric([n]) / superscript(^{n,m}) / supvariant(HTML·括号·Unicode) /
                        # bare(行内裸 1)) / lit([注N]·文献N)): 逐数字生成独立 span
                        if math_sent and kind == "superscript":
                            continue   # 公式里的 ^{2} 是指数
                        if kind == "superscript" and author_blk:
                            continue   # 作者机构上标, 不是引文(见 _ORG_TXT)
                        if not ridx.max_num and kind != "superscript" and not _SUP_NOLINK_OK:
                            continue   # 文献表无编号 → 数字无可对号目标(上标另议, 见下)
                        if kind == "superscript":
                            # SUP_ANY 有命名组(s_html/s_tex/s_uni)；严格路径走 SUP_STRICT，
                            # 只有 group(1)，必须直接取数字（用 _sup_nums 会因无命名组返回 []）。
                            nums = _sup_nums(m) if extended else [
                                int(x) for x in re.findall(r"\d+", m.group(1) or u"")]
                        else:
                            grp = m.group(1)
                            if grp is None:
                                grp = next((g for g in m.groups() if g), u"")
                            grp = u"".join(_SUP_FW.get(c, c) for c in grp)
                            nums = [int(x) for x in re.findall(r"\d+", grp)]
                        if not nums:
                            continue
                        if kind in (u"superscript", u"bare") and len(nums) > 1:
                            # 多数字上标: 逐数字定位 offset(在 m 覆盖范围内找数字位置)
                            base = m.start()
                            for ni in nums:
                                ds = m.group(0).find(str(ni))
                                if ds < 0:
                                    continue
                                n0 = ni
                                # 上标是明确引文标记，不受文献表编号上限约束（文献表常抽缺条目）；
                                # 裸编号歧义大，仍按上限挡。
                                if not _num_cap_ok(kind, n0, ridx.max_num):
                                    continue
                                year, authors = None, None
                                best, ncand = ridx.link_num(n0, p + 1)
                                if n_fn and kind != "superscript" and not best:
                                    continue   # 有脚注体系时, 未对号命中的裸编号视为脚注号
                                conf = "exact" if best else "unlinked"
                                s_off, e_off = base + ds, base + ds + len(str(ni))
                                out.append({
                                    "page": p + 1, "uid": u["uid"], "kind": kind,
                                    "sentence": sent, "raw": sent,
                                    "citation_text": _clean_cite_text(sent[s_off:e_off]),
                                    "offset": [s_off, e_off],
                                    "authors": authors, "year": year,
                                    "linked_refs": ([{"index": best["index"], "num": best["num"],
                                                      "uid": best["uid"]}] if best else []),
                                    "n_candidates": ncand, "confidence": conf,
                                })
                            continue
                        n0 = int(nums[0]) if nums else None
                        if n0 is None:
                            continue
                        if not _num_cap_ok(kind, n0, ridx.max_num):
                            continue   # 超允许上限（裸编号放宽见 _num_cap_ok）
                        year, authors = None, None
                        best, ncand = ridx.link_num(n0, p + 1)
                        if n_fn and kind != "superscript" and not best:
                            continue   # 同上: 脚注编号对不上文献表就不收
                        conf = "exact" if best else "unlinked"
                    out.append({
                        "page": p + 1, "uid": u["uid"], "kind": kind,
                        "sentence": sent, "raw": sent,
                        "citation_text": _clean_cite_text(sent[s0:e0]),
                        "offset": [s0, e0],
                        "authors": authors, "year": year,
                        "linked_refs": ([{"index": best["index"], "num": best["num"],
                                          "uid": best["uid"]}] if best else []),
                        "n_candidates": ncand, "confidence": conf,
                    })
        return out

    spans = _extract(False)
    if num_tail_ok:
        # 2026-12-02[T-20261202-JP-CITE-SPAN] 由「严格路径为空才跑扩展」改为**并集**：
        # 上标放宽后很多篇不再为空，若仍用替换逻辑，裸编号/文献N) 那批会整批消失
        # （实测 span 5428→2973）。并集按 (page,uid,offset) 去重，严格路径优先，
        # 因此老 span 一条不动，只增不减。
        seen = {(x["page"], x["uid"], tuple(x["offset"])) for x in spans}
        for x in _extract(True):
            k = (x["page"], x["uid"], tuple(x["offset"]))
            if k in seen:
                continue
            seen.add(k)
            spans.append(x)
        spans.sort(key=lambda x: (x["page"], x["offset"][0]))

    # 2026-12-03[T-20261203-JP-REFRESH] ② 无链接的 span 不得写进 citation_spans：
    # linked_refs 为空说明**没有任何对号目标**，写进来等于虚报召回（00857/00481 的文献串就是这么进来的）。
    # 但只剔「明显非引文」的强形态，散文式作者-年份（Bradford (1976)）保留，否则召回掉 9pp。
    _before = len(spans)
    spans = [s for s in spans if s.get("linked_refs") or not _unlinked_is_noise(s)]
    if _before != len(spans):
        print("== cspan %s == 剔除无链接非引文 span %d 条" % (doc, _before - len(spans)))
    # 2026-12-07[T-20261207-JP-CITE-REF-FRAGMENT] 参考文献残片 / 编辑流程日期：**不论有没有链接**
    # 一律剔除。gold 实证（00048/00054）：`4986 (2000)`、`JPSJ.71.162-173(2002)`、
    # `Received October 8, 2003`、`Accepted January 6, 2004` 都是文献表行或投稿日期，
    # 不是正文引文；旧逻辑只挡"无链接"的，带链接的那条（00054 的 Received）因此漏网。
    _before2 = len(spans)
    spans = [s for s in spans if not _is_ref_or_editorial(s)]
    if _before2 != len(spans):
        print("== cspan %s == 剔除文献残片/流程日期 span %d 条" % (doc, _before2 - len(spans)))
    meta["citation_spans"] = spans
    # 2026-12-02[T-20261202-JP-CITE-UNLINKED] 只对「有文本标记但没对号目标」的篇启用：
    # spans 为空（无文献表 / 文献表无编号 / 编号全被守卫挡掉）时才收未链接标记。
    # 2026-12-02[T-20261202-JP-CITE-UNLINKED] "无对号目标" 按**标记**判，不按篇判：
    #   · 无文献表的篇 → 全部标记都无目标；
    #   · 有文献表的篇 → 只收编号超出文献表最大号的标记（表内编号已经被 citation_spans
    #     对号吃掉，重复收等于自己跟自己重叠）。
    # 只按篇判（spans 为空才收）会让 48 篇无目标篇里的作者年份体（gold 的"编号"其实是年份）
    # 全部进分母，覆盖率反被拉低；按标记判既不重复又能吃到部分覆盖的篇。
    unlinked = []
    if not spans:
        unlinked = _unlinked_markers(blocks)
    else:
        # 有 spans 的篇：只收「这一条编号还没有任何 span 对上」的标记 —— 与 citation_spans
        # 不重叠（重叠就等于把同一处引文算两遍，两栏混算）。
        got = set()
        for sp in spans:
            for n in re.findall(r"\d+", sp.get("citation_text") or sp.get("raw") or ""):
                got.add(int(n))
        for x in _unlinked_markers(blocks):
            m = re.search(r"\d+", x.get("raw") or "")
            if not m:
                continue
            v = int(m.group(0))
            if v in got:
                continue
            if ridx.max_num and v > ridx.max_num:
                continue          # 超出文献表编号 = 多半是作者/图表序号，不收
            unlinked.append(x)
    if unlinked:
        meta["citation_markers_unlinked"] = unlinked
    else:
        meta.pop("citation_markers_unlinked", None)
    meta["generated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    io.open(meta_fp, "w", encoding="utf-8").write(json.dumps(meta, ensure_ascii=False, indent=1))
    cval = {
        "entry_count": len(spans),
        "num_mode": {"on": numeric_on, "n_num": n_num, "n_sup": n_sup, "n_fn": n_fn,
                     "ambiguous": ambiguous, "sup_on": sup_on, "num_on": num_on,
                     # 2026-12-01[JP-CITE-BLOCK] 文献表最大编号: 闸门开了却没 span 时,
                     # 这是唯一能区分「候选被过滤」与「对号无目标」的数字(0 = 文献表无编号)
                     "max_num": ridx.max_num},
        "kind_dist": dict(collections.Counter(s["kind"] for s in spans)),
        "conf_dist": dict(collections.Counter(s["confidence"] for s in spans)),
        "cross_page_blocks": sum(1 for b in blocks
                                 if (b[1].get("cross_page") or {}).get("spans")),
        "unlinked_markers": len(unlinked),
    }
    audit = load_audit(doc_dir)
    audit["cspan"] = cval
    save_audit(doc_dir, audit)
    print("== cspan %s == 引文句=%d 数字式=%s 置信=%s" % (
        doc, len(spans),
        ("开" if numeric_on else ("开(单独闸门)" if (sup_on or num_on) else
                                  "关(方%d/上%d/脚%d)" % (n_num, n_sup, n_fn))),
        dict(collections.Counter(s["confidence"] for s in spans))))
    return meta


# —— 冻结自检(python -m metapy.cspan) ——
def _selftest():
    refs = [
        {"num": 1, "uid": "uA", "page": 30, "authors_raw": u"김교헌", "year": "2000",
         "authors": [u"김교헌"], "title": u"T1"},
        {"num": 2, "uid": "uB", "page": 30, "authors_raw": u"전현숙·손정락", "year": "2011",
         "authors": [u"전현숙", u"손정락"], "title": u"T2"},
        {"num": 1, "uid": "uC", "page": 36, "authors_raw": u"유재춘", "year": "1999",
         "authors": [u"유재춘"], "title": u"T3"},
    ]
    ridx = _RefIndex(refs)
    n_ok = 0
    # 1) 切句: 小数/缩写不切, 句末切
    ss = _sentences(u"결과는 3.5배였다. Kim et al. argued that stress. 다음 단계를 본다")
    ok1 = len(ss) == 3 and u"3.5" in ss[0] and u"et al. argued" in ss[1]
    # 2) 叙述式: 紧贴(년) 命中; 过远名字不命中为 parenthetical 或漏
    m = NARR.search(u"김교헌(2000)은 주장했다")
    ok2 = bool(m) and m.group(1) == u"김교헌"
    # 3) 括注式: 双要素过; 只年份出局
    ok3 = _paren_cite(u"김교헌, 2000") == (u"김교헌", u"2000") and _paren_cite(u"2015 개정교육과정") is None
    # 4) 对号: exact + 1632041 型重复 num 页距消歧
    best, nc, ma, my = ridx.link_ay(u"김교헌", "2000", 29)
    ok4 = best["uid"] == "uA" and ma and my
    best2, nc2 = ridx.link_num(1, 36)
    ok5 = best2["uid"] == "uC" and nc2 == 2   # num=1 两条, 按页距取 36 页的 uC
    # 6) 数字式严格形态: 纯数字过, 列表/紧贴违规不过
    ok6 = bool(NUM_STRICT.search(u"결과[12]로")) and not NUM_STRICT.search(u"[12, 15]") \
        and not NUM_STRICT.search(u"[[12]]")
    # 7) 名字碎片: '는' 之类不成立
    ok7 = not _narr_name_ok(u"는") and _narr_name_ok(u"김교헌")
    hard_refs = [
        {"uid": "uM", "num": 1, "page": 12, "authors_raw": "McCarty et al.",
         "authors": ["McCarty"], "year": "1998"},
        {"uid": "uC", "num": 2, "page": 12, "authors_raw": "Childs et al.",
         "authors": ["Childs"], "year": "1982"},
        {"uid": "uL", "num": 3, "page": 12, "authors_raw": "Lazaroff et al.",
         "authors": ["Lazaroff"], "year": "1982"},
        {"uid": "uB", "num": 4, "page": 12, "authors_raw": "Bigham et al.",
         "authors": ["Bigham"], "year": "1990"},
    ]
    hard = _RefIndex(hard_refs)
    # 8) 叙述式反向定位: 原 NARR 在此形态只抓 al.，词典恢复完整作者段和起点
    text8 = "McCarty et al. (1998)은 주장했다"
    m8 = NARR.search(text8)
    ok8 = _narrative_reverse(text8, m8, hard) == (0, "McCarty et al.")
    # 9) 多引括注: 三个独立原文 span，各自对号，不再首作者配末年份
    text9 = "(Childs et al., 1982; Lazaroff et al., 1982; Bigham *et al.*, 1990)"
    hits9 = _paren_hits(text9)
    linked9 = []
    for a, b, kind, got in hits9:
        author, year = got
        best9, _, _, _ = hard.link_ay(author, year, 1)
        linked9.append((text9[a:b], best9["uid"] if best9 else None))
    ok9 = len(hits9) == 3 and linked9 == [
        ("Childs et al., 1982", "uC"), ("Lazaroff et al., 1982", "uL"),
        ("Bigham *et al.*, 1990", "uB")]
    suffix_refs = [
        {"uid": "uNA", "authors_raw": "Nordstrom", "authors": ["Nordstrom"], "year": "1982a"},
        {"uid": "uNB", "authors_raw": "Nordstrom", "authors": ["Nordstrom"], "year": "1982b"},
    ]
    best10, _, _, _ = _RefIndex(suffix_refs).link_ay("Nordstrom", "1982b", 1)
    ok10 = best10["uid"] == "uNB"
    fuzzy_refs = [{"uid": "uF", "num": 14, "page": 13,
                   "authors_raw": "Filipek, L. H., Nordstrom, D. K. and Ficklin, W. H",
                   "authors": ["Filipek L. H", "Nordstrom D. K", "Ficklin W. H"],
                   "year": "1987"}]
    fuzzy = _RefIndex(fuzzy_refs)
    text11 = "Fillipek et al. (1987)은 보고했다"
    reverse11 = _narrative_reverse(text11, NARR.search(text11), fuzzy)
    best11, _, ma11, my11 = fuzzy.link_ay("Fillipek et al.", "1987", 12)
    ok11 = (reverse11 == (0, "Fillipek et al.") and best11["uid"] == "uF"
            and ma11 and my11 and not _author_matches("Kim", fuzzy.rows[0]))
    # 12) 上标数字引文: 单数字/多数字/LaTeX 形态命中; 科学计数法 10^{3} 排除
    sup1 = SUP_STRICT.search(u"報告されている  ^{7)} 。")
    sup2 = SUP_STRICT.search(u"る$^{1,2)}$。")
    sup3 = SUP_STRICT.search(u"いる $ ^{3} $。")
    ok12 = (bool(sup1) and sup1.group(1) == "7"
            and bool(sup2) and sup2.group(1) == "1,2"
            and bool(sup3) and sup3.group(1) == "3"
            and not SUP_STRICT.search(u"10^{3} の細胞"))
    # 13) 日文全角括注: （著者，年）成立, 全角逗号分隔
    hits13 = _paren_hits(u"と報告されている（尾崎ほか，2000）。")
    ok13 = len(hits13) == 1 and hits13[0][3] == (u"尾崎ほか", "2000")
    # 14) 半角括号 + 日文顿号 + 顶层分号: 拆成两篇独立单元
    hits14 = _paren_hits(u"(尾崎ほか、2000; 西岡ほか、2001)")
    ok14 = [h[3] for h in hits14] == [(u"尾崎ほか", "2000"), (u"西岡ほか", "2001")]
    # 15) 无逗号括注 + 全角叙述式: 从年份段剥离年份取作者
    m15 = NARR.search(u"山田（2018）")
    ok15 = (_paren_cite(u"山田 2018") == (u"山田", "2018")
            and bool(m15) and m15.group(1) == u"山田")
    # 16) 多作者中点: 作者内 ・ 左侧无年份, 不拆单元
    hits16 = _paren_hits(u"（木村・田中，2013）")
    ok16 = len(hits16) == 1 and hits16[0][3] == (u"木村・田中", "2013")
    # 17) 同年 a/b: 全角括注保留下标并对到 1966b
    ja_refs = [
        {"uid": "uT1", "num": 1, "page": 5, "authors_raw": u"田井昭子，",
         "authors": [u"田井昭子"], "year": "1966a"},
        {"uid": "uT2", "num": 2, "page": 5, "authors_raw": u"田井昭子，",
         "authors": [u"田井昭子"], "year": "1966b"},
    ]
    jridx = _RefIndex(ja_refs)
    hits17 = _paren_hits(u"（田井，1966b）")
    best17, _, ma17, my17 = (jridx.link_ay(hits17[0][3][0], hits17[0][3][1], 5)
                             if hits17 else (None, 0, False, False))
    ok17 = (len(hits17) == 1 and best17 is not None and best17["uid"] == "uT2" and my17)
    # 18) 无回链: 括注仍成立, 但 link_ay 无候选(不误配到同年其他文献)
    hits18 = _paren_hits(u"（存在しない，1999）")
    best18, nc18 = (jridx.link_ay(hits18[0][3][0], hits18[0][3][1], 5)[:2]
                    if hits18 else (None, 0))
    ok18 = len(hits18) == 1 and best18 is None and nc18 == 0
    oks = (ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10, ok11, ok12,
           ok13, ok14, ok15, ok16, ok17, ok18)

    for i, ok in enumerate(oks, 1):
        if ok:
            n_ok += 1
        else:
            print("FAIL [cspan case %d]" % i)
    print("cspan selftest: %d/%d PASS" % (n_ok, len(oks)))
    return n_ok == len(oks)

if __name__ == "__main__":
    raise SystemExit(0 if _selftest() else 1)
