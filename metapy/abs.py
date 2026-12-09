# -*- coding: utf-8 -*-
import os, re, io, json, datetime
import regress
from .common import *


# 作者行信号(英题下 front-matter 里需跳过的行): 罗马拼音锚「名 (Roman)」或上标 marker '^{*}'
# (2026-11-12 T-20261112-WB-EN-ABS) 括号分支精确化为「罗马拼音姓名锚」: 括号内须含空格分隔的
# ≥2 个纯字母词(如 '(Toshihiro KOGURE)'/'(KOGURE Toshihiro)'), 排除缩写 '(SEM)'/'(FIM)'/
# '(ADL)' 单一全大写词——旧式 '[（(][A-Za-z .\-']+[)）]' 会误匹配缩写括号, 使英文摘要首句
# 'Basis, conditions... (SEM) are described' 被判作者行而跳过(52_230725 实证)。
_AUTHOR_ROW = re.compile(
    r"[（(][A-Za-z][A-Za-z .\-']*\s+[A-Za-z][A-Za-z .\-']+[)）]"
    r"|\^\{[\*\d,，]+\}|\*\s*\{[^}]*\}|<sup>")


def _is_en_abstract_start(s, u):
    """英题下无 Abstract 头的英文摘要开头判定(2026-11-11 扩展日文, 52_230302 实证):
    纯英文长句(≥40 折叠字符, 拉丁为主)、非作者行(无罗马锚/上标)、非关键词/标题/节头行、
    非机构行, 且块为 Text 型(非 Footnote/Section-header)。用于摘要不以 This study/In this 引导的形态。"""
    s = (s or "").strip()
    if not s or u["type"] != "Text":
        return False
    if KW_LINE.match(s) or ABS_HEAD_EN.match(s) or regress.REF_HEAD.search(s):
        return False
    if _AUTHOR_ROW.search(s):
        return False
    # (2026-11-26) 机构地址行不是摘要开头: 日本地址既没有机构强词也没有句末标点,
    # 旧判据放行 → abstract_en 前两行是地址(00256: '4002 Narita-cho, Oarai-machi…')。
    if is_address_line(s) or is_contact_line(s):
        return False
    # (2026-11-26) 英文作者行也不是摘要开头(与 front 的 title_en 守卫同一判据)。
    if looks_like_author_line(s):
        return False
    # (2026-11-12 T-20261112-WB-META2) 机构行不能当摘要开头: 'Asahi TelePathology Center,
    # Asahi General Hospital' / 'Division of Pathology, Department of Oral Diagnostic
    # Sciences...' 是机构/作者行(42_103/42_185/42_93 实证), 含强机构词即排除。
    # (2026-11-12 T-20261112-WB-EN-ABS) 但机构行是名词短语(无句末标点), 摘要正文是完整句子
    # (以 .!? 结尾)——摘要正文提及 'Hospital'/'hospitals'/'clinics' 时(42_103 英文摘要实证)
    # 也会命中 EN_AFFIL_STRONG, 故只排除「无句末标点」的机构词行, 含句号的英文长句不误判。
    if EN_AFFIL_STRONG.search(s) and not re.search(r"[.!?]\s*$", s):
        return False
    if _hangul_ratio(s) > 0.2 or _japanese_ratio(s) > 0.15:
        return False   # 非英文(含韩/日文)不出
    return len(_fold(s)) >= 40 and bool(re.search(r"[A-Za-z]{4,}", s))


def _en_language_guard(txt):
    """英文摘要语言闸门(2026-11-13 T-20261113-WB-FRONT-QUALITY): 逐行扫, 首行出现假名
    (≥2 个假名或日文比例>0.08)即截断——英文摘要后接日文正文/栏内续行时(2025_1 实证:
    英文摘要块下方 'して東側が相対的に隆起する…')不留半句日文, 也不回退保留半句英文。
    正常英文摘要无假名, 不会被截断。"""
    keep = []
    for ln in (txt or "").split("\n"):
        if len(re.findall(u"[ぁ-ゖァ-ヶ]", ln)) >= 2 or _japanese_ratio(ln) > 0.08:
            break
        keep.append(ln)
    return "\n".join(keep).strip()


def _collect_abstract(pdata, pages, head_u, max_pages=3, skip_fold=None, stop_on_ja=False,
                      skip_head_n=0):
    """从头块之下收集摘要正文(跨页续接, 遇 Keywords 行/新节头/文献区 即止)。
    跨栏块按行取: 若块首在头上方, 只取 ABSTRACT_START 之后的行(13625974 作者行同块形态)。
    skip_fold: 折叠全等的节头视为英文题名的尾页复写(1892171/1632041 形态), 跳过不停。
    stop_on_ja: 英文摘要专用——遇日文行即止(英摘要块下常粘日文正文, 2025_1/42_103 实证)。"""
    out_lines = []
    uids = []
    start_p = head_u["page"] - 1
    H = pdata[start_p]["h"]
    limit_bottom = head_u["box"][3] + 0.62 * H
    for p in range(start_p, min(len(pages), start_p + max_pages)):
        j = pdata[p]
        for u in j["unified"]:
            if u.get("cross_page", {}).get("role") == "head":
                continue
            if u["type"] in ("Page-header", "Page-footer", "Page-number", "Footnote"):
                continue
            if u["type"] == "Section-header" and u["uid"] != head_u["uid"] \
                    and u["box"][1] >= head_u["box"][3] - 2 \
                    and not (skip_fold and _fold((u["main_text"] or "").split("\n")[0]) == skip_fold):
                # 尾页和文要旨的头下面常复写一次题名(日文题名或英文题名, 01568 实证):
                # 还没收到任何正文行时, 允许跳过有限个节头(视为题名复写), 不当作终止界。
                if skip_head_n > 0 and not out_lines:
                    skip_head_n -= 1
                    continue
                return "\n".join(out_lines).strip(), uids   # 区内新节头=界(先判停, 其行不入摘要)
            # (2026-11-12 T-20261112-WB-EN-ABS) 文献区头终止须限定在摘要头下方: 尾页「参考文献」
            # 常位于 Abstract 头之上(40_10569 u6_3 在 u6_5 Abstract 上方), 旧判断无位置条件,
            # 会把 head 上方的参考文献头误当摘要终止界, 导致 head 下方摘要正文(作者块内
            # 'Background and purpose: …')漏收、abstract_en 落空。
            if u["type"] == "Section-header" and regress.REF_HEAD.search(u["main_text"] or "") \
                    and u["box"][1] >= head_u["box"][3] - 2:
                return "\n".join(out_lines).strip(), uids
            y1, y3 = u["box"][1], u["box"][3]
            lines = (u["main_text"] or "").split("\n")
            take = []
            if p == start_p and y1 < head_u["box"][3] - 2 and y3 > head_u["box"][3]:
                started = False
                for ln in lines:
                    if ABSTRACT_START.match(ln.strip()):
                        started = True
                    if started:
                        take.append(ln)
            elif y1 >= head_u["box"][3] - 2 or p > start_p:
                if p == start_p and y1 >= limit_bottom:
                    continue
                take = list(lines)
            stop = False
            for ln in take:
                s = ln.strip()
                if not s:
                    continue
                if re.match(r"(?i)^abstract\s*[:：]", s):
                    s = re.split(r"[:：]", s, maxsplit=1)[1].strip()   # 'Abstract: …' 标签剥离
                    if not s:
                        continue
                if skip_fold and _fold(s) == skip_fold:
                    continue   # 块内首行的题名复写
                if re.match(r"^-\s*[A-Z][A-Za-z .\-']{3,40}\s*-$", s):
                    continue   # 尾页罗马拼音作者行(如 '- Yoo Jae Choon -')
                if len(s) < 70 and re.match(r"^[A-Z]", s):
                    _parts = re.split(r"\s*·\s*|\s*,\s*|\s+and\s+", s)
                    if len(_parts) >= 2 and all(re.match(r"^[A-Z][A-Za-z .\-']+$", p.strip())
                                                for p in _parts if p.strip()):
                        continue   # 罗马化作者行('Kim, Jin-Kyoung · Cho, Young-Il')
                # (2026-11-12 T-20261112-WB-META2) 跳过含 LaTeX 上标的英文作者行
                # ('Sayaka Ito, M.D., $ ^{1)} $ Shigeharu Fukao, M.D., ...', 43_10814 尾页
                # 英文摘要实证): 上标是作者-机构关联信号, 摘要正文不含上标。
                if SUP_LATEX.search(s) and _hangul_ratio(s) < 0.2 and _japanese_ratio(s) < 0.1:
                    continue
                # (2026-11-26) 编号节头行('1. Introduction' / '2.1 Materials')即摘要区结束:
                # 双栏页摘要块下方紧跟的正文块常是 Text 型(非 Section-header), 旧判据只看
                # Section-header, 00170_arfe 的 abstract_en 因此吞掉整篇正文(9459 字)。
                if re.match(r"^\d{1,2}(?:\.\d{1,2})*\.?\s+[A-Z][A-Za-z]", s):
                    stop = True
                    break
                if KW_LINE.match(s):
                    stop = True
                    break
                if re.match(r"(?i)^abstract$", s):
                    stop = True   # 独行 Abstract 小标签(13625974 尾)
                    break
                if re.match(r"^\s*(참고\s*문헌|인용\s*문헌|参考文献|References|REFERENCES|Bibliography|参\s*考\s*文\s*献|引\s*用\s*文\s*献)\s*$",
                            s, re.I):
                    stop = True   # 文献区头(行级全等; 摘要内 '선행문헌' 类词不误触; 2026-11-11 增日文)
                    break
                if stop_on_ja and (len(re.findall(u"[ぁ-ゖァ-ヶ]", s)) >= 2
                                   or _japanese_ratio(s) > 0.08):
                    stop = True
                    break   # 英文摘要遇日文行即止(不留半句日文, 2025_1 实证)
                out_lines.append(s)
            if take and u["uid"] not in uids:
                uids.append(u["uid"])
            if stop:
                return "\n".join(out_lines).strip(), uids
    return "\n".join(out_lines).strip(), uids

