# -*- coding: utf-8 -*-
"""质检口径: 必抽项是否齐全(2026-11-12 用户定稿)。

只判"该有的有没有"——缺任一项即 bad, 缺几项就把名字写几项; 不看置信度、不分级、不设详情窗。
必抽: 标题/关键词/摘要/作者/机构/期刊/出版年/卷/期/页码/正文/参考文献;
引文句与脚注二存一即可; 科学数据集/基金/研究软件三类可选, 不参与判定。

本模块从 gui.py 抽出, 动机(2026-11-13): 归档需要在**搬走产物之前**把质检状态快照进索引,
但 archiving 是 CLI 也能跑的路径, 不能为此把 tkinter 拖进依赖链。
"""
import io
import json
import os
import re

__all__ = ["QC_REQUIRED", "QC_ONE_OF", "qc_of", "body_ok", "language_of", "clear_cache",
           "affiliation_present", "ner_lite_file", "ner_lite_records", "ner_lite_records_at",
           "ner_lite_path"]

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "out")
NER_ROOT = os.path.join(ROOT, "out_llm_trial")   # ner_lite 产物, 仅用于"机构"的口径对齐

QC_REQUIRED = [("title", "标题"), ("keywords", "关键词"), ("abstract", "摘要"),
               ("authors", "作者"), ("affiliations", "机构"), ("journal", "期刊"),
               ("year", "出版年"), ("volume", "卷"), ("issue", "期"),
               ("pages", "页码"), ("references", "参考文献")]
QC_ONE_OF = (("citation_spans", "引文句"), ("footnote_refs", "脚注"))   # 二存一即可

_BODY_CACHE = {}     # doc -> (summary_mtime, 正文是否达标, 正文主导语种)

# 日文仮名（平假名/片假名/长音/半角片假名）。汉字由中日共用，不能单独区分日文，
# 因此必须有仮名证据才把正文判为日文；纯汉字日文仍会落在“中文”，这是已知边界。
_JP_KANA_RE = re.compile(u"[\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fc\uff66-\uff9f]")


def clear_cache(doc=None):
    if doc is None:
        _BODY_CACHE.clear()
    else:
        _BODY_CACHE.pop(doc, None)


def body_text_chars(blocks):
    """[公共判据·唯一实现] 正文总字符 = Text/Footnote 主读法长度和。
    qc(质检)/viewer(实体清单)/将来任何调用方共用本函数, 改判据只改这一处
    (2026-11-17 收敛: 此前 viewer.py:1391 手写同款公式, 靠注释人肉同步)。"""
    return sum(len((u.get("main_text") or "").strip()) for u in blocks
               if u.get("type") in ("Text", "Footnote"))


def affiliation_present(meta, org_entity_count=0):
    """[公共判据·唯一实现] 机构三源: affiliations ∪ authors[].affiliation ∪ org 实体。
    13563526 实证: 只查两处会漏第三处。调用方传入 org 实体计数(各自的数据源)。"""
    if meta.get("affiliations"):
        return True
    if any(isinstance(a, dict) and str(a.get("affiliation") or "").strip()
           for a in (meta.get("authors") or [])):
        return True
    return bool(org_entity_count)


def ner_lite_file(doc, ner_root=None):
    """[公共判据·唯一实现] ner_lite 产物路径: 嵌套优先, 扁平兜底。找不到返回 None。

    2026-11-26: 库里两套布局长期并存(2026-11-20 的 stages 传错 dst 造成, 已由
    ner_lite._leaf 修好写入侧, 历史产物用 tools/ner_migrate.py 归位):
      ① <ner_root>/fds_extract/ner_lite/<doc>/ner_lite.json   写入侧标准位置
      ② <ner_root>/<doc>/ner_lite.json                        历史错位产物
    此前 qc(机构第三源)/gui(已跑未跑列)/entview(实体矩阵) 三处各自硬编码①, 于是②那批
    文档"跑成功却永远显示未跑、实体列空白"(B 区 133 篇; 00256 有 MALT/Mac Science YPRESS
    两个 software, 页面仍报 ✗)。统一走本函数, 别再各写一份 os.path.join。
    """
    doc = os.path.basename(str(doc).replace("\\", "/").rstrip("/"))
    root = ner_root or NER_ROOT
    for fp in (os.path.join(root, "fds_extract", "ner_lite", doc, "ner_lite.json"),
               os.path.join(root, doc, "ner_lite.json")):
        if os.path.isfile(fp):
            return fp
    return None


def ner_lite_path(doc_dir, out_root=None):
    """按产物目录(<zone>/out/<doc>)推 ner_lite 路径; out_root 缺省 = <zone>/out_llm_trial。
    与 pipeline.ner_root_for_out 同构, 供查看器/工作台从 doc_dir 直接取。"""
    doc_dir = os.path.abspath(doc_dir)
    if out_root is None:
        out_root = os.path.join(os.path.dirname(os.path.dirname(doc_dir)), "out_llm_trial")
    return ner_lite_file(os.path.basename(doc_dir), out_root)


def _read_ner_records(fp):
    if not fp:
        return []
    try:
        return json.load(io.open(fp, encoding="utf-8")).get("records") or []
    except Exception:
        return []


def ner_lite_records(doc, ner_root=None):
    """ner_lite 的 records 列表; 产物缺失/损坏一律返回 [](调用方不必判空)。"""
    return _read_ner_records(ner_lite_file(doc, ner_root))


def ner_lite_records_at(doc_dir, out_root=None):
    """按产物目录(<zone>/out/<doc>)读 records; 查看器/工作台这类只有 doc_dir 的调用方用。"""
    return _read_ner_records(ner_lite_path(doc_dir, out_root))


