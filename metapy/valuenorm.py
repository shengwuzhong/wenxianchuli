# -*- coding: utf-8 -*-
"""值形态统一层（T-20261202-JP-VALUE-NORM）。

目标：只改「同一个值的写法」，不改「抽到什么」。四类：

  affiliations  去编号/会员标记/语言重复/简介句, 合并被 ** 连写的机构, 去重
  authors       去姓名上的上标/符号, 去重（拉丁名不拆、日文姓名顺序不动）
  keywords      去序号/项目符号/标签残留/纯标点项, 去重（不改变切分粒度）
  references    逐条统一为 8 字段对象（raw/authors/year/title/journal/volume/issue/pages/doi）

原则：
  * 幂等：clean(clean(x)) == clean(x)；
  * 只删装饰, 不删内容 —— 判定不了的（正文词混入、条数不足）一律留给抽取层；
  * 空值不制造：清洗后为空列表时保留空列表，不写 None。

用法：
  from metapy.valuenorm import apply_values
  meta, changed = apply_values(meta)
"""
import re
import unicodedata

# 会员/脚注标记（作者名、机构名两侧的装饰）
_MARK = u"○●◎◯★☆＊*†‡※◇◆"
_MARK_EDGE = re.compile(u"^[\\s" + _MARK + u"\\d¹²³⁴⁵⁶⁷⁸⁹]+|[" + _MARK + u"\\s]+$")
_NUM_PREFIX = re.compile(u"^\\s*(?:[0-9０-９]{1,2}|[①-⑳])\\s*[)）.．、:：]\\s*")
_BULLET = re.compile(u"^\\s*[■□▪▫●○◆◇★☆・\\-–—]+\\s*")
# 纯标签项（关键词数组里被误当词条）
_KW_LABEL = re.compile(u"^\\s*[（(]?\\s*(?:key\\s*words?|keywords?|キーワード|キー\\s*ワード|"
                       u"索引用語|索引語|用語)\\s*[)）]?\\s*[:：]?\\s*$", re.I)
# 注意：不剥圆括号 —— '人工筋 (artificial muscle)' 的右括号是词条的一部分，
# 剥掉会把 107 篇关键词改成残词（2026-12-02 抽检发现）。
_KW_DECOR = re.compile(u"^[\\s\\-–—・。、，,.;；:：/|]+"
                       u"|[\\s\\-–—・。，,.;；:：/|]+$")
_AND_ONLY = re.compile(u"^\\s*(?:and|&|または|及び|および)\\s*$", re.I)
_KANA_CJK = re.compile(u"[\\u3040-\\u30ff\\u4e00-\\u9fff]")
_LATIN = re.compile(u"[A-Za-z]")
_BIO = re.compile(u"(です|ます|である|とした|行った|行う|検討した|報告する|勤務|所属する|"
                  u"研究員|教頭|主任|工学修士|農学修士|博士)")
# 机构之间被 ** / ／ 连写（'立命館高校 **京都地学教育研究会'）
_AFF_SPLIT = re.compile(u"\\s*(?:\\*\\*|／|/)\\s*")
_AFF_TAIL = re.compile(u"[,，、]?\\s*(?:and|&)\\s*$", re.I)

_REF_KEYS = ("raw", "authors", "year", "title", "journal", "volume", "issue", "pages", "doi")


def _fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》"
                  u"“”\"'’‘*＊#＃]+", "", s)


def _clean_marks(s):
    s = str(s or "").strip()
    for _ in range(3):
        t = _MARK_EDGE.sub("", s).strip()
        if t == s:
            break
        s = t
    return s


def clean_affiliations(items):
    """机构数组 → 去编号/标记/重复/简介句；返回新列表（保持原顺序）。"""
    src = [str(x).strip() for x in (items or []) if str(x).strip()]
    out = []
    for s in src:
        s = _NUM_PREFIX.sub("", s)
        s = _BULLET.sub("", s)
        # 会员标记后粘着人名：'オークマ株式会社 ○松下哲也' → 取标记前
        m = re.search(u"[○●◎◯]", s)
        if m and m.start() > 1 and len(s[m.start() + 1:]) <= 12:
            s = s[:m.start()]
        s = _AFF_TAIL.sub("", s)
        for part in _AFF_SPLIT.split(s):
            part = _clean_marks(part)
            if part:
                out.append(part)
    has_cjk = any(_KANA_CJK.search(x) for x in out)
    n_cjk = sum(1 for x in out if _KANA_CJK.search(x))
    n_lat = len(out) - n_cjk
    # 语言重复：仅当英/日条目数 1:1 时才视为同一机构的双语副本
    # （02729 只有 1 条日文会议头 + 2 条英文机构，无差别丢弃会把真机构删光）
    pair_drop = has_cjk and n_lat and n_lat <= n_cjk
    res = []
    for s in out:
        if pair_drop and not _KANA_CJK.search(s):
            continue
        # 简介/人物说明句（'…主任研究員工学修士。'）
        if len(s) > 18 and (s.endswith(u"。") or _BIO.search(s)):
            continue
        res.append(s)
    seen, fin = set(), []
    for s in res:
        k = _fold(s)
        if not k or k in seen:
            continue
        seen.add(k)
        fin.append(s)
    # 清洗后为空但原本有值 -> 保留原样：存在性口径下"有值"比"干净的空"重要
    return fin or src