_JP_ABS_STRUCT = re.compile(
    u"[【〔\\[\\s]*(?:目的|背景|方法|対象と方法|結果|結果と考察|結論|まとめ)\\s*[】〕\\]]")
_ABS_STRUCT_OK = os.environ.get("KCI_ABS_STRUCT") != "0"


def _collect_jp_struct(pdata, blk, li, offset):
    """结构词式日文摘要「【目的】…【方法】…」收集：从块内 offset 起切到 Keywords/节头止。

    2026-12-07[T-20261207-JP-ABS-STRUCT] 无摘要头但块内有【目的】/【背景】/【方法】/【結果】/【結論】
    结构词时，这些标签本身就是摘要的正证据（WB ABS-25-LOCATE：25 篇无头里 10 篇是这种形态）。
    """
    lines = []
    uids = [blk["uid"]]
    text = blk["main_text"] or ""
    rows = text.split("\n")
    first = rows[li][offset:] if li < len(rows) else ""
    if first.strip():
        lines.append(first.strip())
    for ln in rows[li + 1:]:
        s = ln.strip()
        if not s:
            continue
        if KW_LINE.match(s) or JP_ABS_INLINE.match(s):
            break
        if s.startswith("<table") or s.startswith("<"):
            break
        lines.append(s)
    return " ".join(lines).strip() or None, uids


def _collect_jp_inline(pdata, pages, blk, li):
    """日文内联摘要头「要旨：…」收集(2026-11-12 T-20261112-WB-ABS): 从定位到的
    「要旨：」行起收集摘要正文, 至 Keywords/新节头/文献区/跨页续接外止。返回 (txt, uids)。

    与 _collect_abstract 的差异: 内联头可出现在块内非首行(43_10814 作者行后空行接「要旨：…」),
    也可能带「【目的】/【方法】/【結果】/【結論】」结构词(40_10569/43_10814 实证)。值来自原文切片。
    """
    lines = []
    uids = [blk["uid"]]
    # 头行本身: 「要旨：【目的】…」→ 取冒号后内容(含【目的】标签, 不剥离)
    first = (blk["main_text"] or "").split("\n")[li]
    first_rest = re.split(r"[:：]", first, maxsplit=1)
    if len(first_rest) > 1 and first_rest[1].strip():
        lines.append(first_rest[1].strip())
    else:
        # 2026-12-07[T-20261207-JP-ABS-BRACKET] 无冒号形态「【要旨】原発性…」：
        # 剥掉头部标记后整行即摘要正文（00109 实证）。
        _stripped = JP_ABS_INLINE.sub("", first).strip()
        if _stripped:
            lines.append(_stripped)
    # 同块后续行: 至 Keywords/另一个摘要头/HTML 表格标签 止
    for ln in (blk["main_text"] or "").split("\n")[li + 1:]:
        s = ln.strip()
        if not s:
            continue
        if KW_LINE.match(s) or JP_ABS_INLINE.match(s):
            break
        if s.startswith("<table") or s.startswith("<"):
            break   # 表格 HTML 标签(OCR 把图表并入摘要块, 40_10569/42_93 实证), 不属摘要正文
        lines.append(s)
    # 日文「要旨」摘要恒在首页完整块内结束(结构词【結論】即末), 不做跨页续接——
    # 跨页会把正文/表格卷进来(43_10814/40_10569 实证)。
    return "\n".join(x for x in lines if x).strip(), uids


# ---------------------------------------------------------------------------
# 2026-12-02[T-20261202-JP-ABS-PRECISION] 摘要「位置取证」闸门（路线 A：精度优先）
#
# 背景：295 篇冻结 gold 里 53 个 FP，绝大多数是「正文首段」被当摘要——无标签、无节头，
# 提取器只要见到标题下方的第一段日文长文就收。路线 A 的口径是：**没有结构证据就不写**，
# 宁可留空并记 abstract_missing，也不就近抓正文/参考文献/图注。
#
# 判据按强弱（任一命中即否决；标签与关键词行是正证据，先放行）：
#   G1 超长     —— >4000 字不是摘要（01588 实证 8630 字，整段正文）
#   G2 记事/文献 —— 书评·会告·議事·抄録集·投稿案内 等公文句式，或文献条目起头（00845 实证）
#   G3 段中     —— 块紧贴**章节标题**之上（≤300px）且无摘要标签：这段属于那一节（00034 实证：
#                  被当成摘要的段落其实在「2.1 各軸の動作」下面）
#   G4 段中起句 —— 以助词开头（を/に/が/は/で/と/へ/も/の/や/ば），是上一句的续写，
#                  不是段首（01048「摘されているが」/02025「荷駆動部から」实证）
#
# 例外：摘要标签（要旨/概要/抄録/梗概/Abstract/SUMMARY）本身是正证据，命中即放行；
#       「講演番号」(22aTQ-3) 与学会名行不是章节标题，不计入 G3。
# ---------------------------------------------------------------------------
_ABS_TOO_LONG = 4000
_ABS_BOILER = re.compile(
    u"^(?:On behalf of|All correspondence|INFORMATION|Erratum|Corrigendum|Notice about|"
    u"New Books|Books Received|本号の|編集後記|訂正)", re.I)
_ABS_NOTE_FORM = re.compile(
    u"書評|新刊|会告|お知らせ|議事|総会|募集|公募|受賞|挨拶|抄録集|大会案内|学会賞|"
    u"研究奨励|シンポジウムのご案内|編集後記|追悼|文献紹介")
_ABS_REF_LIKE = re.compile(
    u"^(?:[A-Z][A-Za-z\\-']+,\\s*[A-Z]\\.|\\[\\d+\\]|\\d+\\.\\s*[A-Z][a-z]+,\\s*[A-Z]|"
    u"[A-Z][a-z]+\\s+et\\s+al\\.)|et\\s+al\\.,\\s*(?:19|20)\\d\\d")
_ABS_PARTICLE = re.compile(u"^[をにがはでとへものやば]")
# 目次行(「……著者…… 123」型) 与 公告/规程页(応募規程・執筆要領・入会案内) —— 都不是摘要
_ABS_TOC_FORM = re.compile(u"[…‥]{2,}|^「[^」]{4,}」|[\\.\u3002]\\s*\\d{1,4}\\s*[-–]\\s*\\d{1,4}\\s*$")
_ABS_FORM_NOTICE = re.compile(u"応募規程|執筆要領|投稿規程|投稿規定|入会|年会費|賛助会員|編集後記|"
                              u"事務局|お知らせ|ご案内|募集要項")