def _body_stats(doc, dd):
    """一次扫描同时计算正文达标和主导语种，判定口径与分别扫描保持一致。"""
    sp = os.path.join(dd, "unified", "_unified_summary.json")
    mt = os.path.getmtime(sp) if os.path.isfile(sp) else 0
    hit = _BODY_CACHE.get(doc)
    if hit and hit[0] == mt:
        return hit[1], hit[2]
    counts = {"韩文": 0, "日文": 0, "中文": 0, "英文": 0}
    total, udir = 0, os.path.join(dd, "unified")
    if os.path.isdir(udir):
        for f in os.listdir(udir):
            if not re.match(r"page_\d+\.json$", f):
                continue
            try:
                j = json.load(io.open(os.path.join(udir, f), encoding="utf-8"))
            except Exception:
                continue
            total += body_text_chars(j.get("unified") or [])
            for u in j.get("unified") or []:
                if j.get("in_ref") or u.get("type") != "Text" \
                        or (u.get("cross_page") or {}).get("role") == "head":
                    continue
                for ch in u.get("main_text") or "":
                    if u"\uac00" <= ch <= u"\ud7a3":
                        counts["韩文"] += 1
                    elif _JP_KANA_RE.match(ch):
                        counts["日文"] += 1
                    elif ("\u3400" <= ch <= "\u4dbf" or "\u4e00" <= ch <= "\u9fff"
                          or "\uf900" <= ch <= "\ufaff"):
                        counts["中文"] += 1
                    elif "A" <= ch <= "Z" or "a" <= ch <= "z":
                        counts["英文"] += 1
    lang = "未知"
    n_chars = sum(counts.values())
    if n_chars >= 20:
        top = max(counts, key=counts.get)
        # 日文正文常是“汉字多、仮名少”；只看 top 会误成中文/混合。
        # 8 个仮名且占全部脚本字符 >=2% 即判日文；纯汉字/中文不受影响。
        if counts["日文"] >= 8 and counts["日文"] / float(n_chars) >= 0.02:
            lang = "日文"
        else:
            lang = top if counts[top] / float(n_chars) >= 0.60 else "混合"
    ok = total >= 500
    _BODY_CACHE[doc] = (mt, ok, lang)
    return ok, lang


def language_of(doc, dd):
    """非参考文献页 Text 块的主导文字: 韩文/日文/中文/英文/混合/未知。"""
    return _body_stats(doc, dd)[1]


def body_ok(doc, dd):
    """与 viewer.py:1358 完全一致: unified 全篇 Text/Footnote 型块的 main_text 总字符 >= 500。"""
    return _body_stats(doc, dd)[0]


def _book_review(dd):
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return False
    try:
        with io.open(fp, encoding="utf-8") as fh:
            blocks = json.load(fh).get("unified") or []
    except Exception:
        return False
    text = "\n".join(u.get("main_text") or "" for u in blocks)
    labels = (u"저자", u"출판사", u"출판연도", u"분량")
    return all(re.search(r"(?m)^\s*%s\s*[:：]" % re.escape(x), text) for x in labels)


# 免卷期刊白名单(2026-11-17 用户拍板, 口径同 nonregular 的强结构证据门槛):
# 「국방과 보안」——国防部杂志型刊物, 通卷编号, 原文不印卷期。
_NO_VOL_JOURNALS = {u"국방과 보안"}


def _journal_value(m):
    v = ((m.get("journal") or {}).get("value") or "").strip()
    return v


# —— 非 article 版面的卷/期 ABSENT 反证(2026-11-30, T-20261130-QC-ABSENT) ——
# 目录/表紙/予稿集(講演概要集)/学会案内/会告/プログラム 这类版面本来就不印卷期, 记
# MISSING 等于把「原文没有」算成抽取失败。但**不能只凭 document_type 一刀切**: 实测
# 112 篇非 article 缺卷期里 35 篇(31.2%)原文确实印了「Vol.104 No.6」, 那是真漏抽,
# 靠类型洗白会把这个缺陷藏起来。所以 ABSENT 要三件反证同时成立:
#   ① document_type 属非 article 类(版面级结论, 由首页结构判定);
#   ② 全篇扫不到任何卷/期形态;
#   ③ 文本够长(>=300 字)才敢说「没印」—— 不足这个量级分不清「没印」与「没读出来」
#      (11 篇 cover 的 OCR 只有 0~106 字), 那种情况记 UNKNOWN, 不许写成「原文没有」。
_NON_ARTICLE_TYPES = {"multi_abstract", "toc", "cover", "announcement", "magazine", "program"}
_MIN_ABSENT_TEXT = 300
_VOL_FORM = re.compile(u"(?<![\\dA-Za-z])(?:第\\s*)?\\d{1,4}\\s*[巻卷]"
                       u"|(?i:\\bvol(?:ume)?\\.?\\s*\\d{1,4})")
_ISS_FORM = re.compile(u"第\\s*\\d{1,3}\\s*号|(?i:\\bno\\.?\\s*\\d{1,3})"
                       u"|\\d\\s*[\\(（]\\s*\\d{1,2}\\s*[\\)）]")