def clean_authors(authors):
    """作者数组（dict 或 str）→ 去姓名标记/上标/重复；拉丁名与日文顺序不动。"""
    out, changed = [], False
    for a in (authors or []):
        if isinstance(a, dict):
            d = dict(a)
            name = _clean_marks(d.get("name"))
            if name != (d.get("name") or ""):
                changed = True
            if name:
                d["name"] = name
            if d.get("name_key"):
                nk = _clean_marks(d.get("name_key"))
                if nk != d.get("name_key"):
                    d["name_key"] = nk
                    changed = True
            out.append(d)
        else:
            name = _clean_marks(a)
            if name != str(a or ""):
                changed = True
            if name:
                out.append(name)
    seen, fin = set(), []
    for a in out:
        key = a.get("name") if isinstance(a, dict) else a
        k = _fold(key)
        if not k or k in seen:
            changed = True
            continue
        seen.add(k)
        fin.append(a)
    return fin, changed


def clean_keywords(items):
    """关键词数组 → 去序号/项目符号/标签项/纯标点项/重复；不改变切分粒度。"""
    out = []
    for x in (items or []):
        s = str(x if not isinstance(x, dict) else (x.get("text") or x.get("name") or "")).strip()
        if not s:
            continue
        s = _NUM_PREFIX.sub("", s)
        s = _BULLET.sub("", s)
        s = _KW_DECOR.sub("", s).strip()
        if not s or _KW_LABEL.match(s) or _AND_ONLY.match(s):
            continue
        if not (_KANA_CJK.search(s) or _LATIN.search(s) or s.isdigit()):
            continue
        out.append(s)
    seen, fin = set(), []
    for s in out:
        k = _fold(s)
        if not k or k in seen:
            continue
        seen.add(k)
        fin.append(s)
    # 全部被判别为标签/纯标点时保留原样，避免把关键词整段清空
    src = [str(x) for x in (items or []) if str(x).strip()]
    return fin or src


def clean_references(refs):
    """参考文献 → 对象形态；字符串条目包成 {raw: ...}，authors 统一为数组。

    不补 null 字段：存量条目已有自己的字段集，凭空补 8 个键只会制造 1500+ 篇
    无意义改写（实测），缺字段由消费方 .get 兜底。
    """
    out, changed = [], False
    for r in (refs or []):
        if isinstance(r, dict):
            d = dict(r)
            raw = d.get("raw")
            if raw is not None:
                raw2 = str(raw).strip()
                if raw2 != raw:
                    d["raw"] = raw2
                    changed = True
            au = d.get("authors")
            if au is not None and not isinstance(au, list):
                d["authors"] = [au] if au else []
                changed = True
            out.append(d)
        else:
            s = str(r or "").strip()
            if not s:
                continue
            d = {"raw": s, "authors": []}
            for k in _REF_KEYS[2:]:
                d[k] = None
            out.append(d)
            changed = True
    return out, changed


def apply_values(meta):
    """就地风格地返回 (新 meta 副本, 变更字段列表)；幂等。"""
    import copy
    out = copy.deepcopy(meta)
    changed = []
    if isinstance(out.get("affiliations"), list):
        new = clean_affiliations(out["affiliations"])
        if new != out["affiliations"]:
            out["affiliations"] = new
            changed.append("affiliations")
    if isinstance(out.get("authors"), list):
        new, ch = clean_authors(out["authors"])
        if ch or new != out["authors"]:
            out["authors"] = new
            changed.append("authors")
    if isinstance(out.get("keywords"), list):
        new = clean_keywords(out["keywords"])
        if new != out["keywords"]:
            out["keywords"] = new
            changed.append("keywords")
    if isinstance(out.get("references"), list):
        new, ch = clean_references(out["references"])
        if ch or new != out["references"]:
            out["references"] = new
            changed.append("references")
    return out, changed