_ABS_TALK_NO = re.compile(u"^\\d{1,2}[a-zA-Z]{1,3}\\d?\\s*[-–—]\\s*\\d|^[A-Z]\\d{1,2}[-–]")
_ABS_SOCIETY = re.compile(u"学会$|協会$|The .*Society|Japan Society")
_ABS_DOC_TAG = re.compile(u"^(?:論\\s*文|報\\s*文|研\\s*究|記\\s*事|総\\s*説|展\\s*望|資\\s*料|抄\\s*録|"
                          u"Article|Paper|Review|Report|ORIGINAL|Original|Article type)")
_ABS_HEAD_MAX_GAP = 300.0    # 块顶与上一节头底边的最大距离(px)
# 【目的】【背景】这类是摘要内部结构标签，不算「节内标签」；其余【…】起头的段落是章节内容
_ABS_STRUCT_TAG = re.compile(u"^【[^】]{0,20}?(?:目\\s*的|背\\s*景|方\\s*法|対\\s*象|結\\s*果|考\\s*察|"
                             u"結\\s*論|は\\s*じ\\s*め|緒\\s*言|概\\s*要|要\\s*旨|抄\\s*録|ま\\s*と\\s*め)")
_ABS_SECTION_TAG = re.compile(u"^【[^】]{1,10}】")
# 文末节头（用于「段中但下方有正文节头」的豁免）
_ABS_BODY_HEAD = re.compile(
    u"^(?:[1１ⅠⅡⅢⅣⅤIVX]+[\\.．、\\s]|は\\s*じ\\s*め\\s*に|緒\\s*言|序\\s*論|背\\s*景|目\\s*的|"
    u"方\\s*法|結\\s*果|考\\s*察|結\\s*論|ま\\s*と\\s*め|INTRODUCTION|Introduction|BACKGROUND|"
    u"METHODS?|RESULTS?|CONCLUSIONS?)")


def _abs_label_line(s):
    """摘要标签行（含「要旨：」这种带冒号的写法）。"""
    t = re.sub(u"[:：\\s]+$", "", (s or "").strip())
    return bool(JP_ABS_HEAD.match(t) or ABS_HEAD_EN.match(t) or JP_ABS_INLINE.match(s or ""))


def abstract_gate(j0, y, value, title_text=None, label=False, title_en_text=None):
    """摘要候选块的结构闸门。返回 (ok, reason)。

    j0: 首页 unified JSON; y: 候选块顶边; value: 候选文本; title_text: 题名(用于排除标题块)。
    label=True 表示该块上方已有摘要标签 → 直接放行（标签是正证据）。
    """
    v = (value or "").strip()
    if not v:
        return False, "空文本"
    if len(v) > _ABS_TOO_LONG:
        return False, "超长(%d 字 >%d)" % (len(v), _ABS_TOO_LONG)
    head = v[:60]
    if _ABS_BOILER.match(head) or _ABS_NOTE_FORM.search(head) or _ABS_REF_LIKE.match(v.lstrip()[:60]):
        return False, "记事/文献表形态"
    # (2026-12-09 T-20261209-ABS-VALUE) 无标签回填的质量闸: 目次行/文献条目/公告规程/LaTeX 碎片
    # 都会被「块内首个日文长行」误当摘要(03283 目次、03285 文献、03238 応募規程、01702 公式实证)。
    if _ABS_TOC_FORM.search(head) or _ABS_FORM_NOTICE.search(head):
        return False, "目次/公告形态"
    if v.count("$") >= 4 and len(re.findall(r"\\\\[a-zA-Z]+", v)) >= 3:
        return False, "公式碎片"
    if not label and len(v) < 60 and not re.search(u"[。．.!?]", v):
        return False, "无句末(不足一句)"
    # (2026-12-02) 「以助词起句」这条已撤: 日文平假名词首与助词不可机械区分
    # ("がんは特有の代謝…" 被当成 "が" 起句, 9_1 真摘要被误清), 只保留下面更强的证据。
    if not label and _ABS_SECTION_TAG.match(v) and not _ABS_STRUCT_TAG.match(v):
        return False, "节内标签起头(%s)" % v[:8]
    if label:
        return True, "摘要标签"
    # G3: 紧贴章节标题之上且无标签
    blocks = sorted([b for b in j0.get("unified") or [] if (b.get("main_text") or "").strip()],
                    key=lambda b: (b["box"][1], b["box"][0]))
    # 先单独扫一遍标签行：标签可能是 Text 块（"要旨" 常与正文同块），
    # 混在下面「只看 Section-header」的循环里会漏判，把有标签的摘要误清（回刷实测 717 篇）。
    for b in blocks:
        if b["box"][1] >= y - 2:
            continue
        for ln in (b.get("main_text") or "").split("\n"):
            if _abs_label_line(ln.strip()):
                return True, "摘要标签(上方)"
    tfold = re.sub(u"[\\s\u3000]", "", str(title_text or "")).lower()
    tefold = re.sub(u"[\\s\u3000]", "", str(title_en_text or "")).lower()
    # (2026-12-09 T-20261209-ABS-VALUE) 距离外的正文节头也算证据: 双栏/跨页合并后, 摘要候选可能
    # 落在「はじめに」下方很远的地方(09084 'っているが、縦のストライプ…'、04889 '向が順次…' 实证)。
    # 上方(任意距离)已有正文节头、且下方没有第二处正文节头 → 属正文, 不是摘要。
    for b in blocks:
        if b["box"][1] >= y - 2 or b.get("type") != "Section-header":
            continue
        ot = (b.get("main_text") or "").split("\n")[0].strip()
        if not ot or len(ot) >= 40 or not _ABS_BODY_HEAD.match(ot) \
                or _ABS_DOC_TAG.match(ot) or _ABS_TALK_NO.match(ot) or _ABS_SOCIETY.search(ot):
            continue
        f = re.sub(u"[\\s\u3000]", "", ot).lower()
        if tfold and len(tfold) >= 6 and (f[:10] in tfold or tfold[:10] in f):
            continue
        if tefold and len(tefold) >= 6 and (f[:10] in tefold or tefold[:10] in f):
            continue
        below_body = any(o["box"][1] > y + 2 and o.get("type") == "Section-header"
                         and _ABS_BODY_HEAD.match((o.get("main_text") or "").strip())
                         and len((o.get("main_text") or "").strip()) < 40
                         and not _ABS_DOC_TAG.match((o.get("main_text") or "").strip())
                         for o in blocks)
        if not below_body:
            return False, "段中(上方有正文节头「%s」)" % ot[:16]
    for b in blocks:
        if b["box"][1] >= y - 2:
            continue
        first = (b["main_text"] or "").split("\n")[0].strip()
        if not first or b.get("type") != "Section-header":
            continue
        if _abs_label_line(first):
            return True, "摘要标签(上方)"
        if _ABS_TALK_NO.match(first) or _ABS_SOCIETY.search(first) or len(first) < 3:
            continue
        f = re.sub(u"[\\s\u3000]", "", first).lower()
        if tfold and len(tfold) >= 6 and (f[:10] in tfold or tfold[:10] in f):
            continue
        # 英文题名块也不是章节标题(00619 实证: "Japan Water Agency's Last 20-year…" 压在摘要上方)
        if tefold and len(tefold) >= 6 and (f[:10] in tefold or tefold[:10] in f):
            continue
        if _ABS_DOC_TAG.match(first):
            continue
        if y - b["box"][3] <= _ABS_HEAD_MAX_GAP:
            # 上面紧贴的就是**正文节头**（I. はじめに / 1. 緒言 …）→ 铁定是正文，不给豁免
            # （00619 实证：豁免会让「I. はじめに」下面的段落又被当摘要）
            if _ABS_BODY_HEAD.match(first):
                return False, "段中(紧贴正文节头「%s」之上)" % first[:16]
            # 但若这块**下方**还有正文节头，说明它仍在「摘要位」（节头只是版面栏目名/特集名），
            # 不算段中（实测：加这条豁免后 TP 93→112，只多留 2 个 FP）。
            for o in blocks:
                if o["box"][1] <= y + 2 or o.get("type") != "Section-header":
                    continue
                ot = (o.get("main_text") or "").strip()
                if _ABS_BODY_HEAD.match(ot) and not _ABS_DOC_TAG.match(ot) and len(ot) < 40:
                    return True, "段中但下方有正文节头"
            return False, "段中(紧贴节头「%s」之上)" % first[:16]
    return True, "无否决证据"