def vol_issue_evidence(doc, dd, m=None, scan=None):
    """卷/期能否判 absent_in_source 的三件反证。返回 (state, reason)。

    state: ABSENT(反证齐) / UNKNOWN(文本过短, 反证不足) / None(拿不到反证 → 仍记 MISSING)。
    reason 直接写进质检结果与审计, 便于人工复核, 形如
    "type=toc; 全文无卷/期形态; text=2799字"。
    """
    if m is None:
        try:
            with io.open(os.path.join(dd, "metadata.json"), encoding="utf-8") as fh:
                m = json.load(fh) or {}
        except Exception:
            m = {}
    dt = m.get("document_type") or "article"
    if dt not in _NON_ARTICLE_TYPES:
        return None, ""
    scan = scan or _doc_scan(doc, dd)
    text = scan.get("text") or ""
    if _VOL_FORM.search(text) or _ISS_FORM.search(text):
        return None, ""                  # 原文印了卷期 -> 真漏抽, 不许改判
    if len(text) < _MIN_ABSENT_TEXT:
        return UNKNOWN, u"type=%s; text=%d字(过短, 分不清没印还是没读出)" % (dt, len(text))
    return ABSENT, u"type=%s; 全文无卷/期形态; text=%d字" % (dt, len(text))


_NONREG_CACHE = {}   # doc -> (key, result); key = summary/merged 的 max mtime(2026-11-18 补缓存)


def _non_regular_article(dd, m, pres=None):
    """带缓存入口: 正文判据有 mtime 缓存, 此函数此前漏网——全库质检扫描时每个红篇
    重读全部 page_*.json + merged.json。失效键取 metadata.json / _unified_summary.json /
    merged.json 的 mtime 较大者。

    2026-12-08 A1: 把 metadata.json 也纳入失效键——判定现在依赖 pres(由 metadata 决定),
    只看 unified/merged 会在 metadata 回刷后沿用旧结论。
    """
    doc = os.path.basename(dd)
    key = 0.0
    for _f in ("metadata.json", "unified", "merged.json"):
        _p = os.path.join(dd, _f)
        _p = os.path.join(_p, "_unified_summary.json") if _f == "unified" else _p
        if os.path.isfile(_p):
            key = max(key, os.path.getmtime(_p))
    hit = _NONREG_CACHE.get(doc)
    if hit and hit[0] == key:
        return hit[1]
    result = _non_regular_article_impl(dd, m, pres)
    if len(_NONREG_CACHE) > 512:
        _NONREG_CACHE.clear()
    _NONREG_CACHE[doc] = (key, result)
    return result


def _non_regular_article_impl(dd, m, pres=None):
    # 2026-12-08 A1: 字段层四态优先。有标签/标记却没抽到(references/citation_spans/
    # abstract/keywords 为 MISSING)是真缺陷, 交给 bad; PRESENT 不再否决 —— 講演概要/
    # 書評/巻頭言 本来就可能有摘要、关键词甚至参考文献(见未合并分支 c8fb875 的注记)。
    if pres is not None:
        for _k in ("references", "citation_spans", "abstract", "keywords"):
            if pres.get(_k) == MISSING:
                return False
        if not (m.get("authors") and body_ok(os.path.basename(dd), dd)):
            return False
        # A1: 版面里出现任何分段标签(日/韩/英: 要旨・抄録・キーワード・参考文献・
        # Abstract・참고문헌…) → 是论文版面, 不能判「非正规」。缺项交给 bad。
        scan = _doc_scan(os.path.basename(dd), dd)
        return not _NONREG_SECTION.search(scan.get("text") or "")
    # 两参调用(旧单测/诊断)保留「无引证结构」判据, 但分段词表换成含日文的 _NONREG_SECTION
    if not m.get("authors") or m.get("references") or m.get("footnote_refs") \
            or m.get("citation_spans") or not body_ok(os.path.basename(dd), dd):
        return False
    texts = []
    udir = os.path.join(dd, "unified")
    for name in ("page_0.json", "merged.json"):
        fp = os.path.join(dd, name) if name == "merged.json" else os.path.join(udir, name)
        if not os.path.isfile(fp):
            return False
    for name in os.listdir(udir):
        if not re.match(r"page_\d+\.json$", name):
            continue
        try:
            with io.open(os.path.join(udir, name), encoding="utf-8") as fh:
                j = json.load(fh)
        except Exception:
            return False
        for u in j.get("unified") or []:
            t = u.get("main_text") or ""
            texts.append(t)
            if u.get("type") == "Footnote" and re.match(r"^\s*\d{1,3}\s*[.)]", t):
                return False
    fp = os.path.join(dd, "merged.json")
    try:
        with io.open(fp, encoding="utf-8") as fh:
            mj = json.load(fh)
        for pg in mj.get("page_data") or []:
            for blocks in (pg.get("channels") or {}).values():
                texts.extend(b.get("text") or "" for b in blocks)
    except Exception:
        return False
    # 旧版 section 只认韩文+英文, 日文「要旨/概要/抄録/キーワード/参考文献」不命中,
    # 正规论文被判「非论文版面」; 这里用含日文的 _NONREG_SECTION(2026-12-08 A1)。
    return not any(_NONREG_SECTION.search(t) for t in texts)


# ==================== 存在性三态(2026-11-26, 用户拍板) ====================
# 只判"有没有"的旧口径把「抽失败」和「原文本来就没有」混成一类(audit_accuracy 的
# empty(未抽/原文无) 一格), 两头都失真: 抽失败被"原文无"掩护, 原文无又被算成失败。
# 这里按字段给四态, 只有 MISSING 计入准确率分母; ABSENT 必须带反证(标签+结构),
# 拿不到反证就老实记 UNKNOWN —— 不许把"没检测"洗成"原文没有"。
PRESENT, ABSENT, MISSING, UNKNOWN = "present", "absent_in_source", "missing", "unknown"
PRESENCE_ZH = {PRESENT: u"有", ABSENT: u"原文献无", MISSING: u"未抽到", UNKNOWN: u"未检测"}
PRESENCE_MARK = {PRESENT: u"✓", ABSENT: u"○", MISSING: u"✗", UNKNOWN: u"?"}

_SCAN_CACHE = {}

_KW_LABEL = re.compile(u"(?im)^[\\s　]*(?:【|\\[)?\\s*(?:key\\s*[・\\-]?\\s*words?"
                       u"|キー\\s*[・\\-]?\\s*ワード|キーワード|著者キーワード)"
                       u"\\s*(?:】|\\])?\\s*[:：]?")
_ABS_LABEL = re.compile(u"要\\s*旨|概\\s*要|抄\\s*録|^\\s*abstract\\s*$", re.I | re.M)
_REF_LABEL = re.compile(u"参\\s*考\\s*文\\s*献|^\\s*references?\\s*$|\\bbibliography\\b", re.I | re.M)
_REF_MARK = re.compile(r"\[\s*\d{1,3}\s*\]|［\s*\d{1,3}\s*］|\\\^\{?\\s*\d{1,3}\\s*\}?")
_SEC_START = re.compile(u"^(?:[IVXLCⅠ-Ⅻ]+\\.|\\d{1,2}\\.\\d{0,2}|は\\s*じ\\s*め\\s*に|"
                        u"序|緒\\s*言|背\\s*景|目\\s*的|結\\s*論|ま\\s*と\\s*め)")

# 2026-12-08 A1: 非正规判定的分段词表（含日文）。旧正则只认韩文+英文, 日文论文的
# 「要旨/概要/抄録/キーワード/参考文献」不命中, 会被误判成「非论文版面」。
# 只用于「非论文版面」判定, 不改 presence 的四态口径（统一词表属 A2 范围）。
_NONREG_REF = (u"参\\s*考\\s*文\\s*献|引\\s*用\\s*文\\s*献|^\\s*文\\s*献\\s*$|"
               u"^\\s*文\\s*献\\s*[:：]|^\\s*references?\\s*$|\\bbibliography\\b|"
               u"參考文獻|참고\\s*문헌")
_NONREG_KW = (u"^[\\s　]*(?:【|\\[)?\\s*(?:key\\s*[・\\-]?\\s*words?"
              u"|キー\\s*[・\\-]?\\s*ワード|キーワード|著者キーワード|"
              u"关键词|關鍵詞|주제어|핵심어)"
              u"\\s*(?:】|\\])?\\s*[:：]?")
_NONREG_ABS = (u"^[\\s　]*(?:【|\\[)?\\s*(?:要\\s*旨|概\\s*要|抄\\s*録|梗\\s*概)"
               u"\\s*(?:】|\\])?\\s*[:：]?|"
               u"^\\s*abstract\\s*[:：]?\\s*$|^\\s*summary\\s*[:：]?\\s*$|"
               u"^\\s*摘要\\s*[:：]?|^\\s*초록\\s*[:：]?|^\\s*요약\\s*[:：]?")
_NONREG_SECTION = re.compile(u"(?:%s)|(?:%s)|(?:%s)"
                             % (_NONREG_REF, _NONREG_KW, _NONREG_ABS), re.I | re.M)


def _doc_scan(doc, dd):
    """一次扫描: 全篇文本 + 首页块序列 + 有无方括号引用标记。按 summary mtime 缓存。"""
    sp = os.path.join(dd, "unified", "_unified_summary.json")
    mt = os.path.getmtime(sp) if os.path.isfile(sp) else 0
    # 缓存键用绝对目录而不是 doc 名: 同名文档可能同时存在主库/归档/两个区, 只用 doc 名会串味
    key = os.path.abspath(dd)
    hit = _SCAN_CACHE.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    p0, p1, texts, marks = [], [], [], False
    udir = os.path.join(dd, "unified")
    if os.path.isdir(udir):
        for f in sorted(os.listdir(udir)):
            mm = re.match(r"page_(\d+)\.json$", f)
            if not mm:
                continue
            try:
                j = json.load(io.open(os.path.join(udir, f), encoding="utf-8"))
            except Exception:
                continue
            for u in j.get("unified") or []:
                t = (u.get("main_text") or "").strip()
                if not t:
                    continue
                texts.append(t)
                if u.get("type") != "Footnote" and _REF_MARK.search(t):
                    marks = True
                if int(mm.group(1)) == 0:
                    p0.append((u.get("type"), t))
                elif int(mm.group(1)) == 1:
                    p1.append((u.get("type"), t))
    info = {"p0": p0, "p1": p1, "text": "\n".join(texts), "ref_marks": marks}
    if len(_SCAN_CACHE) > 512:
        _SCAN_CACHE.clear()
    _SCAN_CACHE[key] = (mt, info)
    return info


def _doc_lang_hit(text, lang):
    """该段文字是否属于文献主语种(用于判断"摘要段是不是原文语种")。"""
    t = text or ""
    if lang == u"日文":
        return bool(_JP_KANA_RE.search(t))
    if lang == u"韩文":
        return bool(re.search(u"[\uac00-\ud7a3]", t))
    if lang == u"中文":
        return len(re.findall(u"[\u4e00-\u9fff]", t)) >= 20
    n = len(re.sub(r"[\s\d\W_]", "", t))
    return bool(n) and len(re.findall(r"[A-Za-z]", t)) / float(n) >= 0.6