def _collect_jp_headingless(pdata, pages, title_block, rejects=None, doc_dir=None):
    """日文无头摘要(2026-11-12 T-20261112-WB-ABS): 无独立「要旨」头、无内联「要旨：」时,
    在标题/作者/机构区之后取首页首个「日文正文长段」作为摘要(5_55 序言式摘要形态)。

    判定信号: 块为 Text 型、日文比例高、折叠长度达标、位于标题块下方、且未到 Keywords/正文节头。
    返回 (txt, uids, head_u)。无法判定返回 (None, [], None)。值来自原文切片, 不改写。

    2026-12-02[T-20261202-JP-ABS-PRECISION] **精度优先闸门**: 无标签 ≠ 摘要。候选块还要过
    `abstract_gate()` —— 紧贴章节标题之上(段中)、以助词起句(段中起句)、记事/文献表/超长形态
    一律否决, 继续找下一块; 全部否决则返回空(由调用方写 `abstract_missing`)。
    """
    j0 = pdata[0]
    H = j0["h"]
    W = j0["w"]
    title_bottom = title_block["box"][3] if title_block is not None else 0.0
    # 下界: 首页 Keywords 行 / 英文摘要头 的位置。摘要恒在 Keywords 之前;
    # 若首页已有英文摘要头(ABS_HEAD_EN)或 Keywords, 则该文为英文摘要文献, 无头日文摘要
    # 候选块必须位于 keywords_y 上方(52_230725 实证: 英文摘要+Keywords 之后才是日文正文, 不应误判)。
    kw_y = None
    en_abs_y = None
    for u in sorted(j0["unified"], key=lambda x: x["box"][1]):
        t = (u["main_text"] or "").strip()
        if u["type"] == "Section-header" and ABS_HEAD_EN.match(t):
            if en_abs_y is None:
                en_abs_y = u["box"][1]
        for ln in (u["main_text"] or "").split("\n"):
            if KW_LINE.match(ln.strip()):
                if kw_y is None or u["box"][1] < kw_y:
                    kw_y = u["box"][1]
    # (2026-12-09 T-20261209-ABS-VALUE) 旧逻辑「首页有英文 Abstract 头即放弃日文无头摘要」把双语文献
    # 的 abstract 直接留空 —— 42 篇摘要值错里 16 篇属于此类。日文期刊的和文要旨恒在英文 Abstract
    # **之上**(00028/00109/01096 实证)，故改为几何上界: 候选块顶边必须高于英文摘要头/Keywords 行。
    lim_y = en_abs_y if en_abs_y is not None else kw_y
    # 首页正文流块候选(按 y 升序): Text 型, 位于标题区下方、上界(英文摘要头/Keywords)上方
    cands = []
    for u in sorted(j0["unified"], key=lambda x: x["box"][1]):
        if u.get("cross_page", {}).get("role"):
            continue
        if u["type"] != "Text":
            continue
        if u["box"][1] < title_bottom - 4:
            continue
        if lim_y is not None and u["box"][1] >= lim_y:
            continue
        cands.append(u)
    # 逐块找首个「日文长段」: 块首常是作者行/机构行/邮箱行(与摘要同块, 00028/01433 实证),
    # 旧逻辑见块首是作者行就整块跳过 → 摘要漏收。改为**逐行**跳到首个日文正文长行。
    #
    # (2026-12-09 T-20261209-ABS-VALUE) 但「块内某行是日文长行」不等于摘要: 没有标签时, 双栏
    # 合并后的块常以正文半句开头(00166 'が行われた。その結果…'、00790 'い電子制御系…'、
    # 00821 '以降12月にかけて…' 实证)。故要求**结构起点**: 该行是块首, 或其上方各行全是
    # 署名/机构/邮箱/上标 marker 这类 front-matter 行; 且该行不以助词/活用尾起句。
    def _front_line(s, first=False):
        if not s:
            return False
        if _AUTHOR_ROW.search(s) or SUP_LATEX.search(s) or re.match(r"^\$\s*\^", s) \
                or MARKER_LINE.match(s):
            return True
        if is_address_line(s) or is_contact_line(s):
            return True
        if looks_like_author_line(s):
            return True
        if KW_LINE.match(s) or JP_KW_HEAD.match(s) or JP_ABS_INLINE.match(s):
            return True
        if re.match(u"^[\\*＊†‡§¶\\d,，\\s\\^\\{\\}]+$", s):
            return True
        # 块首行常是题名(含英题, 00857 实证): 无句末标点且不太长即视为题名/栏目行
        if first and len(s) < 150 and not re.search(u"[。．]\\s*$", s):
            return True
        return False

    for u in cands:
        rows = [ln.strip() for ln in (u["main_text"] or "").split("\n") if ln.strip()]
        if not rows:
            continue
        start = None
        for i, s in enumerate(rows):
            if KW_LINE.match(s) or JP_ABS_INLINE.match(s) or JP_KW_HEAD.match(s):
                break
            if regress.REF_HEAD.search(s):
                break
            if _front_line(s, i == 0):
                continue          # 题名/署名/机构/邮箱/上标行不是摘要正文
            if _japanese_ratio(s) > 0.25 and len(_fold(s)) >= 40 \
               and not _ABS_PARTICLE.match(s):
                start = i
                break
        if start is None:
            continue
        # 结构起点闸: 块首, 或上方全是题名/署名/机构行
        if start > 0 and not all(_front_line(s, i == 0) for i, s in enumerate(rows[:start])):
            continue
        if _japanese_ratio(rows[start]) > 0.15 and len(_fold(rows[start])) >= 40:
            # 从该行起收集, 至该块末尾(同块后续行), 停于 Keywords
            lines = []
            for s in rows[start:]:
                if KW_LINE.match(s) or JP_ABS_INLINE.match(s):
                    break
                lines.append(s)
            txt = "\n".join(lines).strip()
            if not txt:
                continue
            # 英文题名块也要排除（"Japan Water Agency's Last 20-year…" 压在摘要上方，
            # 00619 实证），title_en 只在 metadata 里有，且此处 meta 尚未读入 → 单独取一次。
            _ten = None
            try:
                _pf = os.path.join(doc_dir or "", "metadata.json")
                if _pf and os.path.exists(_pf):
                    _tm = json.load(io.open(_pf, encoding="utf-8")).get("title_en")
                    _ten = _tm.get("value") if isinstance(_tm, dict) else _tm
            except (OSError, ValueError):
                _ten = None
            _ok, _why = abstract_gate(
                j0, u["box"][1], txt,
                (title_block or {}).get("main_text") if title_block else None,
                title_en_text=_ten)
            if not _ok:
                if rejects is not None:
                    rejects.append("%s:%s" % (u["uid"], _why))
                # 候选按 y 升序扫, 第一块被判「段中」说明已经进正文了, 后面的块更不可能是摘要
                # （00619 实证: 拒掉正文首段后又抓了下一段, 反而更错）→ 直接收手。
                return None, [], None
            return txt, [u["uid"]], u
    return None, [], None


_ABS_TAIL_MAX = 1200


def _looks_like_abstract_text(s, max_len=_ABS_TAIL_MAX):
    """尾页候选的「像摘要」闸: 句数、起句形态、非公告/目次/挨拶/署名行。
    2026-12-09 实证的一批误收: 本文整段(01_文藝言語研究)、挨拶(05142)、公募要領(07714)、
    表の脚注(03365)、署名行(12_1_)、指導案(07253)。"""
    t = (s or "").strip()
    if not (80 <= len(_fold(t)) <= max_len):
        return False
    if re.match(u"^[・･*＊○◯\\-–—\\d]", t):
        return False
    lines = [x.strip() for x in t.split("\n") if x.strip()]
    first = lines[0] if lines else ""
    # 首行是署名(如「田园 俊昭」)时看第二行, 别把有署名的真摘要挡掉(01568 实证)
    if len(lines) > 1 and len(first) < 40 and u"。" not in first and u"．" not in first:
        first = lines[1]
    if len(first) < 40 and u"。" not in first and u"．" not in first:
        return False        # 首行太短且无句末 → 多半是署名行/标题/条目
    head = t[:120]
    if re.search(u"は\\s*じ\\s*め\\s*に|目\\s*次|ご\\s*挨\\s*拶|募\\s*集|応\\s*募|執筆要領|投稿規程", head):
        return False
    return (t.count(u"。") + t.count(u"．")) >= 2