def _abstract_head_state(p0, meta, lang):
    """摘要主项(原文语种)的状态: 有原文语种段却没抽到 = MISSING; 只有英文摘要 = ABSENT。

    判据(2026-11-26): 在首页"作者块之后、第一个节头之前"的段落里, 先按 abstract_en
    的文本定位英文摘要块, 再看它**之前**有没有原文语种的长段(>=80 字, 且不含作者名)。
    00256 实证: 英文摘要前只有日文作者行和英文机构地址 → 日文摘要 ABSENT(原文确实没印),
    不是"抽取失败"; 反过来若前面有日文长段, 就是没抽出来, 记 MISSING。
    """
    names = [re.sub(r"\s+", "", a.get("name") or "")
             for a in (meta.get("authors") or []) if isinstance(a, dict)]
    names = [n for n in names if len(n) >= 2]
    blocks = [t for typ, t in p0
              if typ in ("Text", "Footnote") and len(t) >= 60][:8]
    en = re.sub(r"\s+", "", str((meta.get("abstract_en") or {}).get("value") or ""))[:60]
    idx = None
    if en:
        for i, t in enumerate(blocks):
            if en and en in re.sub(r"\s+", "", t):
                idx = i
                break
    head = blocks[:idx] if idx is not None else blocks
    for t in head:
        flat = re.sub(r"\s+", "", t)
        if any(n and n in flat for n in names):
            continue                      # 作者行/署名块, 不算摘要候选
        if _doc_lang_hit(t, lang):
            return MISSING
    return ABSENT


_ORG_HINT = re.compile(
    u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|株式会社|有限会社|会社|"
    u"病院|財団|法人|学校|高校|専門学校|Univ|University|Institute|College|School|Department|"
    u"Laborator|Inc\\.|Ltd", re.I)


def _affil_absent_by_source(scan):
    """首页(第 0/1 页)完全没有机构词 → 判原文无机构。

    只用来把「源缺失」从 MISSING 里摘出来，不改有候选时的判定：
    两页里一个机构词都没有时，抽取器不可能抽到机构。
    """
    for key in ("p0", "p1"):
        for item in (scan or {}).get(key) or []:
            t = item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else str(item)
            if _ORG_HINT.search(t or ""):
                return False
    return True


def presence_of(doc, dd, meta=None, ner_root=None, lang=None):
    """16 类字段的存在性三态(+未检测)。返回 {字段key: 状态}。

    保守原则: 只有拿到"原文结构反证"才判 absent_in_source; 其余空缺一律 missing
    (算失败)。标题/作者/期刊/年/页码/正文 永不判 absent —— 这些是论文的结构
    必备件, 抽不到就是抽不到。
    机构是唯一例外(2026-12-02): 首页两页都找不到任何机构词时判 ABSENT,
    否则「原文无机构」会被长期记成抽取失败(实测 86 篇)。
    """
    m = meta
    if m is None:
        mfp = os.path.join(dd, "metadata.json")
        try:
            m = json.load(io.open(mfp, encoding="utf-8")) or {}
        except Exception:
            m = {}
    # ner_root 缺省按产物目录推(dd=<zone>/out/<doc> → <zone>/out_llm_trial):
    # 查看器/归档预览只给 doc_dir, 不能回落到仓库级 NER_ROOT, 否则 B 区永远查不到实体
    ner_root = ner_root or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(dd))),
                                        "out_llm_trial")
    lang = lang or language_of(doc, dd)
    scan = _doc_scan(doc, dd)
    text = scan["text"]

    def _val(k):
        f = m.get(k)
        return f.get("value") if isinstance(f, dict) else f

    st = {}

    # —— 结构必备件: 只分 有/未抽到 ——
    for k in ("journal", "year", "pages", "body"):
        if k == "body":
            st[k] = PRESENT if body_ok(doc, dd) else MISSING
        else:
            st[k] = PRESENT if str(_val(k) or "").strip() else MISSING
    # 题名: 英文兜底(title_en_fallback)不算"有原文语种题名" —— 用户口径是英文只能作补充。
    # 值保留在 title 供查看器显示, 但不进准确率分母的分子, 否则标题命中率被英文虚增。
    # 例外: 原文本身就是英文的文献, 英文题名就是原文题名(与 abstract 的 source_lang_en 同理)。
    _lang_en = (lang or "") == u"英文"
    _tv = str(_val("title") or "").strip()
    _tsrc = ((m.get("title") or {}).get("confidence") or {}).get("source") \
        if isinstance(m.get("title"), dict) else None
    st["title"] = PRESENT if _tv and (_tsrc != "title_en_fallback" or _lang_en) else MISSING
    st["authors"] = PRESENT if m.get("authors") else MISSING
    recs = ner_lite_records(doc, ner_root)
    org_n = sum(1 for r in recs if isinstance(r, dict) and r.get("kind") == "org")
    # 2026-12-02: 分清「抽不到」与「原文没有」。首页两页完全没有机构词时,
    # 抽取器不可能抽到, 继续记 MISSING 会让「抽不出来」的分母长期虚高
    # (实测 86 篇属此类; 见 coordination/eval/affiliation_signals/)。
    if affiliation_present(m, org_n):
        st["affiliations"] = PRESENT
    elif _affil_absent_by_source(scan):
        st["affiliations"] = ABSENT
    else:
        st["affiliations"] = MISSING

    # —— 卷/期: 免卷期刊(通卷编号)与 DOI 期位留空 = 原文结构里没有 ——
    jv = _journal_value(m)
    vol_only = ((m.get("issue") or {}).get("confidence") or {}).get("source") == "volume_only"
    _vi_v, _vi_i = _val("volume"), _val("issue")
    _ev_state, _ev_reason = (vol_issue_evidence(doc, dd, m, scan)
                             if (_vi_v in (None, "") or _vi_i in (None, "")) else (None, ""))
    st["volume"] = PRESENT if _vi_v not in (None, "") else (_ev_state or MISSING)
    if _vi_i not in (None, ""):
        st["issue"] = PRESENT
    elif vol_only or jv in _NO_VOL_JOURNALS:
        st["issue"] = ABSENT
    elif _ev_state:
        st["issue"] = _ev_state
    else:
        st["issue"] = MISSING

    # —— 关键词: 主项必须是原文语种的关键词行; auto 推定词与英文行都不算主项 ——
    # 注意 auto 词本身不能作为"原文有行"的证据 —— 它正是"没行"时从标题造出来的。
    auto_kw = m.get("keywords_source") == "auto"
    kw_lines = [ln for ln in text.split("\n") if _KW_LABEL.search(ln)]
    if m.get("keywords") and not auto_kw:
        st["keywords"] = PRESENT
    elif _lang_en and (m.get("keywords_en") or []):
        st["keywords"] = PRESENT          # 英文文献: 英文关键词就是原文关键词
    elif kw_lines and lang in (u"日文", u"韩文") and not any(_doc_lang_hit(ln, lang)
                                                             for ln in kw_lines):
        st["keywords"] = ABSENT           # 只印了英文 KEYWORDS 行, 原文语种关键词确实没有
    elif kw_lines or m.get("keywords_lines"):
        st["keywords"] = MISSING          # 原文有原文语种的行, 却没解析成关键词
    else:
        st["keywords"] = ABSENT           # 全篇无关键词标签(auto 词只是推定, 不算原文有)

    # —— 摘要: 原文语种为主项; 英文顶替(abstract_from_en)当主项时按首页结构判无/未抽到 ——
    ab_val = str(_val("abstract") or "").strip()
    ab_src = ((m.get("abstract") or {}).get("confidence") or {}) if isinstance(m.get("abstract"), dict) else {}
    if ab_val and ab_src.get("source") != "abstract_en":
        st["abstract"] = PRESENT
    elif _ABS_LABEL.search(text):
        st["abstract"] = MISSING          # 原文印了摘要标签, 就是没抽出来
    else:
        st["abstract"] = _abstract_head_state(scan["p0"], m, lang)

    # —— 参考文献: 无标签且无方括号标记 = 原文无(年会概要集常见) ——
    if m.get("references"):
        st["references"] = PRESENT
    elif _REF_LABEL.search(text) or scan["ref_marks"]:
        st["references"] = MISSING
    else:
        st["references"] = ABSENT

    # —— 引文句/脚注(二存一): 整篇没有引证体系时算原文无 ——
    if m.get("citation_spans") or m.get("footnote_refs"):
        st["citation_spans"] = PRESENT
    elif st["references"] == ABSENT:
        st["citation_spans"] = ABSENT
    else:
        st["citation_spans"] = MISSING

    # —— 三类实体: entity 阶段跑过(键存在)才有资格判"原文无"; 否则未检测 ——
    fy = ner_lite_file(doc, ner_root)
    for k, kind in (("funding", "funding"), ("software", "software"), ("datasets", "dataset")):
        if m.get(k):
            st[k] = PRESENT
        elif k in m and not m.get(k):
            st[k] = ABSENT                # entity 阶段写了空列表 = 查过没有
        elif fy is not None:
            st[k] = PRESENT if any(r.get("kind") == kind for r in recs
                                   if isinstance(r, dict)) else ABSENT
        else:
            st[k] = UNKNOWN               # NER 从未跑过, 不能说原文没有
    return st