def abstract_doc(doc, out_root):
    """单篇③: 韩英双摘要定位(首页优先, 英文摘要缺则检索尾页文献区后残余区域——regress
    ref_region 遇 Abstract 截断已证明此形态存在)。尾页英文 matter 顺带供给 title_en 兜底与
    罗马化作者名。产出 metadata.json abstract/abstract_en/keywords。"""
    doc_dir = os.path.join(out_root, doc)
    udir = os.path.join(doc_dir, "unified")
    if not os.path.isdir(udir):
        print("跳过 %s: 无 unified 产物" % doc)
        return None
    pages = sorted(int(re.match(r"page_(\d+)\.json$", f).group(1))
                   for f in os.listdir(udir) if re.match(r"page_\d+\.json$", f))
    pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8"))
             for p in pages}
    umap = {u["uid"]: u for p in pages for u in pdata[p]["unified"]}

    def _find_head(pat, page_list):
        for p in page_list:
            for u in pdata[p]["unified"]:
                if u.get("cross_page", {}).get("role"):
                    continue
                t = (u["main_text"] or "").strip()
                if "\n" in t:
                    t = t.split("\n")[0].strip()
                if pat.match(t):
                    return u
        return None

    def _conf(u, uids):
        lv = "high"
        basis = []
        us = [umap[x] for x in (uids or []) if x in umap]
        if u is not None and u["review"]:
            lv = "mid" if u["confidence"]["level"] != "low" else "low"
            basis.append("头块级%s" % u["confidence"]["level"])
        rev = sum(1 for x in us if x["review"])
        if us and rev > len(us) / 2:
            lv = "mid" if lv == "high" else lv
            basis.append("正文块过半复检")
        # (2026-11-12) 未定位到摘要头且无正文块时, 值为空属「原文无/未抽」, 不标 high(否则审计误判为可靠)
        if u is None and not us:
            lv = "empty"
            basis = basis or ["未定位摘要头"]
        # (2026-11-12 T-20261112-WB-EN-ABS) 头定位到但无正文块, 值亦为空——'Abstract' 头后
        # 无正文(40_10569 修复前: Abstract 头 u6_5 定位到但正文被误截, uids 空)时不得标 high。
        elif u is not None and not us:
            lv = "empty"
            basis = basis or ["头定位但无正文块"]
        return {"level": lv, "basis": "; ".join(basis) or "界限干净",
                "source": "regex", "uid_head": u and u["uid"]}

    res = {}
    # 题名块(尾页和文要旨/无头摘要共用; 无头路径里才会被赋值, 先给 None 防 UnboundLocal)
    title_block = None
    # —— 摘要(2026-11-11 扩展日文; 2026-11-12 T-20261112-WB-ABS 补内联/无头): ——
    # 日文「要旨/概要/抄録/要約」与韩文 요약 同归 abstract 字段。三级查找:
    #   ① 独立头(要旨 独行) ② 内联头(要旨：…) ③ 无头首段(序言式摘要)。
    #   韩文路径(独立头 ABS_HEAD_KO / 内联 ABS_INLINE_KO)保持原语义不变。
    h_ko = _find_head(ABS_HEAD_KO, [0])
    h_jp = _find_head(JP_ABS_HEAD, [0]) if h_ko is None else None
    if h_ko is not None or h_jp is not None:
        head = h_ko or h_jp
        # 韩/日摘限首页(首页摘要不跨页; 跨页续接会把正文卷进来——1892171 实况)
        txt, uids = _collect_abstract(pdata, [0], head, max_pages=1)
        res["abstract"] = {"value": txt or None, "page": 1, "box": head["box"],
                           "confidence": _conf(head, uids)}
    else:
        # ② 内联头: 韩文(요약：) 或 日文(要旨：/【目的】), 遍历首页各块各行(含块内非首行)
        found = None
        jp_found = None
        jp_struct = None
        for u in pdata[0]["unified"]:
            if u.get("cross_page", {}).get("role"):
                continue
            if u["type"] in ("Page-header", "Page-footer", "Page-number"):
                continue
            lns = (u["main_text"] or "").split("\n")
            for i, ln in enumerate(lns):
                if JP_ABS_INLINE.match(ln.strip()):
                    jp_found = (u, i)
                    break
                if _ABS_STRUCT_OK and jp_struct is None:
                    m = _JP_ABS_STRUCT.search(ln)
                    if m and len(ln) - m.start() >= 40:
                        jp_struct = (u, i, m.start())
                if found is None and ABS_INLINE_KO.match(ln.strip()):
                    found = (u, i)
            if jp_found or found:
                break
        if jp_found:
            # 日文内联「要旨：…」(40_10569/43_10814/42_93 形态)
            blk, li = jp_found
            txt, uids = _collect_jp_inline(pdata, pages, blk, li)
            res["abstract"] = {"value": txt or None, "page": 1, "box": blk["box"],
                               "confidence": _conf(blk, uids)}
        elif jp_struct and not found:
            # 结构词式「【目的】…【結論】…」：标签即正证据（WB ABS-25-LOCATE 实证 10 篇）
            blk, li, off = jp_struct
            txt, uids = _collect_jp_struct(pdata, blk, li, off)
            res["abstract"] = {"value": txt or None, "page": 1, "box": blk["box"],
                               "confidence": _conf(blk, uids)}
        elif found:
            # 韩文内联「요약：…」(895567 形态, 原逻辑)
            blk, li = found
            first_rest = re.split(r"[:：]", (blk["main_text"] or "").split("\n")[li], maxsplit=1)
            lines = [first_rest[1].strip()] if len(first_rest) > 1 and first_rest[1].strip() else []
            stop = False
            for ln in (blk["main_text"] or "").split("\n")[li + 1:]:
                s = ln.strip()
                if not s:
                    continue
                if KW_LINE.match(s) or ABS_INLINE_KO.match(s):
                    stop = True
                    break
                lines.append(s)
            stop = False
            for p in range(1, min(3, len(pages))):
                for u in pdata[p]["unified"]:
                    if u.get("cross_page", {}).get("role"):
                        continue
                    if u["type"] in ("Page-header", "Page-footer", "Page-number", "Footnote"):
                        continue
                    if u["type"] == "Section-header":
                        stop = True
                        break
                    for ln in (u["main_text"] or "").split("\n"):
                        if KW_LINE.match(ln.strip()) or ABS_INLINE_KO.match(ln.strip()):
                            stop = True
                            break
                        lines.append(ln.strip())
                    if stop:
                        break
                if stop:
                    break
            res["abstract"] = {"value": "\n".join(l for l in lines if l).strip() or None,
                               "page": 1, "box": blk["box"],
                               "confidence": {"level": "mid", "basis": "内联 요약 头(与Key words同块)",
                                              "source": "regex", "uid_head": blk["uid"]}}
        else:
            # ③ 无头首段: 日文文献序言式摘要(5_55 形态, 无「要旨」头), 仅当首页确为日文时尝试
            j0 = pdata[0]
            jp_full = "".join((u["main_text"] or "") for u in j0["unified"])
            title_block = _find_head(ABS_HEAD_EN, [0]) or _find_head(JP_ABS_HEAD, [0])
            if _japanese_ratio(jp_full) > 0.05 and _hangul_ratio(jp_full) < 0.1:
                # 用 layout_ja 的 front zone 或标题块定位: 优先取标题块(日文主标题 Section-header)
                if title_block is None:
                    # 日文主标题: 首页首个非栏目名的 Section-header
                    for u in sorted(j0["unified"], key=lambda x: x["box"][1]):
                        if u["type"] == "Section-header" and not JP_SECTION_TAG.match(
                                (u["main_text"] or "").strip()) and not JP_ABS_HEAD.match(
                                (u["main_text"] or "").strip()):
                            title_block = u
                            break
                _rej = []
                # meta 在下方才读入(666 行), 这里单独取一次 title_en 供标题块排除
                _ten = None
                try:
                    _pf = os.path.join(doc_dir, "metadata.json")
                    if os.path.exists(_pf):
                        _tm = json.load(io.open(_pf, encoding="utf-8")).get("title_en")
                        _ten = _tm.get("value") if isinstance(_tm, dict) else _tm
                except (OSError, ValueError):
                    _ten = None
                txt, uids, head_u = _collect_jp_headingless(pdata, pages, title_block, _rej,
                                                          doc_dir)
                if txt:
                    res["abstract"] = {"value": txt, "page": 1, "box": head_u["box"],
                                       "confidence": {"level": "mid",
                                                      "basis": "无头首段(序言式摘要, 标题/作者后取至Keywords)",
                                                      "source": "regex", "uid_head": head_u["uid"]}}
                else:
                    # 2026-12-02[T-20261202-JP-ABS-PRECISION] 无标签时不再就近抓正文:
                    # 候选全被闸门否决就留空, basis 写清每一块为什么被否决(验收要求逐篇留痕)。
                    res["abstract"] = {
                        "value": None,
                        "confidence": {"level": "low", "source": "regex",
                                       "basis": ("无摘要: 无标签且无结构证据"
                                                 + ("（否决 %s）" % "；".join(_rej[:3]) if _rej else ""))},
                    }
            else:
                res["abstract"] = {"value": None, "confidence": _conf(None, [])}
    # —— 尾页/他页和文要旨(2026-12-09 T-20261209-ABS-TAIL) ——
    # 日文期刊常把和文要旨放在正文之后: ①「要旨」独立块(01291 尾页 Section-header)、
    # ②「要 旨」页眉(01568)、③「摘 要」节(00600)、④尾页重复日文题名 + 作者 + 要旨(00198)。
    # 首页抽取为空时才倒序检索, 否则不动(首页摘要恒优先)。
    if not ((res.get("abstract") or {}).get("value") or "").strip() and len(pages) > 1:
        tfold_t = _fold((title_block or {}).get("main_text") or "") if title_block else ""
        if not tfold_t:
            # 首页没有英题/日文摘要头时 title_block 可能是 None: 用 metadata 里的题名做
            # 「尾页复写题名」与「跳过复写题名」的锚(01568 实证)。
            try:
                _mt = json.load(io.open(os.path.join(doc_dir, "metadata.json"), encoding="utf-8"))
                _tv = _mt.get("title")
                tfold_t = _fold(_tv.get("value") if isinstance(_tv, dict) else _tv)
            except (OSError, ValueError):
                tfold_t = ""
        h_tail = None
        for p in list(reversed(pages[1:])):
            for u in pdata[p]["unified"]:
                t = (u.get("main_text") or "").strip()
                if not t:
                    continue
                first = t.split("\n")[0].strip()
                # 摘要标签行不跳过 cross_page 块: 尾页「要 旨」常被标成跨页页眉(01568 实证)
                if JP_ABS_HEAD.match(first) \
                        or JP_ABS_HEAD.match(re.sub(u"^\\d{1,2}[\\.．]?\\s+", "", first)):
                    h_tail = u
                    break
                if u.get("cross_page", {}).get("role"):
                    continue
                # 尾页复写日文题名(= 和文要旨的标题行), 只认 Section-header
                if tfold_t and len(tfold_t) >= 8 and u["type"] == "Section-header" \
                        and _fold(first) == tfold_t:
                    h_tail = u
                    break
            if h_tail is not None:
                break
        if h_tail is not None:
            txt, uids = _collect_abstract(pdata, pages, h_tail, max_pages=2,
                                          skip_fold=tfold_t or None, skip_head_n=1)
            tv = (txt or "").strip()
            # 位置闸: 和文要旨只在文末(最后 4 页)或「复写题名」形态; 否则页中某节叫「要旨」
            # 也会被当摘要(01_文藝言語研究 实证: 抓到整段本文)。
            _tailpos = h_tail["page"] - 1 >= max(0, len(pages) - 4)
            _istitle = bool(tfold_t) and len(tfold_t) >= 8 and _fold(
                (h_tail.get("main_text") or "").split("\n")[0]) == tfold_t
            if 60 <= len(_fold(tv)) <= _ABS_TAIL_MAX \
                    and _japanese_ratio(tv) > 0.25 and _ABS_FORM_NOTICE.search(tv[:60]) is None \
                    and _looks_like_abstract_text(tv, _ABS_TAIL_MAX) \
                    and (_tailpos or _istitle):
                res["abstract"] = {"value": tv, "page": h_tail["page"], "box": h_tail["box"],
                                   "confidence": {"level": "mid",
                                                  "basis": "尾页和文要旨(正文之后/题名复写)",
                                                  "source": "regex", "uid_head": h_tail["uid"]}}
    # —— 英摘要: 首页 → 全文档倒序检索(英文摘要可能位于文末参考文献区之后/之内——
    #    regress ref_region 遇 Abstract 截断已证明此形态; 1892171 '< ABSTRACT >' 在文献区尾) ——
    h_en = _find_head(ABS_HEAD_EN, [0])
    tail = None
    if h_en is None:
        h_en = _find_head(ABS_HEAD_EN, list(reversed(pages[1:])))
        if h_en is not None:
            tail = h_en["page"]
    # —— 英摘要取值: 首页 Abstract 头 → 英题下无头形态(作者行下取至 Keywords) ——
    meta0 = json.load(io.open(os.path.join(doc_dir, "metadata.json"), encoding="utf-8"))         if os.path.exists(os.path.join(doc_dir, "metadata.json")) else {}
    ten_fold = _fold(((meta0.get("title_en") or {}).get("value") or ""))
    # 尾页英文题名预探(h_en 之下的首个英文节头/长英文行): 其折叠值供收集时跳过题名复写
    if h_en is not None and h_en["page"] - 1 > 0:
        hp = h_en["page"] - 1
        for u in sorted(pdata[hp]["unified"], key=lambda x: x["box"][1]):
            if u.get("cross_page", {}).get("role"):
                continue
            if u["box"][1] <= h_en["box"][3]:
                continue
            if u["type"] not in ("Section-header", "Text"):
                continue
            first = (u["main_text"] or "").split("\n")[0].strip()
            if len(_fold(first)) >= 15 and _hangul_ratio(first) < 0.2 \
               and not KW_LINE.match(first) and not ABS_HEAD_EN.match(first) \
               and not looks_like_author_line(first) and not is_address_line(first):
                ten_fold = ten_fold or _fold(first)
                break
    if h_en is not None:
        txt, uids = _collect_abstract(pdata, pages, h_en, skip_fold=ten_fold or None,
                                      stop_on_ja=True)
        res["abstract_en"] = {"value": txt or None, "page": h_en["page"], "box": h_en["box"],
                              "from_tail": bool(tail),
                              "confidence": _conf(h_en, uids)}
    else:
        ten = (meta0.get("title_en") or {})
        if (ten.get("page") or 1) == 1 and ten.get("uid") in umap:
            blk = umap[ten["uid"]]
            lines = []
            started = False
            stop = False
            for p in range(0, min(3, len(pages))):
                for u in pdata[p]["unified"]:
                    # (2026-11-26) 摘要尚未开始时放行 cross_page.role='head' 块:
                    # 双栏页的摘要常被 unify 标成跨页头块(00170_arfe: 摘要块 u0_3 role='head'),
                    # 旧逻辑整块跳过, 摘要只能从下方正文 'market price…' 起, 吞掉整篇正文(9459 字)。
                    _cp_role = (u.get("cross_page") or {}).get("role")
                    if _cp_role and not (not started and _cp_role == "head"):
                        continue
                    if u["type"] in ("Page-header", "Page-footer", "Page-number"):
                        continue
                    if p == 0 and u["box"][1] < blk["box"][3] - 4 and u["uid"] != blk["uid"]:
                        continue
                    seg = (u["main_text"] or "").split(chr(10))
                    for ln in seg:
                        s = ln.strip()
                        # (2026-11-11) 跳过英题块内的标题行与作者行: 标题行折叠等于 title_en,
                        # 作者行含罗马拼音锚「名(Roman)」或上标 marker '^{*}'。
                        if _fold(s) == ten_fold or _AUTHOR_ROW.search(s):
                            continue
                        # (2026-11-12 T-20261112-WB-META2) 跳过逗号分隔的罗马化作者行
                        # ('Kazuho Honda, Dedong Kang, and Kunio Kawanishi', 42_93 实证):
                        # 不含罗马锚/上标, 旧 _AUTHOR_ROW 漏判, 被 _is_en_abstract_start 误当摘要。
                        if len(s) < 90 and re.match(r"^[A-Z]", s) and "," in s:
                            _s = re.sub(r"\s+and\s+", ", ", s, flags=re.I)
                            _ap = [q.strip() for q in _s.split(",") if q.strip()]
                            if len(_ap) >= 2 and all(re.match(r"^[A-Z][A-Za-z .\-']{1,40}$", q)
                                                     for q in _ap):
                                continue
                        if not started:
                            if ABSTRACT_START.match(s):
                                started = True
                                if re.match(r"(?i)^abstract\s*[:：]", s):
                                    s = re.split(r"[:：]", s, maxsplit=1)[1].strip()
                                    if not s:
                                        continue
                            # (2026-11-11 扩展) 日文/国际期刊英文摘要无引导词('The identification
                            # of light elements…' 不以 This study/In this 开头, 52_230302 实证):
                            # 英题块之后, 跳过作者行(罗马拼音锚/上标 marker), 首个纯英文长句起即摘要。
                            elif _is_en_abstract_start(s, u):
                                started = True
                            else:
                                continue
                        if KW_LINE.match(s):
                            stop = True
                            break
                        # (2026-11-26) 编号节头行('1. Introduction'/'2.1 Materials')即摘要结束:
                        # 双栏页正文块紧跟摘要且常为 Text 型(非 Section-header), 旧判据接不住,
                        # 00170_arfe 的 abstract_en 因此从 '1. Introduction' 起吞掉整篇正文(9459 字)。
                        if re.match(r"^\d{1,2}(?:\.\d{1,2})*\.?\s+[A-Z][A-Za-z]", s):
                            stop = True
                            break
                        if re.match(r"(?i)^abstract$", s):
                            stop = True
                            break
                        # (2026-11-12 T-20261112-WB-EN-ABS) 英文摘要遇日文行即止: 英题下无头的
                        # 英文摘要正文是纯英文, 之后接日文正文(42_103 '要旨：'/'はじめに' 实证)。
                        # started 后遇到日文比例显著行(>0.15)即视为语言切换终止, 避免日文正文被卷入。
                        # 纯汉字日文节头(如 '総 説')无仮名、_japanese_ratio=0, 另以日文节头/摘要头
                        # 特征词兜底(JP_SECTION_TAG/JP_ABS_INLINE/JP_ABS_HEAD)。
                        if started and (_japanese_ratio(s) > 0.15 or JP_SECTION_TAG.match(s)
                                        or JP_ABS_INLINE.match(s) or JP_ABS_HEAD.match(s)) \
                                and _hangul_ratio(s) < 0.1:
                            stop = True
                            break
                        # (2026-11-26) 起步偏早时(如英题块第 2 行被当成摘要首句),
                        # 后续机构地址/联系行也不能混进摘要正文。
                        if is_address_line(s) or is_contact_line(s):
                            continue
                        if u["type"] != "Footnote":
                            lines.append(s)
                    if stop:
                        break
                if stop:
                    break
            txt = chr(10).join(l for l in lines if l).strip()
            if txt:
                res["abstract_en"] = {"value": txt, "page": 1, "box": blk["box"],
                                      "from_tail": False,
                                      "confidence": {"level": "mid",
                                                     "basis": "英题下无 Abstract 头, 作者行下取至 Keywords",
                                                     "source": "regex", "uid_head": blk["uid"]}}
    if "abstract_en" not in res:
        res["abstract_en"] = {"value": None, "from_tail": False, "confidence": _conf(None, [])}
    # —— 尾页英文 matter 顺带: title_en 兜底 + 罗马化作者 ——
    meta_fp = os.path.join(doc_dir, "metadata.json")
    meta = json.load(io.open(meta_fp, encoding="utf-8")) if os.path.exists(meta_fp) else {}
    tail_title_en = None
    tail_roman = []
    # (2026-11-11 扩展日文) 无 Abstract 头的尾页英文 front-matter(5_55 形态: 英文标题/作者/摘要/关键词
    # 整体后置到文末, 无 Abstract 标签): 倒序检索尾页英文 Section-header 作为 title_en, 并顺带提取
    # 其下方英文作者行(罗马拼音)。
    if h_en is None and not (meta.get("title_en") or {}).get("value"):
        for p in reversed(pages[1:]):
            jp = pdata[p]
            secs = [u for u in jp["unified"]
                    if u.get("type") == "Section-header"
                    and not u.get("cross_page", {}).get("role")]
            for u in secs:
                first = (u["main_text"] or "").split("\n")[0].strip()
                if len(_fold(first)) >= 15 and _hangul_ratio(first) < 0.2 \
                   and _japanese_ratio(first) < 0.1 and not KW_LINE.match(first) \
                   and not ABS_HEAD_EN.match(first) and not regress.REF_HEAD.search(first) \
                   and not looks_like_author_line(first) and not is_address_line(first):
                    tail_title_en = {"value": first, "page": p + 1, "box": u["box"], "uid": u["uid"]}
                    # 英文标题下方首个英文作者行(罗马拼音, 逗号分隔)
                    below = sorted([x for x in jp["unified"]
                                    if not x.get("cross_page", {}).get("role")
                                    and x["box"][1] > u["box"][3]
                                    and x["type"] in ("Text",)],
                                   key=lambda x: x["box"][1])
                    _abstract_lines = []
                    _saw_author = False
                    for x in below:
                        t = (x["main_text"] or "").strip()
                        if not t:
                            continue
                        if KW_LINE.match(t.split("\n")[0].strip()):
                            break
                        seg = t.split("\n")[0]
                        if not _saw_author and _hangul_ratio(seg) < 0.2 and _japanese_ratio(seg) < 0.1 \
                           and re.search(r"[A-Z][a-z]+", seg) and "$" in seg:
                            # 剥离 LaTeX 上标, 取英文名
                            seg_clean = re.sub(r"\$\s*\^\{[^}]*\}\s*\$", "", seg)
                            parts = re.split(r"\s*,\s*|\s+and\s+", seg_clean)
                            rn = [q.strip() for q in parts
                                  if re.match(r"^[A-Z][A-Za-z .\-']+$", q.strip())]
                            if len(rn) >= 2:
                                tail_roman = rn
                                _saw_author = True
                            continue
                        # 机构行(以 '$ ^{n} $' 上标开头或纯机构词/地址)跳过; 其余英文长段即摘要正文
                        if re.match(r"^\$\s*\^", seg) or is_address_line(seg):
                            continue
                        if _hangul_ratio(seg) < 0.2 and _japanese_ratio(seg) < 0.1 \
                           and len(_fold(seg)) >= 40:
                            _abstract_lines.append(seg)
                    if _abstract_lines:
                        res["abstract_en"] = {"value": "\n".join(_abstract_lines),
                                              "page": p + 1, "box": u["box"], "from_tail": True,
                                              "confidence": {"level": "mid",
                                                             "basis": "尾页英文 matter 无 Abstract 头, 作者/机构行下取至 Keywords",
                                                             "source": "regex", "uid_head": u["uid"]}}
                    break
            if tail_title_en is not None:
                break
    if h_en is not None and h_en["page"] - 1 > 0:
        hp = h_en["page"] - 1
        below = [u for u in pdata[hp]["unified"]
                 if not u.get("cross_page", {}).get("role")
                 and u["box"][1] > h_en["box"][3]
                 and u["type"] in ("Section-header", "Text")]
        below.sort(key=lambda u: u["box"][1])
        for u in below[:3]:
            t = (u["main_text"] or "").strip()
            if not t:
                continue
            first = t.split("\n")[0].strip()
            if tail_title_en is None and (u["type"] == "Section-header" or _hangul_ratio(first) < 0.2) \
               and len(_fold(first)) >= 15 and not KW_LINE.match(first) \
               and not ABS_HEAD_EN.match(first) \
               and not looks_like_author_line(first) and not is_address_line(first):
                tail_title_en = {"value": first, "page": hp + 1, "box": u["box"], "uid": u["uid"]}
            for ln in t.split("\n"):
                m = re.match(r"^-\s*([A-Z][A-Za-z .\-']{3,40})\s*-$", ln.strip())
                if m:
                    tail_roman.append(m.group(1).strip())
    # keywords 行(顺带)
    kws = []
    for p in pages:
        if p > 2 and not res["abstract_en"].get("from_tail"):
            break
        for u in pdata[p]["unified"]:
            for ln in (u["main_text"] or "").split("\n"):
                if KW_LINE.match(ln.strip()):
                    kws.append(ln.strip())
    res["keywords_lines"] = kws[:4]
    # 成品清洗: 剥粘入的 running 脚/URL 行(1892171 韩摘尾 'www.kci.go.kr' 实证)
    doc_heads = _doc_heads(pdata, pages)
    for k in ("abstract", "abstract_en"):
        v = (res[k] or {}).get("value")
        if v:
            cleaned, _ = _clean_lines(v, (), doc_heads)
            cleaned = cleaned.strip() or v
            if k == "abstract_en":
                # 兜底: 无头/尾页 matter 路径也过语言闸门, 残留日文行截断(2025_1 实证)
                cleaned = _en_language_guard(cleaned)
            res[k]["value"] = cleaned or None
    # §38 分层: confidence.basis → audit; 产品 confidence 只留 {level, source, uid_head}
    abs_audit = {}
    for k in ("abstract", "abstract_en"):
        c = (res[k] or {}).get("confidence") or {}
        abs_audit[k] = {"basis": c.get("basis")}
        res[k]["confidence"] = {"level": c.get("level"), "source": c.get("source"),
                                "uid_head": c.get("uid_head")}
    meta.pop("tail_english_matter", None)   # 遗留诊断键清理(§38 已迁 audit)
    meta.update({"doc": doc,
                 "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                 "abstract": res["abstract"], "abstract_en": res["abstract_en"],
                 "keywords_lines": res["keywords_lines"]})
    if tail_title_en is not None and not (meta.get("title_en") or {}).get("value"):
        meta.setdefault("title_en", {})
        meta["title_en"].update({"value": tail_title_en["value"], "page": tail_title_en["page"],
                                 "box": tail_title_en["box"], "uid": tail_title_en["uid"],
                                 "confidence": {"level": "mid", "source": "tail_matter"}})
        if tail_roman and meta.get("authors"):
            ko_authors = [a for a in meta["authors"] if a.get("name")]
            if len(tail_roman) == len(ko_authors):
                for a, r in zip(ko_authors, tail_roman):
                    a["roman"] = a.get("roman") or r
        abs_audit["title_en"] = {"basis": "尾页英文 matter 供给"}
        abs_audit["tail_english_matter"] = {"title_en": tail_title_en, "roman_authors": tail_roman}
    io.open(meta_fp, "w", encoding="utf-8").write(json.dumps(meta, ensure_ascii=False, indent=1))
    audit = load_audit(doc_dir)
    audit.update(dict({"doc": doc}, **abs_audit))
    save_audit(doc_dir, audit)
    print("== ③ %s ==" % doc)
    for k in ("abstract", "abstract_en"):
        v = res[k]["value"]
        print("  %-11s: p%-3s from_tail=%s len=%-5s %s" % (
            k, res[k].get("page", "-"), res[k].get("from_tail", "-"),
            len(v or ""), (v or "(无)")[:60].replace("\n", " ")))
    if tail_title_en:
        print("  tail title_en: %s" % tail_title_en["value"][:64])
    if tail_roman:
        print("  tail roman   : %s" % "; ".join(tail_roman))
    return meta


def _selftest():
    """离线冒烟: 摘要边界与英题下无头路径; 只写临时目录。"""
    import hashlib
    import shutil
    import tempfile

    head = {"uid": "h", "page": 1, "type": "Section-header", "box": [0, 10, 100, 20],
            "main_text": "Abstract", "cross_page": {}}
    body = {"uid": "b", "page": 1, "type": "Text", "box": [0, 30, 100, 50],
            "main_text": "This study is complete.", "cross_page": {}}
    kw = {"uid": "k", "page": 1, "type": "Text", "box": [0, 60, 100, 80],
          "main_text": "Keywords: alpha, beta", "cross_page": {}}
    text, uids = _collect_abstract({0: {"h": 1000, "unified": [head, body, kw]}}, [0], head,
                                   max_pages=1)
    ok1 = text == "This study is complete." and uids == ["b", "k"]

    tmp = tempfile.mkdtemp()
    try:
        doc_dir = os.path.join(tmp, "d")
        udir = os.path.join(doc_dir, "unified")
        os.makedirs(udir)
        title = {"uid": "t", "page": 1, "type": "Section-header", "box": [0, 100, 500, 140],
                 "main_text": "English Title", "cross_page": {}}
        block = {"uid": "b", "page": 1, "type": "Text", "box": [0, 160, 500, 220],
                 "main_text": "Abstract: This study answers.\nKeywords: alpha, beta",
                 "cross_page": {}}
        page = {"w": 1000, "h": 1000, "unified": [title, block]}
        page_fp = os.path.join(udir, "page_0.json")
        io.open(page_fp, "w", encoding="utf-8").write(json.dumps(page, ensure_ascii=False))
        before = hashlib.sha256(io.open(page_fp, "rb").read()).hexdigest()
        io.open(os.path.join(doc_dir, "metadata.json"), "w", encoding="utf-8").write(json.dumps(
            {"doc": "d", "title_en": {"value": "English Title", "page": 1, "uid": "t"}},
            ensure_ascii=False))
        meta = abstract_doc("d", tmp)
        audit = load_audit(doc_dir)
        ok2 = (meta["abstract_en"]["value"] == "This study answers."
               and meta["abstract_en"]["confidence"]["uid_head"] == "t"
               and meta["keywords_lines"] == ["Keywords: alpha, beta"]
               and audit["abstract_en"]["basis"] == "英题下无 Abstract 头, 作者行下取至 Keywords"
               and hashlib.sha256(io.open(page_fp, "rb").read()).hexdigest() == before)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # 3) 日文/国际期刊无引导词英文摘要(52_230302 形态): 英题块内混标题+作者行(罗马锚/上标),
    #    摘要以 'The identification of light elements…' 开头(非 This study/In this), 需跳过标题+作者行
    tmp = tempfile.mkdtemp()
    try:
        doc_dir = os.path.join(tmp, "d")
        udir = os.path.join(doc_dir, "unified")
        os.makedirs(udir)
        ten_block = {"uid": "t", "page": 1, "type": "Text", "box": [0, 100, 500, 180],
                     "main_text": "Neutron diffraction experiments of iron hydride\n"
                                  "森 悠一郎(Yuichiro MORI)  ^{*}\n鍵 裕之(Hiroyuki KAGI)  ^{*}",
                     "cross_page": {}}
        abs_block = {"uid": "b", "page": 1, "type": "Text", "box": [0, 190, 500, 260],
                     "main_text": "The identification of light elements in the Earth's core has been "
                                  "an open question for more than 50 years.",
                     "cross_page": {}}
        kw_block = {"uid": "k", "page": 1, "type": "Text", "box": [0, 270, 500, 300],
                    "main_text": "Keywords: Neutron diffraction, High pressure", "cross_page": {}}
        page = {"w": 1000, "h": 1000, "unified": [ten_block, abs_block, kw_block]}
        io.open(os.path.join(udir, "page_0.json"), "w", encoding="utf-8").write(
            json.dumps(page, ensure_ascii=False))
        io.open(os.path.join(doc_dir, "metadata.json"), "w", encoding="utf-8").write(json.dumps(
            {"doc": "d", "title_en": {"value": "Neutron diffraction experiments of iron hydride",
                                      "page": 1, "uid": "t"}}, ensure_ascii=False))
        meta = abstract_doc("d", tmp)
        v = meta["abstract_en"]["value"] or ""
        ok3 = v.startswith("The identification of light elements") \
            and "森 悠一郎" not in v and "Neutron diffraction experiments" not in v
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # 4) (2026-11-13 T-20261113-WB-FRONT-QUALITY) 英文摘要块后粘日文正文行: stop_on_ja 即止,
    #    语言闸门对残留假名行截断; 正常英文摘要(无假名)不被截断
    en_body = {"uid": "b4", "page": 1, "type": "Text", "box": [0, 30, 100, 50],
               "main_text": "The eastern marginal fault consists of east-dipping reverse faults.\n"
                            u"して東側が相対的に隆起する逆断層から構成される（地震調査委員会, 2001).",
               "cross_page": {}}
    t4, _u4 = _collect_abstract({0: {"h": 1000, "unified": [head, en_body]}}, [0], head,
                                max_pages=1, stop_on_ja=True)
    ok4 = t4 == "The eastern marginal fault consists of east-dipping reverse faults."
    ok5 = _en_language_guard(u"The fault is reverse.\nして東側が隆起する。") == "The fault is reverse." \
        and _en_language_guard("The fault is reverse.\nIt dips eastward.") == \
        "The fault is reverse.\nIt dips eastward."
    ok6 = _en_language_guard(t4) == t4
    for i, ok in enumerate((ok1, ok2, ok3, ok4, ok5, ok6), 1):
        if not ok:
            print("FAIL [abs case %d]" % i)
    print("abs selftest: %d/6 PASS" % sum((ok1, ok2, ok3, ok4, ok5, ok6)))
    return all((ok1, ok2, ok3, ok4, ok5, ok6))

if __name__ == "__main__":
    raise SystemExit(0 if _selftest() else 1)