def qc_of(doc, out_dir=None, ner_root=None, run_state=None):
    """质检: 必抽项是否齐全。返回 issues/level/label，并附仅用于展示的 language。

    外挂一层: 卷/期若判成 ABSENT/UNKNOWN, 把**结构反证**一起带出来(volissue_evidence),
    否则「原文献无」只是程序自己的断言, 没法复核。

    run_state: gui_runs.jsonl 的最后一条记录(可选), 用于完整性闸门判阶段失败。
    """
    res = _qc_of(doc, out_dir, ner_root, run_state)
    try:
        pres = (res or {}).get("presence") or {}
        if pres.get("volume") in (ABSENT, UNKNOWN) or pres.get("issue") in (ABSENT, UNKNOWN):
            dd = os.path.join(out_dir or OUT, doc)
            _why = vol_issue_evidence(doc, dd)[1]
            if _why:
                res["volissue_evidence"] = _why
    except Exception:
        pass
    return res


# ==================== 文献类型(2026-12-08 A2, 与 QC 级别分离) ====================
# B-1 口径: level 只表达通过/待定/缺项; 类型由 doc_class/type_special 单独描述。
# 论文缺项该 bad 就 bad, 不再用 nonregular 洗白。
_EDITORIAL = re.compile(u"巻頭言|卷頭言|巻頭のことば|挨拶|編集後記|年頭所感|序文")
_DOC_CLASS_ZH = {
    "article": u"论文", "book_review": u"书评", "editorial": u"巻頭言/編集後記",
    "multi_abstract": u"多篇要旨集", "toc": u"目次", "cover": u"封面",
    "announcement": u"会告/案内", "magazine": u"杂志型刊物", "program": u"程序册",
}


def _field_value(x):
    return x.get("value") if isinstance(x, dict) else x


# ---- 完整性闸门 + 自动说明(2026-12-08 A2b, 移植自 c8fb875:240-278/470-544) ----
_PROC_NAME = re.compile(
    u"予稿集|要旨集|概要集|抄録集|講演集|講演論文集|学術大会|大会誌|年会|討論会|"
    u"シンポジウム|Proceedings of|Meeting Abstracts", re.I)
_MAIN_ENTITY = (("affiliations", u"机构"), ("funding", u"基金"),
                ("software", u"软件"), ("datasets", u"数据集"))


def _is_proc_name(v):
    return bool(str(v or "").strip() and _PROC_NAME.search(str(v)))


def _page_counts(dd):
    """unified/渲染/summary 三路页数。缺 pages 目录不算错。"""
    udir = os.path.join(dd, "unified")
    unified = summary = 0
    if os.path.isdir(udir):
        unified = len([f for f in os.listdir(udir) if re.match(r"page_\d+\.json$", f)])
        try:
            with io.open(os.path.join(udir, "_unified_summary.json"), encoding="utf-8") as fh:
                summary = int(json.load(fh).get("pages") or 0)
        except Exception:
            summary = 0
    pdir = os.path.join(dd, "pages")
    rendered = 0
    if os.path.isdir(pdir):
        rendered = len([f for f in os.listdir(pdir)
                        if re.match(r"page_\d+\.(?:jpg|jpeg|png)$", f, re.I)])
    return {"unified": unified, "rendered": rendered, "summary": summary}


def _channels_present(dd):
    raw = os.path.join(dd, "raw")
    return [ch for ch in ("mineru", "dots", "paddle")
            if os.path.isdir(os.path.join(raw, ch)) or os.path.isdir(os.path.join(raw, ch + "_api"))]


def integrity_of(doc, dd, meta=None, run_state=None):
    """完整性闸门: 页数/渠道/阶段。只拦「明显没处理完」, 不因单页或单渠道误伤。"""
    pc = _page_counts(dd)
    channels = _channels_present(dd)
    reasons = []
    if not os.path.isfile(os.path.join(dd, "metadata.json")):
        reasons.append(u"无 metadata.json")
    if pc["unified"] and pc["rendered"] and pc["unified"] != pc["rendered"]:
        reasons.append(u"页数不一致(%d/%d)" % (pc["unified"], pc["rendered"]))
    if pc["unified"] and pc["summary"] and pc["summary"] != pc["unified"]:
        reasons.append(u"summary 页数不一致(%d/%d)" % (pc["summary"], pc["unified"]))
    if not channels and not pc["unified"]:
        reasons.append(u"无 OCR 渠道产物")
    elif channels:
        # 2026-12-08 A2c: 部分渠道缺失(启用但没拿到) → 缺渠道。只对「已有渠道目录」的
        # 文档判断, 避免 raw/ 被清理的老产物被误报。
        try:
            import pipeline
            _miss = (pipeline.channel_status(dd) or {}).get("missing") or []
            if _miss:
                reasons.append(u"缺渠道:%s" % "/".join(_miss))
        except Exception:
            pass
    stages = {}
    entity_ok = None
    if isinstance(run_state, dict):
        stages = run_state.get("stages") or {}
        for k in ("refs", "frefs", "cspan", "front", "abs", "issue"):
            if stages.get(k) == "fail":
                reasons.append(u"阶段失败:%s" % k)
        if run_state.get("missing_channels") and not channels:
            reasons.append(u"缺渠道")
        if "entity" in stages:
            entity_ok = (stages.get("entity") == "ok")
    return {"ok": not reasons, "reasons": reasons, "pages": pc, "channels": channels,
            "stages": stages,
            "single_page": pc["unified"] == 1 and pc["rendered"] in (0, 1),
            "entity_ok": entity_ok}


def main_entity_present(pres):
    return any((pres or {}).get(k) == PRESENT for k, _zh in _MAIN_ENTITY)


def _auto_note_of(meta, pres, doc_class, integrity):
    """自动说明: 只描述 类型/absent/unknown/未完成, 不写 metadata.json。"""
    m = meta or {}
    pres = pres or {}
    integ = integrity or {}
    bits = []
    if doc_class and doc_class != "article":
        bits.append(u"◇ 类型：%s（非期刊论文）" % _DOC_CLASS_ZH.get(doc_class, doc_class))
    if integ and not integ.get("ok"):
        why = "、".join(integ.get("reasons") or []) or u"处理未完成"
        bits.append(u"⚠ 未完成：%s" % why)
    absent = [zh for k, zh in _MAIN_ENTITY if pres.get(k) == ABSENT]
    if absent:
        bits.append(u"○ 原文未见：%s" % "、".join(absent))
    if doc_class and doc_class != "article":
        if pres.get("references") == ABSENT:
            bits.append(u"○ 原文未见：参考文献")
        if pres.get("volume") == ABSENT and pres.get("issue") == ABSENT:
            bits.append(u"○ 原文未见：卷/期")
    _flags = set(m.get("quality_flags") or [])
    proc = ("journal_proceedings" in _flags) or _is_proc_name(_journal_value(m))
    if proc:
        if pres.get("journal") == ABSENT:
            bits.append(u"○ 原文未见：期刊（講演概要集）")
        if pres.get("volume") == ABSENT and pres.get("issue") == ABSENT \
                and u"○ 原文未见：卷/期" not in bits:
            bits.append(u"○ 原文未见：卷/期（講演概要集）")
    if pres.get("abstract") == ABSENT and str(_field_value(m.get("abstract_en")) or "").strip():
        bits.append(u"○ 原文仅英文摘要")
    if pres.get("keywords") == ABSENT and (m.get("keywords_en") or []):
        bits.append(u"○ 原文仅英文关键词")
    if integ.get("single_page"):
        present = [zh for k, zh in _MAIN_ENTITY if pres.get(k) == PRESENT]
        if present:
            bits.append(u"○ 单页文献；主要实体：%s" % "、".join(present))
            if (pres.get("journal") == ABSENT
                    or (pres.get("volume") == ABSENT and pres.get("issue") == ABSENT)
                    or pres.get("year") == UNKNOWN or pres.get("pages") == UNKNOWN):
                bits.append(u"○ 单页文献；书目信息原文未见/未检测")
        elif integ.get("entity_ok") is False:
            bits.append(u"? 单页未见主要实体")
        elif integ.get("entity_ok") is None:
            bits.append(u"? 单页实体未检测")
    out, seen = [], set()
    for b in bits:
        if b not in seen:
            seen.add(b)
            out.append(b)
    return u"；".join(out)


def doc_class_of(doc, dd, meta, scan=None):
    """文献类型: 优先 metadata.document_type(抽取层已判), 再补書評/巻頭言两类版面。"""
    dt = str((meta or {}).get("document_type") or "article")
    if dt != "article":
        return dt
    if _book_review(dd):
        return "book_review"
    title = str(_field_value((meta or {}).get("title")) or "")
    first = (scan or {}).get("text") or ""
    if _EDITORIAL.search(title + "\n" + first[:800]):
        return "editorial"
    return "article"


def _qc_of(doc, out_dir=None, ner_root=None, run_state=None):
    """质检: 必抽项是否齐全。返回 issues/level/label + doc_class/type_special/auto_note。

    out_dir / ner_root 可覆盖(归档预览时传 archive/<doc>/out 之类);
    缺省走工作区, 与 GUI 表格里那一列同一份实现。

    2026-12-08 A2: 类型与级别分离 —— level ∈ {"", warn, bad, novol};
    类型见 doc_class/type_special, 不再有 nonregular 级别。
    A2b: 增加完整性闸门(integrity_of)与自动说明(auto_note)。
    """
    out_dir = out_dir or OUT
    ner_root = ner_root or NER_ROOT
    dd = os.path.join(out_dir, doc)
    lang = language_of(doc, dd)
    miss = []
    mfp = os.path.join(dd, "metadata.json")
    m = {}
    if os.path.isfile(mfp):
        try:
            m = json.load(io.open(mfp, encoding="utf-8")) or {}
        except Exception:
            return {"issues": ["metadata.json 解析失败"], "level": "bad",
                    "label": "\u2718 产物损坏", "language": lang,
                    "doc_class": "unknown", "type_special": False}
    else:
        return {"issues": ["无 metadata.json"], "level": "bad",
                "label": "\u2718 无元数据", "language": lang,
                "doc_class": "unknown", "type_special": False}

    scan = _doc_scan(doc, dd)
    doc_class = doc_class_of(doc, dd, m, scan)
    integrity = integrity_of(doc, dd, m, run_state)
    if integrity.get("entity_ok") is None and ner_lite_file(doc, ner_root):
        integrity["entity_ok"] = True

    # 2026-11-26: 判定改由 presence 三态驱动 —— ABSENT(原文无)不再算缺项,
    # MISSING(未抽到)才是缺项。旧口径的"非空即过"与若干逐项豁免都收进 presence_of。
    pres = presence_of(doc, dd, m, ner_root, lang)
    miss = [zh for key, zh in QC_REQUIRED if pres.get(key) == MISSING]

    def pack(level, label, issues=None):
        if doc_class != "article":
            label = u"%s · %s" % (label, _DOC_CLASS_ZH.get(doc_class, doc_class))
        return {"issues": list(issues or []), "level": level, "presence": pres,
                "label": label, "language": lang,
                "doc_class": doc_class, "type_special": doc_class != "article",
                "integrity": integrity,
                "auto_note": _auto_note_of(m, pres, doc_class, integrity)}

    # 完整性闸门: 页数/渠道/阶段明显没处理完 → 待定, 不硬判 bad(A2b)
    if not integrity.get("ok"):
        return pack("warn", u"? 未完成（%s）" % (
            "、".join(integrity.get("reasons") or [u"处理未完成"])))
    # 书评没有论文摘要/关键词: 只在首页明确印出书籍四要素时结构性豁免。
    if _book_review(dd):
        for zh in ("关键词", "摘要"):
            if zh in miss:
                miss.remove(zh)
    # 正文 / 引文句与脚注(二存一): 与查看器同口径, 由 presence 给状态
    if pres.get("body") == MISSING:
        miss.append("正文")
    if pres.get("citation_spans") == MISSING:
        miss.append("引文句/脚注")

    if not miss:
        # 三类实体"Ner 从未跑过"不算缺项、也不算通过: 单列 warn(待定), 不进准确率分母
        unk = [k for k in ("funding", "software", "datasets") if pres.get(k) == UNKNOWN]
        if unk:
            return pack("warn", u"? 待定 %d 类实体未检测" % len(unk))
        # A2b 单页闸门: 实体阶段确认跑过且四类全无 → 待定, 不直接判通过
        if integrity.get("single_page") and not main_entity_present(pres) \
                and integrity.get("entity_ok") is True:
            return pack("warn", u"? 单页未见主要实体")
        return pack("", u"\u2714")
    # A2: 类型不参与级别。非论文版面(講演概要/目次/書評/巻頭言…)的 doc_class/type_special
    # 已随返回值给出; 缺项该 bad 就 bad, 不再用 nonregular 洗白。
    # 免卷期刊第三档(2026-11-17 用户拍板): 「국방과 보안」为国防部杂志型刊物, 按通卷
    # 编号, 原文整批不印卷期(2023-2025 连续区间 ~70 篇 + 页图目检实证, 同族 PDR/세종대
    # 系连投稿历程行也缺)。强结构证据 = 刊名匹配 + 出版年已由投稿历程脚注填出——
    # 证明确系该刊体例而非抽取失败。缺项仅限卷/期时不记 bad, 标 "novol"(GUI 紫标)。
    if set(miss) <= set((u"卷", u"期")) and _journal_value(m) in _NO_VOL_JOURNALS \
            and (m.get("year") or {}).get("value"):
        return pack("novol", u"◆ 免卷期刊(原文不印卷期)", miss)
    head = "/".join(miss[:4]) + ("…" if len(miss) > 4 else "")
    return pack("bad", "\u2718 %d 项 %s" % (len(miss), head), miss)
