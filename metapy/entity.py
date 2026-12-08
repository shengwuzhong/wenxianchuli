# -*- coding: utf-8 -*-
r"""M6 实体补全层 (--stage entity): 正文(body) + 基金/软件/数据集(规则词典降级, 可空)。

职责(与 ner_lite.py 分工):
  - ner_lite.py = LLM 提名 + 程序定位(开放词表, 需 KCI_LLM_KEY)。
  - 本模块 = 纯规则兜底 + 规则/LLM 合并；唯一实体产物仍为 ner_lite.json，并同步 metadata 三键。
  - 审计记录 unified/commit/prompt/model/时间；旧输入、空输入或部分失败不得据此判“确认无”。

契约:
  ① body: unified 层非 in_ref 页 Text 块按阅读序拼接(剔跨页头/栏外竖条/页眉页脚/页码), 干净纯文本。
  ② funding: 资助声明句 → 机构 + 课题号(括号内编号/JSPS 科研費/교내연구비/本研究は…支援等)。
     证据闸门同 ner_lite: 每条 entity 带 evidence_span(原文切片), 折叠核对在源块内才收。
  ③ software: 闭合词典(SPSS/R/Stata/Python/AMOS/SAS/MATLAB 等) + 版本号右向外延。
  ④ datasets: 闭合词典(GenBank/PDB/UniProt/NCBI/TCGA/GBIF/Protein Data Bank 等) + 链接外延。
  ⑤ 三键均可能为空列表; 不碰 unify/m3; 只读 unified, 写唯一实体产物、metadata.json 与审计。

用法: python metadata.py <doc> --stage entity
"""
import os, re, io, json, datetime, collections, unicodedata
import glob, hashlib, subprocess

from .common import (_fold, _foldv, load_audit, save_audit, CONTENT_TYPES, STRUCT_TYPES,
                     _is_margin, _content_blocks, _col_of, _col_blocks, _line_h,
                     ROOT, YEAR_RE, YEAR_OK, KW_LINE)

try:                        # crossproc 与 metapy/ 同级（仓库根）
    from crossproc import no_window_kwargs
except ImportError:         # 极端情况（只把 metapy/ 放进 sys.path）：退化成等价内联实现
    def no_window_kwargs():
        return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}

# ================= 闭合词典(追加制) =================

# 软件: 名称 -> 别名/大小写无关匹配键(全部小写)
_SOFTWARE_DICT = {
    "SPSS": ["spss", "pasw"],
    "R": ["r", "r-project"],
    "RStudio": ["rstudio"],
    "Stata": ["stata"],
    "SAS": ["sas"],
    "Python": ["python"],
    "NumPy": ["numpy"],
    "SciPy": ["scipy"],
    "pandas": ["pandas"],
    "scikit-learn": ["scikit-learn"],
    "Matplotlib": ["matplotlib"],
    "MATLAB": ["matlab"],
    "AMOS": ["amos"],
    "Mplus": ["mplus"],
    "GraphPad Prism": ["graphpad", "prism"],
    "ImageJ": ["imagej", "fiji"],
    "OpenCV": ["opencv"],
    "TensorFlow": ["tensorflow"],
    "PyTorch": ["pytorch"],
    "EndNote": ["endnote"],
    "Excel": ["excel"],
    "ArcGIS": ["arcgis"],
    "ANSYS": ["ansys"],
    "COMSOL": ["comsol"],
    "ChemDraw": ["chemdraw"],
    "BLAST": ["blast"],
    "MEGA": ["mega"],
    "VASP": ["vasp"],
    "Gaussian": ["gaussian"],
    "LAMMPS": ["lammps"],
    # 日文文献/国内学会常用(软件名 + 日文写法/厂商写法)
    "JMP": ["jmp"],
    "EZR": ["ezr"],
    "4 Steps エクセル統計": ["エクセル統計", "4 steps"],
    "GSAS": ["gsas"],
    "Z-Rietveld": ["z-rietveld"],
    "LabSolutions": ["labsolutions"],
    "SPW": ["spw"],
    "Origin": ["originpro", "originlab"],
    "KaleidaGraph": ["kaleidagraph"],
    "Photoshop": ["photoshop"],
    "Illustrator": ["illustrator"],
    "QGIS": ["qgis"],
    "Metashape": ["metashape", "photoscan"],
    "SfM": ["agisoft"],
}

# 短名/易假阳性词: 需在附近出现软件语句境才收(避免 'PLA2R' / 'R2019-073' 类误命中)
_SOFTWARE_CTX = {
    "R": re.compile(u"ソフト|統計|解析|パッケージ|version|ver\\.|を用い|使用|cran|rstudio", re.I),
}

# 数据集/资料库: 名称 -> 别名
_DATASET_DICT = {
    "GenBank": ["genbank", "ddbj/embl/genbank"],
    "PDB": ["pdb", "protein data bank", "pdbj"],
    "UniProt": ["uniprot", "uniprotkb", "swiss-prot"],
    "NCBI": ["ncbi"],
    "DDBJ": ["ddbj"],
    "EMBL-EBI": ["embl", "ebi", "ena"],
    "TCGA": ["tcga", "the cancer genome atlas"],
    "GEO": ["gene expression omnibus"],
    "KEGG": ["kegg"],
    "GO": ["gene ontology"],
    "dbSNP": ["dbsnp"],
    "ClinVar": ["clinvar"],
    "HGMD": ["hgmd"],
    "GBIF": ["gbif"],
    "Kaggle": ["kaggle"],
    "ImageNet": ["imagenet"],
    "COCO": ["ms-coco", "coco dataset"],
    "JPND": ["jpnd"],
    # 2026-12-01[T-20261202-JP-DATASET-RECALL] 日文语料里高频、但旧词典没有的统计/数据库名
    "E-Stat": ["e-stat"],
    "Webcat Plus": ["webcat plus"],
    "JCPDS": ["jcpds"],
    "農林業センサス": ["農林業センサス"],
    "就業構造基本調査": ["就業構造基本調査"],
    "国勢調査": ["国勢調査"],
}

# 2026-12-01[T-20261202-JP-DATASET-RECALL] 统计·调查资料不是「固有名」，只能按**类别后缀**认:
# 白書/年報/統計書/センサス/地形図/調査報告書/統計データ/研究集録/実態調査/統計調査(70 个 gold
# 正例里 33 个漏抽, 绝大多数是这类"资料名")。要求 ±40 字内有数据上下文, 否则正文里随便提到的
# 「調査結果」也会被当成数据集(实测: 无上下文守卫时 FP 20/49)。
# 2026-12-02[T-20261202-JP-DATASET-RECALL-2] 后缀分强弱：
#   强后缀本身就是「资料类型」（白書/年報/統計書/センサス/地形図…），不需要上下文；
#   弱后缀（データベース）必须是「用了某库」语境，否则正文里随口一句「データベースとは」会被收。
_DATASET_SUFFIX_STRONG = re.compile(
    u"[『「]?([\u4e00-\u9fff\u30a1-\u30f6A-Za-z0-9・\-ー\s]{2,28}?"
    u"(?:白書|年報|統計書|統計要覧|センサス|地形図|調査報告書|統計データ|研究集録|"
    u"実態調査|統計調査|データブック))")
_DATASET_SUFFIX_WEAK = re.compile(
    u"[『「]?([\u4e00-\u9fff\u30a1-\u30f6A-Za-z0-9・\-ー\s]{2,28}?"
    u"(?:データベース|データバンク))")
_DATASET_CTX = re.compile(u"統計|データ|観測|調査|集計|出典|引用|年報|報告|値|資料|収録|登録|件")
# 机构名只有跟「统计/数据/观测/调查」共现时才算数据来源(気象庁/国土地理院 本身是机关, 不是数据集)
_DATASET_ORG = (u"気象庁", u"国土地理院", u"海上保安庁", u"総務省統計局")
_DATASET_ORG_CTX = re.compile(u"データ|統計|資料|記録|数値|値")

# 基金: 资助声明触发词(命中后取整句或就近提取机构/编号)
_FUNDING_TRIGGER = re.compile(
    u"(本\\s*研\\s*究|이\\s*논\\s*문|이\\s*연\\s*구|본\\s*연\\s*구|本\\s*研\\s*究)\\s*"
    u"(?:는|은|은\\s*|이\\s*|は)?"
    u"(?:.*?)(?:의\\s*|의\\s*지원|지원을\\s*받아|의\\s*연구비|연구비|"
    u"지원\\s*에\\s*의해|지원\\s*받|지원\\s*을|の\\s*支援|の\\s*助成|助成|"
    u"JSPS|科研費|科学研究費|文部科学省|日本学術振興会|National\\s+Research\\s+Foundation|"
    u"한국연구재단|NRF|National\\s+Science\\s+Foundation|NSF|"
    u"Grant\\s+Number|grant\\s+number|Grant\\s+No|이\\s*연구는)", re.I)

# 日文致谢动词: 必须与机构/项目/编号共现(单独出现只当作普通正文, 不入库)
_ACK = re.compile(u"助成|研究助成|支援|研究費|補助金|交付|grant|funded|supported", re.I)

# 基金项目名(日文常见写法; 无机构名时作实体主干)
_FUNDING_PROGRAM = re.compile(
    u"科学研究費助成事業|科学研究費補助金|科学研究費|科研費|KAKENHI|学術研究助成基金|"
    u"特別研究員奨励費|科学技術振興機構|国立研究開発法人|GteX|GX\\s*技術創出事業|"
    u"基盤研究\\s*\\(?[SABC]\\)?|若手研究|挑戦的研究|厚生労働科学研究|"
    # 2026-12-01 补英文致谢(全库 45 篇英文致谢中 20 篇 funding 为空, 见
    # coordination/eval/negative50/README.md): "This work was supported by
    # Grant-in-Aid for Scientific Research (C) from the Ministry of Education" 这类
    # 句子原先只命中 _ACK(supported) 而没有机构/项目/编号, 被当普通正文丢弃。
    u"Grants?[\\s-]*in[\\s-]*Aid(?:\\s+for\\s+Scientific\\s+Research)?|"
    u"JSPS\\s+KAKENHI(?:\\s+Grant(?:\\s+Number)?)?|KAKENHI\\s+Grant(?:\\s+Number)?|"
    u"(?:Research|Science)\\s+Fellowship",
    re.I)

# 基金编号模式(强约束优先: 科研費 JP / JST JPMJ / 奨励費 22J / 課題番号 / NRF)
_FUNDING_NO_STRICT = re.compile(
    r"JP\d{2}[A-Z]{1,2}\d{4,}"
    r"|JPMJ[A-Z0-9]{4,}"
    r"|(?<![0-9A-Za-z])\d{2}[A-Z]\d{4,}(?![0-9A-Za-z])"
    r"|(?:課題番号|課題\s*No\.?)[：:\s]*([0-9]{2,}[A-Z0-9\-]{3,})"
    r"|(?:NRF|JSPS|KAKENHI|KAKEN)[\s\-]*[0-9][A-Z0-9\-]{3,}", re.I)

# 基金编号模式(兜底: 括号内课题号 / No. 编号)
_FUNDING_NO = re.compile(
    # 2026-12-01: 排除纯年份括号 —— 英文致谢里 "(1979)"/"(2013)" 常是年份, 原先被当课题号,
    # 造成 funding 误报(neg50 实测 01291/00518 两例)。
    r"\((?!\s*(?:19|20)\d{2}\s*\))(?:NRF|JSPS|KAKENHI|Grant|No\.?|과제번호|사업번호|課題番号)?"
    r"\s*[A-Z0-9][A-Z0-9\-\./]{2,}\s*\)"
    # 2026-12-01: 英文课题号常带字母前缀('grant-in-aid for Scientific Research (No. C20590829)')
    r"|(?:No\.|\bNo\b)\s*[A-Z]?[0-9][A-Z0-9\-\./]{3,}", re.I)

# 基金机构词典(闭合)
_FUNDING_AGENCY = re.compile(
    u"한국연구재단|교육부|과학기술정보통신부|미래창조과학부|농림축산식품부|보건복지부|"
    u"National\\s+Research\\s+Foundation|Korea\\s+Research\\s+Foundation|"
    u"日本学術振興会|文部科学省|科学技術振興機構|JST|JSPS|科研費|科学研究費|"
    u"厚生労働省|農林水産省|経済産業省|環境省|内閣府|総務省|"
    u"日本医療研究開発機構|AMED|新エネルギー・産業技術総合開発機構|NEDO|"
    u"National\\s+Science\\s+Foundation|NSF|National\\s+Institutes\\s+of\\s+Health|NIH|"
    u"European\\s+Research\\s+Council|ERC|Wellcome\\s+Trust|"
    # 2026-12-01 补英文致谢机构别名(同上): MEXT/Ministry of Education 是日文英文致谢里
    # 最常见的资助方, 原词典只有「文部科学省」, 英文写法一律漏掉。
    u"Ministry\\s+of\\s+Education(?:\\s*,\\s*(?:Culture\\s*,\\s*Sports\\s*,\\s*Science\\s+and\\s+Technology|"
    u"Science\\s+and\\s+Technology))?|\\bMEXT\\b|National\\s+Science\\s+Council|\\bNSC\\b|"
    u"\\bDFG\\b|\\bANR\\b|\\bEPSRC\\b|\\bBBSRC\\b|"
    # 2026-12-01: 中文/中国基金在英文致谢里也常见("supported by the National Natural
    # Science Foundation of China (No. 21276217)"), 原词典只有英文 NSF。
    u"国家自然科学基金|National\\s+Natural\\s+Science\\s+Foundation(?:\\s+of\\s+China)?|\\bNSFC\\b|"
    u"国家重点研发计划|National\\s+Key\\s+R\\s*&\\s*D\\s+Program|"
    u"교내연구비|교내\\s*연구비|校内\\s*研究費", re.I)


# ================= 块加载(口径同 ner_lite.load_blocks) =================

def load_body_blocks(doc, out_root, include_ref=False, types=None):
    """正文块: unified 取 Text/Footnote, 剔文献页/跨页头/栏外竖条。返回 [(page, uid, text, box)]。

    include_ref=True 时额外收 in_ref 页的 Text/Footnote(块标记 in_ref), 供基金抽取用:
    日文「謝辞」常与文献表同页而被整页判成 literature, 但 ack 句仍在(不参与 body)。
    types 可放宽块类型(如加 Caption), 仅软件/数据集抽取用; body 另行重建, 不受影响。
    """
    udir = os.path.join(out_root, doc, "unified")
    types = types or CONTENT_TYPES
    blocks = []
    for f in sorted(os.listdir(udir)):
        m = re.match(r"page_(\d+)\.json$", f)
        if not m:
            continue
        j = json.load(io.open(os.path.join(udir, f), encoding="utf-8"))
        in_ref = bool(j.get("in_ref"))
        if in_ref and not include_ref:
            continue
        W = j.get("w") or 0
        for u in j.get("unified") or []:
            if u.get("type") not in types:
                continue
            # role 只有 head/tail 两种(全库 550/472): head 是被合并走的碎片(内容已并入
            # merged_into 指向的块), tail 是缝合后的成品块。原先"有 role 就跳过"会把
            # tail 一起丢掉 —— 全库 472 个成品块、2025_1 单篇丢 21 段 9607 字正文。
            if (u.get("cross_page") or {}).get("role") == "head":
                continue
            if _is_margin(u, W):
                continue
            t = (u.get("main_text") or "").strip()
            if not t:
                continue
            blocks.append({"page": u.get("page"), "uid": u.get("uid"),
                           "type": u.get("type"), "text": t, "box": u.get("box"),
                           "in_ref": in_ref})
    return blocks


# 首页 front matter 信号: 作者上标标记/邮箱/机构脚注行(^{N} 起) — 正文应剔除
# 作者区带 '$ ^{1,2} $' LaTeX 上标; 机构区带 '^{1} ' 前缀(作者-机构对应脚注)
_FRONT_NOISE = re.compile(r"^\s*(\\^\\{\\d|\^{2,}\d|E-mail|\\$\\s*\\^\\{|\\*\\s*E-mail)", re.I)
_AUTHOR_ZONE = re.compile(r"\$\s*\^\{")



_MASTHEAD_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")


def _is_masthead(line, journal):
    """行是否为刊头/页脚(刊名 + 年份 + 卷期): '診断病理 2025, 42 (2)'。

    只在已知刊名(journal)时生效, 且整行必须很短 —— 正文引用里出现刊名不会命中。
    _doc_heads 的 running 头检测按"跨页重复"工作, 单页文档或每页刊期相同的刊物
    检测不出来(42_185/42_93 实证), 这里用刊名兜底。
    """
    line = (line or "").strip()
    j = (journal or "").strip()
    if not j or len(line) > 40:
        return False
    # 允许页码前缀: '106 診断病理 2025, 42 (2)' 也是刊头行
    if not re.match(r"^\s*(?:\d{1,4}\s+)?%s" % re.escape(j[:max(2, min(len(j), 8))]), line):
        return False
    return bool(_MASTHEAD_YEAR.search(line)) and bool(re.search(r"\d+\s*[（(]\s*\d+", line))


def _is_front_matter(t):
    """判定整块为首页 front matter(作者区/机构脚注区): 含 LaTeX 上标 '$ ^{..} $' 或机构 '^{N} ' 前缀。"""
    if _AUTHOR_ZONE.search(t):
        return True
    # 机构脚注: 首行以 ^{N} 开头(允许前导空格, 如 '^{1} フォーネスライフ株式会社：...')
    lines = [ln.strip() for ln in t.split("\n") if ln.strip()]
    return bool(lines) and bool(re.match(r"^\^\{\d+\}", lines[0]))


def _dedup_abstract(meta, body, armed=False):
    """落盘断言：abstract/abstract_en 不得与正文块逐字相同。

    2026-12-02[T-20261202-JP-BODYSTART] 24 篇 body=0 里 16 篇的摘要其实是正文
    （C 类：摘要起点落在緒言/結果段上；或英文摘要顺阅读序把整篇正文吞进来）。
    判据：折叠后 abstract ⊆ body，或与 body 重合度 >=0.9 → 判为非摘要，清空并记 basis。
    宁可空（quality_flags 会出 abstract_missing），也不要错 —— 摘要里的参考文献片段
    会污染引用解析。

    **只在 armed 时生效**（= 走的是 in_ref 回退路径且找到正文起点标记）。
    不能用它做全库清理：实测全库 2270 篇里 **1499 篇**的 abstract 本来就包含在 body 内
    （常规版式下 body 从首页摘要段起算），无条件清空会毁掉三分之二的摘要。

    返回被清空的字段数。
    """
    if not armed:
        return 0
    from .common import _fold
    import difflib
    fb = _fold(body or "")
    if len(fb) < 40:
        return 0
    n = 0
    for key in ("abstract", "abstract_en"):
        v = meta.get(key)
        if not isinstance(v, dict):
            continue
        fa = _fold(v.get("value") or "")
        if len(fa) < 40:
            continue
        dup = fa in fb or (len(fa) >= 120 and
                           difflib.SequenceMatcher(None, fa, fb).quick_ratio() >= 0.9)
        if not dup:
            continue
        meta[key] = {"value": None, "page": v.get("page"), "box": v.get("box"),
                     "confidence": {"level": "empty", "source": "regex",
                                    "basis": "与正文块逐字相同，判为非摘要"
                                             "(T-20261202-JP-BODYSTART)"}}
        n += 1
    return n


def _build_body(blocks, pdata, doc, out_root):
    """兼容入口：只返回正文串。"""
    return _build_body_detail(blocks, pdata, doc, out_root)[0]


def _build_body_detail(blocks, pdata, doc, out_root):
    """正文拼接: 页内按阅读序(栏→y→x), 页间按页序。仅取 Text 块(剔 Footnote=脚注属参考文献/注释实体),
    剔除页眉页脚/页码/运行头/首页作者机构脚注等 front matter。

    2026-12-02[T-20261202-JP-BODYSTART] 两级策略（对应 body0_cause.csv 的 B/C 两类）：

      ① 常规路径：只取**非 in_ref 页**。与改造前逐字节一致，全库已有正文的篇不受影响。
      ② 回退路径：若①产出为空，而本页被整页判成 in_ref（文献区起点误判在页顶），
         则把 in_ref 页也纳入，但**截断到文献区第一块之前**——用 `metadata.references`
         的 (page, uid) 定位真实文献起点（比按行文本猜"是不是文献条目"可靠）。
         同时：块内出现 `【緒言】/1. はじめに` 等正文起点标记时，从该标记处切开，
         丢掉标记之前的标题/著者/Email（日文予稿常把三者塞进同一个 Text 块）。

    实测 24 篇 body=0 的短文档**全部**是 `in_ref=True` 卡住了①，unified 里正文齐备。
    """
    doc_dir = os.path.join(out_root, doc)
    pages = sorted(int(re.match(r"page_(\d+)\.json$", f).group(1))
                   for f in os.listdir(doc_dir + "/unified")
                   if re.match(r"page_\d+\.json$", f))
    pdata = {p: json.load(io.open(os.path.join(doc_dir, "unified", "page_%d.json" % p),
                                  encoding="utf-8")) for p in pages}
    from .common import _doc_heads, _clean_lines
    doc_heads = _doc_heads(pdata, pages)
    journal = ""
    meta = {}
    _mfp = os.path.join(doc_dir, "metadata.json")
    if os.path.isfile(_mfp):
        try:
            meta = json.load(io.open(_mfp, encoding="utf-8")) or {}
            journal = (meta.get("journal") or {}).get("value") or ""
        except Exception:
            journal = ""
    ref_cut = _ref_cut_point(pdata, pages, meta)
    # 拼版要旨集/目次页无正文，不许回退（A 类 5 篇里有 3 篇是 multi_abstract）
    allow_fallback = (meta.get("document_type") or "article") not in (
        "multi_abstract", "toc", "cover", "announcement", "program")

    def collect(use_ref_pages, cut, trim_front, skip=None):
        paras = []
        n_narr = 0          # 叙述段计数（回退路径的信号）
        has_mark = False    # 是否出现正文起点标记
        for p in pages:
            j = pdata[p]
            if j.get("in_ref") and not use_ref_pages:
                continue
            if cut is not None and p > cut[0]:
                continue          # 文献区起点之后的页整页跳过
            W = j.get("w") or 0
            # 夹具/极少数页缺 w：不做栏切分（原来 in_ref 页直接 continue，走不到这里）
            boundary = _page_col_boundary_local(j, W) if W else None
            # 关键词行不进正文(2026-11-26)。52_230725 的关键词块版面 y 排在「I. はじめに」
            # 之后、42_103/42_93 的关键词行夹在题录区, 都会混进 body。这条判据只看行文本,
            # 与版面无关, 零误删风险。
            # 注: 「首页正文起点之前一律跳过」的 cut-off 规则试过, 但双栏/通栏混排时会误删
            # 正文(2025_1 右栏首段、00074 两段), 已回退 —— 只在回退路径(trim_front)启用。
            ordered = []
            for u in j.get("unified") or []:
                if trim_front and u.get("type") == "Section-header" and \
                        _BODY_MARK.search(u.get("main_text") or ""):
                    has_mark = True          # 正文起点以独立节块出现（1. はじめに / ## 1. はじめに）
                if u.get("type") != "Text":      # 正文只取 Text, 脚注/图/表/题注不混入
                    continue
                # 只跳 head(碎片), 保留 tail(缝合成品) —— 见 load_body_blocks 的说明
                if (u.get("cross_page") or {}).get("role") == "head":
                    continue
                if _is_margin(u, W):
                    continue
                t = (u.get("main_text") or "").strip()
                if not t:
                    continue
                if p == 0 and KW_LINE.match(t.split("\n")[0].strip()):
                    continue
                col = _col_of_b_local(u, boundary, W)
                ordered.append((col, u["box"][1], u["box"][0], u.get("uid"), t))
            ordered.sort()
            if cut is not None and p == cut[0]:
                pos = [i for i, o in enumerate(ordered) if o[3] == cut[1]]
                ordered = ordered[:pos[0]] if pos else ordered
            for col, y, x, uid, t in ordered:
                if p == 0 and _is_front_matter(t):   # 首页作者区/机构脚注区不进正文
                    continue
                if trim_front and p == 0:
                    t2 = _trim_at_body_mark(t)
                    if t2 != t:
                        has_mark = True
                    t = t2
                    if not t or _looks_front_line(t):
                        continue
                cleaned, _ = _clean_lines(t, set(), doc_heads)
                if cleaned:
                    lines = [ln for ln in cleaned.split("\n")
                             if ln.strip() and not _is_masthead(ln, journal)]
                    if lines:
                        para = "\n".join(lines)
                        if skip:
                            from .common import _fold as _f
                            if _f(para) in skip:
                                continue      # 该块就是摘要本身，不当正文（B 类真摘要版式）
                        if use_ref_pages and len(para) >= 120:
                            n_narr += 1
                        paras.append(para)
        return paras, n_narr, has_mark

    paras, _, _ = collect(False, None, False)
    if paras:
        return "\n\n".join(paras).strip(), False
    # 回退：整页被误判 in_ref 且没有正文页 → 从文献区起点之前取。
    # 信号闸：必须出现正文起点标记，或文献区之前有 >=2 个 >=120 字的叙述段。
    # 单块文档（1 页会议英文摘要 = 00063/2015.2）两条件都不满足 → 保持 body 空（A 类保留）。
    if not allow_fallback:
        return "", False
    paras, n_narr, has_mark = collect(True, ref_cut, True)
    if not (has_mark or n_narr >= 2):
        return "", False
    from .common import _fold as _f2
    if not has_mark:
        # 无正文起点标记 → 这些"正文段"可能含真摘要本身；排除后再取一次，避免 body 里
        # 混入摘要（00821 实证：abstract = u0_4，body 从 u0_8 起才是正文）。
        skip = set()
        for key in ("abstract", "abstract_en"):
            v = meta.get(key)
            va = v.get("value") if isinstance(v, dict) else v
            if va and len(_f2(va)) >= 40:
                skip.add(_f2(va))
        if skip:
            paras2, n2, _ = collect(True, ref_cut, True, skip=skip)
            if paras2:
                paras, n_narr = paras2, n2
    body = "\n\n".join(paras).strip()
    # 无正文起点标记时，若取到的"正文"就是摘要本身（整页只有摘要段），判为无正文。
    # 2015.2_0_2015.2_2972 实证：u0_3+u0_4 合起来正是 abstract_en，回退会把它当 body。
    if body and not has_mark:
        from .common import _fold
        import difflib
        fb = _fold(body)
        for key in ("abstract", "abstract_en"):
            v = (meta.get(key) or {})
            va = v.get("value") if isinstance(v, dict) else v
            fa = _fold(va or "")
            if len(fa) < 200 or len(fb) < 200:
                continue
            if fb in fa or fa in fb or difflib.SequenceMatcher(None, fb, fa).quick_ratio() >= 0.9:
                return "", False
    return body, has_mark


# —— 体起点标记（日文予稿/短報的行内小标题，常与题名/著者同块） ——
_BODY_MARK = re.compile(
    u"(?:[【〔\\[]\\s*(?:緒言|序論|はじめに|まえがき|実験|實驗|実験方法|方法|結果|考察|"
    u"目的|背景|結論|結言)\\s*[】〕\\]]"
    u"|^[#＃ \\u3000]*[1１][ \\u3000]*[.．]?[ \\u3000]*(?:緒言|序論|はじめに|まえがき|目的|背景)"
    u"|^[#＃ \\u3000]*(?:緒言|序論|はじめに|まえがき)[ \\u3000]*$)", re.M)

# 首页题录/署名残行（回退路径才用）：短、无句末标点、含作者标记或机构词
_FRONT_HINT = re.compile(u"[○〇]|大学|学部|研究科|研究所|株式会社|E-mail|@|\\bUniv")


def _trim_at_body_mark(t):
    """块内出现【緒言】/1. はじめに 等正文起点时，从该处切开（丢题名/著者/Email 前缀）。"""
    m = _BODY_MARK.search(t or "")
    if not m:
        return t
    return (t[m.start():] if m.start() > 0 else t).strip()


def _looks_front_line(t):
    """回退路径的题录残行：短、无句末标点、含作者标记○或机构词。"""
    from .common import _fold
    s = (t or "").strip()
    if not s or len(_fold(s)) >= 60:
        return False
    if re.search(u"[。．！？]", s):
        return False
    return bool(_FRONT_HINT.search(s))


def _ref_cut_point(pdata, pages, meta):
    """文献区起点（回退路径的截断点）：references 里最靠前的 (page, uid)。

    用参考文献自身的 uid 定位，比按行文本猜「像不像文献条目」可靠 ——
    日文短報的文献表常无 `参考文献` 头、编号也可是 `1)` 或纯作者年份式。
    返回 (page0based, uid)；无 references 或无定位时返回 None。
    """
    refs = meta.get("references") or []
    if not refs:
        return None
    # 按 (页序, 该页 unified 中的位置) 取最靠前的一条 —— references 的列表顺序
    # 不一定等于阅读序（跨栏/跨页缝合后常乱），用 uid 在页内的下标才算准。
    def pos(pg, uid):
        for i, u in enumerate(pdata[pg].get("unified") or []):
            if u.get("uid") == uid:
                return i
        return 10 ** 6

    first, key = None, None
    for r in refs:
        pg = (r.get("page") or 1) - 1
        uid = r.get("uid")
        if uid is None or pg not in pdata:
            continue
        k = (pg, pos(pg, uid))
        if key is None or k < key:
            first, key = (pg, uid), k
    return first



def _page_col_boundary_local(j, W):
    from .common import _page_col_boundary
    return _page_col_boundary(j)


def _col_of_b_local(u, boundary, W):
    if boundary is None:
        return 0
    return 0 if (u["box"][0] + u["box"][2]) / 2.0 < boundary else 1


# ================= 规则抽取 =================

def _standalone(text, m):
    """ASCII 机构/项目名必须是独立词（前后不是字母）：ERC 曾命中 supERC…（00847）。"""
    tok = m.group(0)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9\-\.]*", tok):
        return True
    left = text[m.start() - 1] if m.start() > 0 else " "
    right = text[m.end()] if m.end() < len(text) else " "
    # 只挡 ASCII 字母邻居：假名/汉字紧邻（"科研費JSPS"）是正常写法
    return not ((left.isascii() and left.isalpha()) or (right.isascii() and right.isalpha()))


def _is_funding_sent(sent):
    """基金句判定: 韩/英旧触发词, 或(日文致谢动词 + 机构/项目/编号共现)。

    只有致谢动词(支援/助成/研究費)而没有任何机构/项目/编号, 视为普通正文引用, 不入库。
    """
    if _FUNDING_TRIGGER.search(sent):
        return True
    if not _ACK.search(sent):
        return False
    return bool(_FUNDING_AGENCY.search(sent) or _FUNDING_PROGRAM.search(sent)
                or _FUNDING_NO_STRICT.search(sent) or _FUNDING_NO.search(sent))


def _extract_funding(blocks):
    """逐课题返回原文名称，并拆出 agency/program/grant_no；不把分散原文拼成合成名。"""
    out = []
    for b in blocks:
        for sent in _split_sents(b["text"]):
            if not _is_funding_sent(sent):
                continue
            agencies, programs = [], []
            for rx, dst in ((_FUNDING_AGENCY, agencies), (_FUNDING_PROGRAM, programs)):
                for m in rx.finditer(sent):
                    if not _standalone(sent, m):
                        continue
                    value = m.group(0).strip()
                    if value and value not in dst:
                        dst.append(value)
            matches = list(_FUNDING_NO_STRICT.finditer(sent)) or list(_FUNDING_NO.finditer(sent))
            grants = []
            for m in matches:
                # _FUNDING_NO_STRICT 带捕获组, _FUNDING_NO 没有 —— 一律取 group(1) 会
                # IndexError: no such group(00009_use 实证, 全库重跑首篇即炸)。
                # 有捕获组也可能没匹配(可选组), 取到 None 要能回落到 group(0)
                value = ((m.group(1) if m.re.groups else None) or m.group(0) or "").strip()
                # 2026-12-01: 去掉编号外层的 "(No. ...)" 包装, 名字只留编号本身
                value = re.sub(r"^\(\s*(?:No\.?\s*)?", "", value)
                value = re.sub(r"\s*\)$", "", value).strip()
                # 「(Fig.2)」是图表号不是课题号；纯年份已在 _FUNDING_NO 里排除。
                # 不要求必须含数字：NRCT / PERCH-CIC / Cfa / SI-CAT 都是括号里的真资助方
                # （00881/29_0 实证），这些留给合并后的「括号缩写」守卫按语境判。
                if re.match(r"(?i)(?:fig|table|eq|equat|ref|pp)\.?\s*\d", value):
                    continue
                if value and value not in grants:
                    grants.append(value)
            agency = agencies[0] if agencies else None
            program = programs[0] if programs else None
            if grants:
                for no in grants:
                    out.append({"kind": "funding", "name": no, "evidence_span": no,
                                "uid": b["uid"], "page": b["page"], "agency": agency,
                                "agencies": agencies, "program": program, "grant_no": no})
            else:
                for value in agencies or programs:
                    out.append({"kind": "funding", "name": value, "evidence_span": value,
                                "uid": b["uid"], "page": b["page"], "agency": value,
                                "agencies": agencies, "program": program, "grant_no": None})
    return out


def _nrm_idx(t):
    """NFKC 归一(全角英数→半角)并保留归一字符→原串下标映射, 供词典匹配后回切原文。"""
    buf, idx = [], []
    for i, ch in enumerate(t):
        for c in unicodedata.normalize("NFKC", ch):
            buf.append(c)
            idx.append(i)
    return "".join(buf), idx


def _orig_slice(t, idx, s, e):
    """归一化下标区间 → 原串切片(evidence_span 取原文, 不用归一文本)。"""
    if not idx or s >= e or s >= len(idx):
        return ""
    a = idx[s]
    b = idx[min(e, len(idx)) - 1] + 1
    return t[a:b].strip()


def _alias_rx(al, short=False):
    """别名→词边界正则; 短名单字母(如 R)也要求前后非字母数字, 防 'PLA2R'/'R2019-073' 命中。"""
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(al) + r"(?![A-Za-z0-9])", re.I)


def _extract_software(blocks):
    """软件: 词典匹配(全角归一 + 词边界) + 版本号右向外延。"""
    out = []
    ver_re = re.compile(r"\s*(?:v(?:er(?:sion)?)?\.?\s*)?(\d+(?:\.\d+)*)(?![\d.])")
    for b in blocks:
        if b.get("in_ref"):        # 文献表里的软件名多为他人引用, 不入库
            continue
        t = b["text"]
        nt, idx = _nrm_idx(t)
        for name, aliases in _SOFTWARE_DICT.items():
            ctx = _SOFTWARE_CTX.get(name)
            for al in aliases:
                hit = False
                rx = _alias_rx(al, short=(name == "R"))
                for m in rx.finditer(nt):
                    if ctx and not ctx.search(nt[max(0, m.start() - 24):m.end() + 24]):
                        continue
                    span_end = m.end()
                    vm = ver_re.match(nt[m.end():m.end() + 24])
                    ver = None
                    if vm:
                        ver = vm.group(1)
                        span_end = m.end() + vm.end()
                    span = _orig_slice(t, idx, m.start(), span_end)
                    if not span:
                        continue
                    out.append({"kind": "software", "name": name,
                                "version": ver, "evidence_span": span,
                                "uid": b["uid"], "page": b["page"]})
                    hit = True
                if hit:
                    break          # 同一软件只取首个命中的别名
    return out


def _clean_ds_name(name):
    """资料名去掉「発行日…/編集 …」这类前缀（00554 实证：整行被当数据集名）。"""
    n = re.sub(u"^[\\s\\S]*(?:編集|発行日|発行|編著|所収|編)[:：\\s]+", "", str(name or "")).strip()
    n = re.sub(u"^[『「\"']+|[』」\"']+$", "", n).strip()
    n = re.sub(u"^[\\s・·\\-‐–—0-9０-９]+", "", n).strip()
    # 只剩「データベース/年報」这种裸后缀, 说明名字没抓到, 丢弃
    if re.fullmatch(u"(?:データ)?ベース|データベース|データバンク|年報|白書|論文集|報告書", n):
        return ""
    return n or str(name or "").strip()


def _extract_datasets(blocks):
    """数据集: 词典匹配(全角归一 + 词边界) + 资料名后缀 + 机关名(需数据上下文)。"""
    out = []
    for b in blocks:
        if b.get("in_ref"):        # 文献表里的库名/登录号属引用, 不入库
            continue
        t = b["text"]
        nt, idx = _nrm_idx(t)
        for name, aliases in _DATASET_DICT.items():
            for al in aliases:
                hit = False
                rx = _alias_rx(al)
                for m in rx.finditer(nt):
                    span = _orig_slice(t, idx, m.start(), m.end())
                    if not span:
                        continue
                    out.append({"kind": "dataset", "name": name,
                                "evidence_span": span, "uid": b["uid"],
                                "page": b["page"]})
                    hit = True
                if hit:
                    break
        # 资料名后缀 + 机关名(2026-12-01[T-20261202-JP-DATASET-RECALL])
        for m in _DATASET_SUFFIX_STRONG.finditer(nt):
            span = _orig_slice(t, idx, m.start(), m.end())
            _nm = _clean_ds_name(m.group(1))
            if span and _nm:
                out.append({"kind": "dataset", "name": _nm,
                            "evidence_span": span, "uid": b["uid"], "page": b["page"]})
        for m in _DATASET_SUFFIX_WEAK.finditer(nt):
            # 上下文只看**名字之外**的部分：名字本身含「データベース」，把匹配段算进去
            # 等于永远命中（00809「物性データベースが必要である」实证）。
            seg = nt[max(0, m.start() - 40):m.start()] + " " + nt[m.end():m.end() + 40]
            if not _DATASET_CTX.search(seg):
                continue
            span = _orig_slice(t, idx, m.start(), m.end())
            _nm = _clean_ds_name(m.group(1))
            if span and _nm:
                out.append({"kind": "dataset", "name": _nm,
                            "evidence_span": span, "uid": b["uid"], "page": b["page"]})
        for org in _DATASET_ORG:
            i = nt.find(org)
            if i < 0:
                continue
            # 机关名必须是「数据来源」：只看 データ/統計/資料/記録/数値/値，
            # 不能靠「観測火山を監視」这种普通叙述（00222 实证）。
            if not _DATASET_ORG_CTX.search(nt[max(0, i - 40):i + len(org) + 40]):
                continue
            span = _orig_slice(t, idx, i, i + len(org))
            if span:
                out.append({"kind": "dataset", "name": org, "evidence_span": span,
                            "uid": b["uid"], "page": b["page"]})
    return out


_ABBR_HOLD = ("No.", "no.", "Inc.", "Ltd.", "Co.", "Corp.", "et al.", "e.g.", "i.e.",
              "Fig.", "Figs.", "Dr.", "Prof.", "vs.", "approx.", "Dept.", "Univ.",
              "Ref.", "Vol.", "pp.", "p.", "Sci.", "Tech.")


def _split_sents(t):
    """切句(粗切, 供基金触发词定位用)。

    2026-12-01: 原实现按每个 "." 硬切, 把英文致谢里的课题号切断 ——
    "supported by ... (No. 2022YQ058)" 被切成 "(No." + " 2022YQ058)", 编号模式随后失效
    (实测 8 篇英文致谢仍为空, 其中 3 篇是这个原因)。此处先把常见缩写的句点换成
    U+2024 暂存, 切完再还原, 不影响其余切分粒度。
    """
    t = t or ""
    if not t:
        return []
    held = t
    for a in _ABBR_HOLD:
        if a in held:
            held = held.replace(a, a[:-1] + u"\u2024")
    parts = re.split(r"(?<=[.。])", held)
    return [p.replace(u"\u2024", ".") for p in parts]


# ================= 去重 =================

def _dedup(entities):
    """同义名同版本/课题号去重；软件多版本与基金多课题不得互相覆盖。"""
    seen = {}
    order = []
    for e in entities:
        key = (e["kind"], e["name"], e.get("version"), e.get("grant_no"))
        if key in seen:
            seen[key]["locations"].append({"uid": e["uid"], "page": e["page"],
                                           "evidence_span": e["evidence_span"]})
            continue
        seen[key] = {"kind": e["kind"], "name": e["name"],
                     "locations": [{"uid": e["uid"], "page": e["page"],
                                    "evidence_span": e["evidence_span"]}]}
        for attr in ("agency", "agencies", "program", "grant_no", "version"):
            if e.get(attr) is not None:
                seen[key][attr] = e[attr]
        order.append(key)
    return [seen[k] for k in order]


# ================= 主流程 =================

def input_fingerprint(doc, out_root):
    """当前 unified 的确定性指纹；状态层据此拒绝把旧产物当成本轮结果。"""
    paths = sorted(glob.glob(os.path.join(out_root, doc, "unified", "page_*.json")))
    h = hashlib.sha256()
    for fp in paths:
        h.update(os.path.basename(fp).encode("utf-8"))
        with open(fp, "rb") as fh:
            h.update(fh.read())
    return h.hexdigest(), len(paths)


def entity_product_paths(doc, out_root, ner_root=None):
    root = ner_root or os.path.join(os.path.dirname(os.path.abspath(out_root)), "out_llm_trial")
    base = os.path.join(root, "fds_extract", "ner_lite", doc)
    return os.path.join(base, "ner_lite.json"), os.path.join(base, "ner_lite_audit.json")


def _read_json(fp, default=None):
    try:
        with io.open(fp, encoding="utf-8") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def _write_json(fp, obj):
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=1))
    os.replace(tmp, fp)


_SOURCE_COMMIT = []         # 进程内只算一次（见 _source_commit）


def _source_commit():
    """仓库 HEAD（写进审计）。**进程内缓存**：曾每篇都起一次 git.exe —— 慢，且父进程没有
    控制台时每篇多一个黑框。第一次算完就记住，'unknown' 也记住（环境坏时不必反复试）。"""
    if _SOURCE_COMMIT:
        return _SOURCE_COMMIT[0]
    fallback = r"D:\workbuddy\resources\vendor\PortableGit\cmd\git.exe"
    git_exe = os.environ.get("GIT_EXE") or (fallback if os.path.isfile(fallback) else "git")
    try:
        val = subprocess.check_output([git_exe, "rev-parse", "HEAD"], cwd=ROOT,
                                      stderr=subprocess.DEVNULL, text=True,
                                      **no_window_kwargs()).strip()
    except Exception:
        val = os.environ.get("SOURCE_COMMIT") or "unknown"
    _SOURCE_COMMIT.append(val)
    return val


def _rule_records(groups):
    out = []
    for kind, items in (("funding", groups[0]), ("software", groups[1]),
                        ("dataset", groups[2])):
        for e in items:
            rec = {"kind": kind, "name_model": e["name"], "source": "rule",
                   "locations": [{"segments": [{"uid": loc.get("uid"), "page": loc.get("page"),
                                                "slice": loc.get("evidence_span") or ""}]}
                                 for loc in e.get("locations") or []]}
            for key in ("agency", "agencies", "program", "grant_no", "version"):
                if e.get(key) is not None:
                    rec[key] = e[key]
            out.append(rec)
    return out


def _merge_records(rule_records, llm_records):
    """唯一 Schema: kind/name_model/locations/source；同一名称保留双方证据。"""
    merged, order = {}, []
    for original in list(rule_records) + list(llm_records or []):
        if "mention_in_biblio_footnote" in (original.get("annotations") or []):
            continue  # 仅参考文献提及不等于本研究实际使用
        rec = json.loads(json.dumps(original, ensure_ascii=False))
        rec["name_model"] = rec.get("name_model") or rec.get("name") or rec.get("text") or ""
        rec.pop("name", None)
        rec.pop("text", None)
        rec.setdefault("source", "llm")
        rec.setdefault("locations", [])
        norm_name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rec["name_model"])).casefold()
        key = (rec.get("kind"), norm_name, rec.get("version"), rec.get("grant_no"))
        if key not in merged:
            rec["sources"] = [rec["source"]]
            merged[key] = rec
            order.append(key)
            continue
        dst = merged[key]
        dst["sources"] = sorted(set(dst.get("sources") or [dst.get("source")]) |
                                {rec["source"]})
        dst["source"] = "+".join(dst["sources"])
        seen = {json.dumps(x, ensure_ascii=False, sort_keys=True) for x in dst["locations"]}
        for loc in rec["locations"]:
            marker = json.dumps(loc, ensure_ascii=False, sort_keys=True)
            if marker not in seen:
                dst["locations"].append(loc)
                seen.add(marker)
        for key2 in ("agency", "agencies", "program", "grant_no", "version"):
            if dst.get(key2) is None and rec.get(key2) is not None:
                dst[key2] = rec[key2]
    return [merged[k] for k in order]


# ============ 2026-12-02[T-20261202-JP-ENT-FP] 可判定误报收敛 ============
# 只处理四类**可判定**误报；「正文提到但本研究没用」属语义判定，不在本卡（另走 LLM 准入）。
#   ① 裸年份/括号残片      ② 只在参考文献条目里命中（命中 uid 落在 metadata.references）
#   ③ 名称碰撞（Ena/VASP 蛋白、Gaussian noise、量表的 SPSS、ABI PRISM 仪器、R 单字母/作者缩写）
#   ④ 非致谢语境（会议日程/讲演番号/募集要项/叙述性提及/英文叙述里的机构名）
# 逐条归因见 coordination/tasks/T-20261202-JP-ENT-FP/handoff.md（16/20/11 个 FP 文档）。
_YEAR_ONLY = re.compile(u"^[\\s(（\\[【]*(?:19|20)\\d{2}(?:[.\\-/年]\\d{1,2})?\\s*[\\)）\\]】]*$")
_PAREN_ONLY = re.compile(u"^[\\(（\\[【]([^\\(\\)（）\\[\\]【】]{1,24})[\\)）\\]】]$")
_STRONG_ACK = re.compile(
    u"助成を?受|支援を?受|研究費(?:の)?助成|補助金|交付|grant|funded|supported|"
    u"科研費|科学研究費|KAKENHI|Grants?[\\s-]*in[\\s-]*Aid|fellowship|謝辞|謝意|Acknowledg", re.I)
# 叙述性提及: 「〜を振り返る」「〜と呼ばれた」「〜の後半で」「〜によると」
_MENTION = re.compile(u"を振り返|と呼ばれ|を知る|の後半|に着手|を提唱")
# 会议日程/募集要项/投稿规定: 这类块里的机构名/软件名不是本研究的
# 讲演番号形如 21aYK-9 / 28pAR-11，也在此列（00481/00608 的机构名都出自讲演头）
_PROG_BLOCK = re.compile(u"会場|日程|プログラム|講演者|講演会|募集|申込|締切|参加費|スポンサー|"
                         u"座長|セッション|問合せ先|応募|送付先|提出先|投稿規定|執筆要領|"
                         u"\\b\\d{1,2}[a-zA-Z]{1,3}\\d{0,2}-\\d{1,2}\\b", re.I)
# 会议程序块: 「会場」+ 任一程序标记 同时出现才算（单看「プログラム」会误伤正文）
_PROG_MEETING = re.compile(u"会場[\s\S]{0,400}?(?:講演者|座長|セッション|日程|参加費)|"
                           u"(?:講演者|座長|セッション)[\s\S]{0,400}?会場")
# 软件/数据集用更窄的一套：会议报道里的日程/讲演番号不影响「这篇有没有用某软件」
_PROG_STRICT = re.compile(u"会場|講演者|募集|応募|スポンサー|問合せ先|送付先|提出先|投稿規定|"
                          u"執筆要領|申込|締切", re.I)
_SESSION_NO = re.compile(r"\b\d{1,2}[a-zA-Z]{1,3}\d{0,2}-\d{1,2}\b")
# 「本研究は…により実施された」这类陈述没有「助成/研究費」字样，但确实是资助声明
_FUND_STMT = re.compile(u"(?:本研究|本論文|本稿|本報|本調査|本プロジェクト)[^。]{0,60}?"
                        u"(?:により実施|として実施|を受けて実施|の支援|の助成|を受けた|によるもの)")
_EMAIL = re.compile(r"[\w\.\-]+@[\w\.\-]+|https?://\S+|[\w\-]+\.(?:jp|com|org|net|go\.jp|ac\.jp)\b")
_GAUSS_STAT = re.compile(u"^\\s*(?:noise|distribution|process|kernel|model|mixture|blur|broaden|"
                         u"filter|function|beam|shape|profile|statistics|random|pulse)", re.I)
_DS_GENERIC_NAME = re.compile(
    u"^[『「]?(?:政府|物性|標本資料|内部|外部|各種|種々の|標準|汎用|一般|既存|独自)?"
    u"(?:白書|データベース|レジストリ|データバンク|統計書|年報)[』」]?$")
# 「这句话在讲资助」的强判据（不含裸「支援」——「支援診断(CAD)」会误判）
_FUND_TOKEN = re.compile(u"助成|研究費|補助金|交付|grant|funded|supported|科研費|科学研究費|"
                         u"KAKENHI|奨励費|fellowship", re.I)
_GRANT_NO_LIKE = re.compile(
    r"JP\d{2}[A-Z]{1,2}\d{4,}|JPMJ[A-Z0-9]{4,}|\d{2}[A-Z]\d{4,}|"
    r"[A-Z]{1,3}[-\s]?\d{4,}|\d{6,}", re.I)
_COMPETITION = re.compile(u"^\\s*(?:Large\\s+Scale|Challenge|Competition|コンペティション|"
                          u"チャレンジ|賞|Award)", re.I)


def _ref_uid_set(meta):
    """参考文献条目的 (page, uid) 集合 —— 命中落在这些条目里就是「只在文献里提到」。"""
    out = set()
    for r in (meta.get("references") or []):
        if isinstance(r, dict) and r.get("uid"):
            out.add((r.get("page"), r.get("uid")))
    return out


def _sent_at(text, idx, n):
    """取命中所在的句子。**不按换行切**：英文致谢常硬换行，"
" 当句界会把
    "supported by…" 切到上一句，害得课题号被判成「无致谢语境」(01536 实证)。"""
    starts = [x for x in (text.rfind(u"。", 0, idx), text.rfind(". ", 0, idx)) if x >= 0]
    s = max(starts) if starts else -1
    ends = [x for x in (text.find(u"。", idx + n), text.find(". ", idx + n)) if x >= 0]
    e = min(ends) if ends else len(text)
    if e - s > 600:      # 超长块兜底，避免把整页当一句
        s, e = max(s, idx - 300), min(e, idx + n + 300)
    return text[s + 1:e + 1]


def _english(sent):
    lat = len(re.findall(r"[A-Za-z]", sent))
    cjk = len(re.findall(u"[\u3040-\u30ff\u4e00-\u9fff]", sent))
    return lat > 3 * max(cjk, 1)


def _form_drop(name, surface=None):
    """① 裸年份/括号年份：名字本身只是一串年份（"(2012)"/"2001"）。

    不再按「括号里的纯 ASCII 词」判：`(NRCT)`/`(Cfa)`/`(SI-CAT)` 都是真资助方的常见写法
    （00881/29_0/02133 实证）；`(CAD)`/`(DMAT)`/`(Tables)` 这类在抽号阶段已被
    「编号必须含数字」挡住，不需要在这里重复判。
    """
    n = (name or "").strip()
    st = (surface or "").strip()
    if not n:
        return u"空名"
    if _YEAR_ONLY.match(n):
        return u"裸年份"
    m = _PAREN_ONLY.match(n) or (_PAREN_ONLY.match(st) if st else None)
    if m and _YEAR_ONLY.match(m.group(1).strip()):
        return u"括号年份"
    return None


def _collision_drop(kind, name, surface, block, idx):
    """③ 名称碰撞：同一串在不同领域是别的东西（看紧邻上下文，不看整段）。"""
    n = (name or "").strip()
    st = (surface or n).strip() or n
    after = block[idx + len(st):]
    before = block[:idx]
    # 只有命中**落在**邮箱/URL 里才算（01171 的 "spss" 在 admin@spss.or.jp 内）；
    # 不能看邻域——01510 的「UNCTAD…データ」附近就有 (www.worldmrio.com)，邻域判会误杀真来源。
    if _EMAIL.search(st) or any(m.start() <= idx < m.end() for m in _EMAIL.finditer(block)):
        return u"邮箱/URL"
    if kind == "software":
        if n.lower() == "gaussian" and _GAUSS_STAT.match(after):
            return u"统计术语(noise/distribution)"
        if n.upper() == "VASP" and (re.search(r"Ena/\s*$", before)
                                    or re.match(u"\\s*(?:ファミリー|family|actin)", after, re.I)):
            return u"蛋白家族"
        if n.upper() == "SPSS" and re.search(
                u"(?:Scale|Index|Score|Test|Criteria|Assessment)\\s*\\(\\s*$", before, re.I):
            return u"量表缩写"
        if n.upper().endswith("PRISM") and re.match(r"\s*\d{3,}", after):
            return u"仪器型号"
        if len(n) == 1:
            if re.search(r"[,、]\s*$", before) and re.match(r"\s*[.,、]", after):
                return u"作者缩写"
            if re.match(r"\s*[=_^]\s*", after) or re.search(r"[{_$]\s*$", before):
                return u"公式符号"
            ctx = block[max(0, idx - 16):idx + len(st) + 16]
            if not _SOFTWARE_CTX.get(n) or not _SOFTWARE_CTX[n].search(ctx):
                return u"单字母无软件语境"
    if kind in ("dataset", "software"):
        # 只挡「原文小写、词表是大写缩写」的情形（ena/excel/spss）。注意不能反过来：
        # 00170 的 name_model 是 "amed"、原文是 "AMED"，按 != 比会把真记录丢掉。
        if n.isascii() and len(n) <= 5 and st.islower() and any(c.isupper() for c in n):
            return u"大小写不符(短缩写)"
        if _COMPETITION.match(after):
            return u"赛事名"
    return None


def _funding_ctx_drop(name, sent, block, rec_grant=None):
    """④ 非致谢语境：句子没有任何资助类词（助成/研究費/grant/supported/科研費…）。

    会议日程的「科研費制度を知る」有 科研費 但整块是日程，故 PROG_BLOCK 单独拦；
    「〜を振り返る」这类叙述即使带机构名也不是本论文的资助。
    """
    # 课题号本身就是强证据，不靠句内语境（致谢常把编号单独成行/成表）
    if _GRANT_NO_LIKE.search(name) or (rec_grant and name == rec_grant):
        return None
    if len(name) <= 24 and _SESSION_NO.search(block):
        return u"讲演番号"
    if _PROG_MEETING.search(block):
        return u"会议日程"
    if _MENTION.search(sent):
        return u"叙述性提及"
    return None


def _prune_false_positives(records, uidmap, ref_uids, dropped_out=None):
    """合并后统一过四类守卫（规则/LLM 记录同一把尺）。返回 (kept, dropped 计数)。

    dropped_out 仅用于离线归因（传 list 时逐条 append (reason, record)），生产路径不传。
    """
    kept, dropped = [], {}
    for rec in records:
        kind = rec.get("kind")
        name = rec.get("name_model") or ""
        first_slice = None
        for loc in (rec.get("locations") or []):
            for seg in loc.get("segments") or []:
                first_slice = first_slice or seg.get("slice")
                break
            break
        why = _form_drop(name, first_slice) if kind in ("funding", "dataset") else None
        if not why and kind == "dataset" and _DS_GENERIC_NAME.match(name.strip()):
            why = u"泛称资料名"          # 泛称不依赖定位，直接判
        if not why:
            verdicts = []
            for loc in rec.get("locations") or []:
                for seg in loc.get("segments") or []:
                    uid, page = seg.get("uid"), seg.get("page")
                    text, _pg, _ref = uidmap.get(uid, ("", page, False))
                    # 文献条目判断只需要 uid/page，先判（LLM 记录的 slice 有时在块里找不到）
                    if kind in ("software", "dataset") and (page, uid) in ref_uids:
                        verdicts.append(u"只在文献条目里")
                        continue
                    if not text:
                        continue
                    sl = seg.get("slice") or name
                    idx = text.find(sl)
                    if idx < 0:
                        idx = text.find(name)
                        sl = name
                    if idx < 0:
                        continue
                    # 括号缩写按其语境判：(CAD)/(RPDR)/(MANDARA) 是前文术语的缩写，
                    # 所在句没有「助成/研究費/grant/supported」就不算资助；
                    # 引用条目里的 (DMAT)/(Tables) 也不入库。(NRCT)/(Cfa)/(SI-CAT) 有支持语境，保留。
                    _paren_abbr = (seg.get("slice") or "").strip().startswith(("(", u"（")) or (
                        name.startswith(("(", u"（")) and name.endswith((")", u"）")))
                    if kind == "funding" and _paren_abbr:
                        if (page, uid) in ref_uids:
                            verdicts.append(u"文献条目里的缩写")
                            continue
                        if not _FUND_TOKEN.search(_sent_at(text, idx, len(sl))):
                            verdicts.append(u"括号缩写非资助语境")
                            continue
                    # 工具名带链接: 「地理情報分析システム (MANDARA) http://…」不是资助
                    # （不能按「括号里的 ASCII 词」判 —— (NRCT)/(Cfa)/(SI-CAT) 都是真资助方）
                    if (kind == "funding" and name.isascii() and not re.search(r"\d", name)
                            and re.match(r"[\s\)）]{0,3}(?:https?://|www\.)",
                                         text[idx + len(sl):idx + len(sl) + 60])):
                        verdicts.append(u"工具名带链接")
                        continue
                    c = _collision_drop(kind, name, seg.get("slice"), text, idx)
                    if c:
                        verdicts.append(c)
                        continue
                    if kind == "funding":
                        f = _funding_ctx_drop(name, _sent_at(text, idx, len(sl)), text,
                                              rec.get("grant_no"))
                        if f:
                            verdicts.append(f)
                            continue
                    elif kind in ("software", "dataset") and _PROG_STRICT.search(text):
                        verdicts.append(u"会议日程/募集要项")
                        continue
                    verdicts.append(None)
            # 只有**所有**命中位置都站不住才丢：LLM 记录的 slice 常指向偶然同名处，
            # 一处不成立不代表这条记录是误报（01526/2025_1 的机构名实证）。
            if verdicts and all(verdicts):
                why = verdicts[0]
        if why:
            dropped[why] = dropped.get(why, 0) + 1
            if dropped_out is not None:
                dropped_out.append((why, rec))
            continue
        kept.append(rec)
    return kept, dropped


# ============ 2026-12-02[T-20261202-JP-ENT-VALUE] 值形态归一 ============
# 目标：抽到了但写法与 gold 不一致。三条只动「值」，不动「有没有」：
#   ① raw = 原文出现形态（记录 location 的首个 slice），评价/展示都按原文，不按词典规范名
#   ② 同一篇内同一 kind 的「短写法被更长写法吞并」合并（SPSS ⊂ IBM SPSS Ver.18、
#      ANSYS ⊂ ANSYS Ver.11、Photoshop ⊂ Adobe Photoshop），证据位置并入长者
#   ③ 数据集名若只括了半边引号（「平成25年版消費者白書 / 『出版指標年報），去掉残片
# 不做的事：不把别名改写成规范名，不合并语义不同但字面相近的实体（R vs R Studio 由边界判定拦住）。
_VN_TOK = re.compile(r"[0-9a-z\u3040-\u30ff\u3400-\u9fff]+")
_VN_CJK = re.compile(u"[\u3040-\u30ff\u3400-\u9fff]")
_QUOTE_PAIR = ((u"「", u"」"), (u"『", u"』"), ("\"", "\""), (u"（", u"）"), ("(", ")"),
               (u"【", u"】"), (u"〈", u"〉"), (u"《", u"》"))


def _value_span(rec):
    """记录的首个原文片段（location 的第一段 slice）。"""
    for loc in rec.get("locations") or []:
        for seg in loc.get("segments") or []:
            s = (seg.get("slice") or "").strip()
            if s:
                return s
    return ""


def _vn_norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s or "")).lower()).strip()


def _vn_subsumed(a, b):
    """a 是否被 b 以完整边界包含（a 更短）。用于「同一实体的短语/全称」合并。"""
    na, nb = _vn_norm(a), _vn_norm(b)
    if not na or not nb or len(na) >= len(nb):
        return False
    ta, tb = _VN_TOK.findall(na), _VN_TOK.findall(nb)
    if ta and len(ta) <= len(tb):
        for i in range(len(tb) - len(ta) + 1):
            if tb[i:i + len(ta)] == ta:
                return True
    # 汉字/片假名无词边界：单个 CJK 词元按子串判（農林業センサス ⊂ 世界農林業センサス）
    if len(ta) == 1 and _VN_CJK.search(ta[0]) and len(ta[0]) >= 3 and ta[0] in nb:
        return True
    # ASCII 单词边界包含（SPSS ⊂ IBM SPSS Ver.18）；R ⊄ ArcGIS
    if len(na) >= 2 and re.fullmatch(r"[0-9a-z .\-]+", na):
        if re.search(r"(?<![0-9a-z])" + re.escape(na) + r"(?![0-9a-z])", nb):
            return True
    return False


def _trim_half_quote(s):
    """只去**不成对**的书名/引用号，成对的（『出版指標年報』、(2005)）保留原样。"""
    t = (s or "").strip()
    for op, cl in _QUOTE_PAIR:
        if t.count(op) == t.count(cl):
            continue          # 成对/都没有：不是半截，原样返回
        if t.startswith(op):
            return t[len(op):].strip()
        if t.endswith(cl):
            return t[:-len(cl)].strip()
    return t


def _merge_into(dst, src):
    """把 src 的证据/属性并进 dst（dst 是保留的那条）。"""
    seen = {json.dumps(x, ensure_ascii=False, sort_keys=True) for x in dst.get("locations") or []}
    for loc in src.get("locations") or []:
        m = json.dumps(loc, ensure_ascii=False, sort_keys=True)
        if m not in seen:
            dst.setdefault("locations", []).append(loc)
            seen.add(m)
    for k in ("agency", "agencies", "program", "grant_no", "version"):
        if dst.get(k) is None and src.get(k) is not None:
            dst[k] = src[k]
    if src.get("agencies") and dst.get("agencies"):
        for a in src["agencies"]:
            if a not in dst["agencies"]:
                dst["agencies"].append(a)
    dst["sources"] = sorted(set(dst.get("sources") or [dst.get("source") or "rule"]) |
                            set(src.get("sources") or [src.get("source") or "llm"]))
    dst["source"] = "+".join(dst["sources"])
    return dst


_FD_CLAUSE = re.compile(u"[\u3002\uff0e\uff01\uff1f\n\u3001,\uff0c;\uff1b]")
# 资助声明的引导语（gold 多数不记，值从机构名开始）。逐条独立，避免「空匹配」把首字吃掉。
_FD_LEAD = (
    re.compile(u"^(?:a|an|the)\\s+(?=[A-Z])"),
    re.compile(u"^(?:なお|また|さらに|ただし|とくに|特に)\\s*[、,]\\s*"),
    re.compile(u"^(?:謝辞|謝\\s*辞|記\\s*して|Acknowledg(?:e)?ments?)\\s*[：:．.]?\\s*", re.I),
    re.compile(u"^(?:本研究|本稿|本論文|本調査|本報|本プロジェクト|本研究課題|この研究|"
               u"今回の研究|本研究成果)(?:の一部|の一環|成果の一部)?(?:は|が|も)?[、,]?\\s*"),
    re.compile(u"^(?:This|The present)\\s+(?:work|study|research|paper|project)"
               u"(?:\\s+(?:was|were|is|are|has been|have been))?"
               u"(?:\\s+(?:partially|partly|in part))?"
               u"(?:\\s+(?:supported|funded|carried out|conducted|made possible|"
               u"financially supported))?"
               u"(?:\\s+(?:in part))?"
               u"(?:\\s+(?:by|under|with|from|through|as part of|of))?\\s*", re.I),
    re.compile(u"^(?:and\\s+)?(?:was\\s+|were\\s+|is\\s+|are\\s+)?"
               u"(?:sponsored|funded|supported|granted|provided|financed|subsidized)"
               u"(?:\\s+(?:in\\s+part|partially|partly))?"
               u"(?:\\s+(?:by|from|under|through))?\\s*(?:the\\s+)?", re.I),
)
# 值右侧还能算同一短语的成分：括注 / 括号项目名 / 课题号 / 年度区间 / 名称尾巴 / accession
# 基金与数据集分开：基金遇到「の助成」必须停下（那是谓语），数据集「の統計情報」是名称一部分。
_CTX_PREFIX = u"^[\\s\\u3000、,，・/／]*(?:および|及び|and|&)?[\\s\\u3000]*"
# 名称尾巴：補助金/報告書/事業/研究…（整词收尾；不以「の」开头，那是谓语）
_CTX_NAME = (u"(?:(?!の|による|によって|より|に)[^\\s。．、,，」』｣（()）]{0,30}?"
             u"(?:補助金|助成金|研究助成|助成|研究費|科研費|科学研究費|奨励金|報告書|事業|"
             u"プログラム|プロジェクト|プラン|計画|基金|年版|データベース|白書)"
             u"(?![\\u3040-\\u309f]))")
# 除"名称尾巴"以外的可续成分（括号/引号项目名/课题号/年度/英文 grant/编号）
_CTX_BASE = (u"(?:"
             u"[（(](?![0-9０-９]{1,2}[）)])[^（()）]{1,120}[）)]"
             u"|「[^「」]{1,80}」|『[^『』]{1,80}』"
             u"|(?:JP|JST|JSPS)[\\s\\u3000]*\\d{2,3}[\\s\\u3000]*[A-Z]?[\\s\\u3000]*\\d{2,5}"
             u"|\\d{2,3}[\\s\\u3000]*[A-Z][\\s\\u3000]*\\d{2,5}"
             u"|[A-Z]{2,6}[\\s\\u3000]*[-－]?[\\s\\u3000]*\\d{3,}"
             u"|\\d{4}[\\s\\u3000]*[~〜\\-–][\\s\\u3000]*\\d{4}[\\s\\u3000]*年度?"
             u"|(?:from|by|of|under|through)\\s+(?:the\\s+)?"
             u"[A-Z][A-Za-z&.,'\\u2019\\-]*(?:\\s+[A-Za-z&.,'\\u2019\\-]+){0,12}"
             u"|(?:under\\s+)?grant\\s*(?:no\\.?|number)?\\s*[:：]?\\s*"
             u"[A-Za-z0-9][A-Za-z0-9_.\\-]{2,}"
             u"(?:\\s*(?:and|,|、)\\s*[A-Za-z0-9][A-Za-z0-9_.\\-]{2,})*"
             u"|(?=[A-Za-z0-9_.\\-]*\\d)[A-Za-z0-9][A-Za-z0-9_.\\-]{2,}"
             u")")
# 基金：括注/编号/年度/名称尾巴都算同一短语（機構+事業+課題号）
_FD_CONT = re.compile(_CTX_PREFIX + u"(?:" + _CTX_BASE[3:-1] + u"|" + _CTX_NAME[3:-1] + u")")
# 数据集：只吸括注/编号/年度/「の統計情報」，不吸名称尾巴
# （「香港センサス統計」这类截断靠尾巴补不回来，反过来会把整句吸进来：00129/01532 实证）
_DS_CONT = re.compile(_CTX_PREFIX + u"(?:"
                      u"の[\\s\\u3000]*(?:統計情報|統計|調査結果|結果|年版)"
                      u"|" + _CTX_BASE[3:-1] + u")")
# 尾部动词短语（「の助成を受けた」「was supported by」）—— gold 多数截在动词前
_FD_TAIL = re.compile(
    u"(?:の|による|によって|より|に)?[\s\u3000]*(?:助成|交付|支援|補助|援助)"
    u"(?:を|の)?[\s\u3000]*(?:受け|うけ|受けた|受けて|受|され|された|されて|得た|得て)"
    u"[^。]*$"
    u"|\s+(?:was|were|is|are)\s+(?:supported|funded|provided|given)\b.*$",
    re.I)
# 左扩只在这些词打头时才允许（否则「幸運にも2016年に科学技術振興機構」会把状语吃进来）
_FUND_WORD = re.compile(
    u"科研費|科学研究費|研究費|助成|補助金|交付金|奨励|事業|プログラム|プロジェクト|財団|"
    u"基金|機構|振興会|協会|学会|大学|研究所|センター|省|庁|府|grant|foundation|"
    u"program|project|fund|society|agency|ministry|institute|university", re.I)



def _close_brackets(text, end, val, val_start=None):
    """命中片段常从括号中间开始（`(KAKENHI 26-11983` 的编号），把右边界推到配对的右括号。"""
    if val_start is None:
        val_start = 0
    for op, cl in ((u"(", u")"), (u"（", u"）"), (u"「", u"」"), (u"『", u"』")):
        while val.count(op) > val.count(cl):
            i = text.find(cl, end)
            if i < 0 or i - end > 160:
                break
            end = i + 1
            val = text[val_start:end]
    return end


def _trim_value(s):
    # 只修首尾空白与分隔符：括号要留着（`(2005)` 的右括号是值的一部分，gold 也带）
    t = re.sub(u"^[\s\u3000、,;；:：\-–—・]+", "", s or "")
    t = re.sub(u"[\s\u3000、,;；:：\-–—・]+$", "", t)
    return t


# 「机构 + 助词 + 项目」之间的连接词（超过 12 字或夹了别的成分就不并）
# 必须有实义连接词（からの/による/の/と…）：只隔逗号的两笔课题号在 gold 里常是两条，不并
_GAP = re.compile(u"(?=[^、,，\\s]*[^\\s、,，・])[の・、,，とや及びからによるによってまでへ\\s]{1,12}")
def _extend_left(text, start, lead_res, limit=90, win=240):
    """把值左边界推到资助短语起点：截到最近的句读，再去掉引导语。

    limit 之外（中间夹了别的成分）或中间不带资助词时，退回命中片段起点。
    """
    seg = text[max(0, start - win):start]
    cut = 0
    for m in _FD_CLAUSE.finditer(seg):
        cut = m.end()
    body = seg[cut:]
    if lead_res:
        changed = True
        while changed and body:
            changed = False
            for lr in lead_res:
                m = lr.match(body)
                if m and m.end() > 0:
                    body = body[m.end():]
                    changed = True
                    break
    delta = len(body)
    if delta <= 0 or delta > limit:
        return start
    if not (_FUND_WORD.search(body) or re.fullmatch(r"[\sA-Za-z&\-\.]{2,20}", body.strip())):
        return start
    return start - delta


def _extend_right(text, end, pat, limit=8):
    pos = end
    for _ in range(limit):
        m = pat.match(text[pos:pos + 160])
        if not m or m.end() == 0:
            break
        pos += m.end()
    return pos


def _first_hit(text, needle):
    """needle 在块内的命中位置；同一块多次出现时取第一次（记录本就指这一处）。"""
    m = re.search(re.escape(needle), text)
    return (m.start(), m.end()) if m else None


def _phrase_values(records, uidmap):
    """把基金/数据集的值从「词典命中片段」扩成「原文短语」（逐条扩展，不跨记录合并）。

    依据 gold：基金记的是资助声明（機構+事業+課題号；74/85 是"机构名起、课题号止"的名词短语），
    数据集记的是资料名 + 限定语（括注/年度/accession/「の統計情報」）。
    扩不出来（中间夹了别的成分、没资助词、超长）就退回命中片段。
    返回 {id(rec): value}。
    """
    if not uidmap:
        return {}
    out, kinds = {}, {}
    for rec in records:
        kind = rec.get("kind")
        if kind not in ("funding", "dataset"):
            continue
        seg0 = None
        for loc in rec.get("locations") or []:
            for seg in loc.get("segments") or []:
                if (seg.get("slice") or "").strip():
                    seg0 = seg
                    break
            if seg0:
                break
        if not seg0:
            continue
        text = (uidmap.get(seg0.get("uid")) or ("", 0, False))[0]
        needle = seg0["slice"].strip()
        if not text:
            continue
        hit = _first_hit(text, needle)
        if not hit:
            continue
        s, e = hit
        # 命中片段从词中间开始（`G|enerally Recognized…`）：回退到词首，否则值是半截词
        if s > 0 and re.match(r"[a-z]", needle[:1]) and re.match(r"[A-Za-z]", text[s - 1]):
            while s > 0 and re.match(r"[A-Za-z]", text[s - 1]):
                s -= 1
        if kind == "funding":
            s = _extend_left(text, s, _FD_LEAD)
            # 先补右括号再续扩：命中片段常落在括号里（`(KAKENHI 26-11983`
            # 后面紧跟 `) from the Japan Society…`），顺序反了就续不上（00139 实证）
            e = _close_brackets(text, e, text[s:e], s)
            e = _extend_right(text, e, _FD_CONT)
            e = _close_brackets(text, e, text[s:e], s)
            val = _FD_TAIL.sub("", text[s:e])
        else:
            e = _close_brackets(text, e, text[s:e], s)
            e = _extend_right(text, e, _DS_CONT)
            e = _close_brackets(text, e, text[s:e], s)
            val = text[s:e]
        val = _trim_value(val)
        if val:
            out[id(rec)] = (seg0.get("uid"), s, e, val)
            kinds[id(rec)] = kind
    # 同一块内两条记录可能是同一条声明：① 嵌套（"JSPS" ⊂ "JSPS 科研費 JP…"）取长者；
    # ② 相邻且只隔助词（「パワーアカデミー」+「からの」+「特別推進研究」）并成一条，
    #    值取并集原文 —— gold 把「機構+事業」记成一个元素。
    by_uid = {}
    for rid, (uid, s, e, val) in out.items():
        if kinds.get(rid) != "funding":
            continue      # 数据集没有「機構+事業」结构，相邻合并只会把不同资料并成一条
        by_uid.setdefault(uid, []).append([rid, s, e, val])
    for uid, items in by_uid.items():
        tu = (uidmap.get(uid) or ("", 0, False))[0]
        for it in items:
            for it2 in items:
                if it2 is not it and it2[1] <= it[1] and it[2] <= it2[2] \
                        and (it2[2] - it2[1]) > (it[2] - it[1]):
                    it[1], it[2], it[3] = it2[1], it2[2], it2[3]
        items.sort(key=lambda x: (x[1], x[2]))
        merged = [items[0]]
        for it in items[1:]:
            prev = merged[-1]
            gap = tu[prev[2]:it[1]]
            if 0 <= it[1] - prev[2] <= 12 and _GAP.fullmatch(gap or ""):
                prev[2] = max(prev[2], it[2])
                prev[3] = _trim_value(tu[prev[1]:prev[2]])
            else:
                merged.append(it)
        for it in items:
            for m in merged:
                if m[1] <= it[1] and it[2] <= m[2]:
                    out[it[0]] = (uid, m[1], m[2], m[3])
                    break
    return {k: v[3] for k, v in out.items()}


def apply_value_forms(records, uidmap=None):
    """值形态归一：写 raw、合并同实体的长短写法、去半截引号。返回 (records, 统计)。

    uidmap: {uid: (text, page, in_ref)}，用来确认「词典名本身也在原文里」，
    否则像 01574 只写了 GraphPad 的一篇不能凭空补成 GraphPad Prism。
    """
    stats = {"raw_filled": 0, "merged_same_entity": 0, "quote_trimmed": 0,
             "phrase_expanded": 0}
    phrases = _phrase_values(records, uidmap)
    # ① raw
    for rec in records:
        if rec.get("kind") not in ("funding", "software", "dataset"):
            continue
        pv = phrases.get(id(rec))
        if pv:
            # 基金/数据集：值取原文短语（同一句里的多条记录得到同一个值，随后合并成一条）
            rec["raw"] = pv
            stats["phrase_expanded"] += 1
            continue
        if not rec.get("raw"):
            span = _value_span(rec)
            nm = rec.get("name_model") or ""
            # 命中片段比词典名更短时（40_10569: 词典名「4 Steps エクセル統計」、命中「エクセル統計」），
            # 若词典名本身在原文里，就用词典名（那才是原文原样）；不在就保留原文片段
            # （01574 原文只写 GraphPad，不能补成 GraphPad Prism）。
            if span and nm and _vn_subsumed(span, nm):
                for loc in rec.get("locations") or []:
                    for seg in loc.get("segments") or []:
                        t = (uidmap or {}).get(seg.get("uid"))
                        t = t[0] if isinstance(t, tuple) else (t or "")
                        if nm in t:
                            span = nm
                            break
                    if span == nm:
                        break
            if span:
                rec["raw"] = span
                stats["raw_filled"] += 1
    # ③ 半截引号（只对数据集名）
    for rec in records:
        if rec.get("kind") == "dataset" and rec.get("raw"):
            t = _trim_half_quote(rec["raw"])
            if t != rec["raw"]:
                rec["raw"] = t
                stats["quote_trimmed"] += 1
    # ② 同 kind 内「短写法被长者吞并」+ 完全相同写法合并
    out, by_kind = [], {}
    for rec in records:
        kind = rec.get("kind")
        if kind not in ("funding", "software", "dataset"):
            out.append(rec)
            continue
        by_kind.setdefault(kind, []).append(rec)
    survivors = []
    for kind, recs in by_kind.items():
        dead = set()
        for i in range(len(recs)):
            if i in dead:
                continue
            for j in range(i + 1, len(recs)):
                if j in dead:
                    continue
                vi, vj = recs[i].get("raw") or recs[i].get("name_model"), \
                    recs[j].get("raw") or recs[j].get("name_model")
                if not vi or not vj:
                    continue
                if _vn_norm(vi) == _vn_norm(vj):
                    # 同写法：保留 name_model 更长的一条（原文常带版本/修饰）
                    keep, lose = (i, j) if len(recs[i].get("name_model") or "") >= \
                        len(recs[j].get("name_model") or "") else (j, i)
                    _merge_into(recs[keep], recs[lose])
                    dead.add(lose)
                    stats["merged_same_entity"] += 1
                    if keep != i:
                        break
                    continue
                if _vn_subsumed(vi, vj):
                    _merge_into(recs[j], recs[i])
                    dead.add(i)
                    stats["merged_same_entity"] += 1
                    break
                if _vn_subsumed(vj, vi):
                    _merge_into(recs[i], recs[j])
                    dead.add(j)
                    stats["merged_same_entity"] += 1
        survivors.extend([r for k, r in enumerate(recs) if k not in dead])
    order = {id(r): i for i, r in enumerate(records)}
    merged = survivors + [r for r in records if r.get("kind") not in by_kind]
    merged.sort(key=lambda r: order.get(id(r), 0))
    return merged, stats


def _llm_funding_fallback(doc, out_root, rule_blocks=None, ner_root=None):
    """规则抽不到 funding 时的单篇 LLM 兜底（收录 in_ref 页，只取 funding 类）。

    触发条件（全部满足才跑，否则返回 (None, None)，行为与改前一致）：
      1. 环境变量 KCI_NER_LLM_FALLBACK 不是 "0"（默认开启）；
      2. 配了密钥 KCI_ZJLAB_KEY 或 KCI_LLM_KEY；
      3. channels.json 能造出模型。
    失败一律吞掉：兜底是加成，不能把主流程跑挂。
    """
    if os.environ.get("KCI_NER_LLM_FALLBACK", "1") == "0":
        return None, None
    if not (os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY")):
        return None, None
    try:
        import ner_lite
        cfg = json.load(io.open(os.path.join(ner_lite.HERE, "channels.json"),
                                encoding="utf-8")).get("llm") or {}
        model = ner_lite.make_model(cfg)
        if not model:
            return None, None
        blocks = ner_lite.load_blocks(doc, out_root, include_ref=True)
        if not blocks:
            return None, None
        product, audit = ner_lite.run_doc(doc, model, cfg=cfg, echo=lambda s: None,
                                          blocks=blocks, include_ref=True)
        recs = [r for r in (product.get("records") or []) if r.get("kind") == "funding"]
        if not recs:
            return None, None
        audit = dict(audit or {})
        audit["fallback"] = "funding_missing"
        audit["extraction_mode"] = "rules+llm"
        return dict(product, records=recs), audit
    except Exception:
        return None, None


def entity_doc(doc, out_root, ner_root=None, llm_product=None, llm_audit=None):
    """生成 body，合并规则与 LLM 到唯一 ner_lite 产物，并同步 metadata。"""
    doc_dir = os.path.join(out_root, doc)
    meta_fp = os.path.join(doc_dir, "metadata.json")
    udir = os.path.join(doc_dir, "unified")
    if not os.path.exists(meta_fp) or not os.path.isdir(udir):
        print("跳过 entity %s: 缺 metadata/unified" % doc)
        return None
    with io.open(meta_fp, encoding="utf-8") as fh:
        meta = json.load(fh)
    # 2026-12-08[T-20261208-ENT-BLOCKS] WB ENTITY-LOCATE 实证: 数据集/软件的 gold 有 28 行落在
    # in_ref 页、11 行落在 Picture/Section-header 块，旧块集合必然读不到。两条都可单独开关。
    _ent_ref = os.environ.get("KCI_ENT_REF") == "1"
    _ent_types = os.environ.get("KCI_ENT_TYPES") != "0"
    _ds_extra = {"Caption"} | ({"Picture", "Section-header"} if _ent_types else set())
    # 软件仍用旧块集合（Caption 不加 Picture/Section-header）：2025_1 实证 Picture 图注里的
    # QGIS 会顶替正文的 SPW Ver. 2，属替换型回归；datasets 才放宽。
    blocks = load_body_blocks(doc, out_root, include_ref=_ent_ref,
                              types=CONTENT_TYPES | {"Caption"})
    fblocks = load_body_blocks(doc, out_root, include_ref=True)
    body, body_has_mark = _build_body_detail(blocks, None, doc, out_root)
    funding = _dedup(_extract_funding(fblocks))
    software = _dedup(_extract_software(blocks))
    # 2026-12-02[T-20261202-JP-DATASET-RECALL-2] 数据集要读表格块：数据库名/accession
    # 常只出现在表头（00334 的「Swiss-Prot Protein ID」表），正文块里没有。
    # 只给 datasets 用带 Table 的块，避免 Table 噪声渗进 funding/software。
    ds_blocks = load_body_blocks(doc, out_root, include_ref=_ent_ref,
                                 types=CONTENT_TYPES | _ds_extra | {"Table"})
    datasets = _dedup(_extract_datasets(ds_blocks))

    # 2026-12-01: 规则抽不到资助时, 单篇开 include_ref 跑一次 LLM 兜底。
    # 动机: 致谢常与参考文献同页(in_ref), 规则能读、LLM 默认读不到; 实测 45 篇英文
    # 致谢中 20 篇 funding 为空, 规则补齐后仍有 3 篇(引号内项目名等)抽不到。
    # 只在无 llm_product 且无密钥/显式关闭时跳过, 不改变离线行为。
    if not funding and llm_product is None:
        llm_product, llm_audit = _llm_funding_fallback(doc, out_root, fblocks, ner_root)

    product_fp, audit_fp = entity_product_paths(doc, out_root, ner_root)
    fingerprint, page_count = input_fingerprint(doc, out_root)

    if llm_product is None:
        old_product = _read_json(product_fp, {})
        old_audit = _read_json(audit_fp, {})
        old_hash = (old_audit.get("provenance") or {}).get("unified_sha256")
        if old_audit.get("extraction_mode") == "rules+llm" and old_hash == fingerprint:
            # 只回用 LLM 证据；旧规则记录必须随本轮规则结果增删。
            # 2026-12-02[T-20261202-JP-ENT-VALUE]: 产物里 records 是**合并后**的列表，
            # 直接按 sources 过滤会把「rule+llm 合并记录」当成 LLM 记录回用，二次重跑时
            # 规则名会覆盖 LLM 的更完整写法（2025_1「SPW Ver. 2」退化成「SPW」实证）。
            # 新产物另存 records_llm（纯 LLM 记录），有就优先用；老产物退回旧逻辑。
            _pure = old_product.get("records_llm")
            if isinstance(_pure, list):
                llm_records = [r for r in _pure if isinstance(r, dict)]
            else:
                llm_records = [r for r in old_product.get("records") or []
                               if "llm" in (r.get("sources") or [r.get("source") or "llm"])]
            llm_product = dict(old_product, records=llm_records)
            llm_audit = old_audit

    if llm_audit is None:
        audit = {"doc": doc, "model": None, "counts": {
            "blocks": len(blocks), "batches": 0, "nominations": 0, "admitted": 0,
            "dropped_anchor_miss": 0, "dropped_parse_fail": 0, "errors_network": 0,
        }, "nominations": [], "extraction_mode": "rules_only"}
    else:
        audit = dict(llm_audit)
        audit["counts"] = dict(llm_audit.get("counts") or {})
        audit["extraction_mode"] = "rules+llm"
    c = audit["counts"]
    for key in ("blocks", "batches", "nominations", "admitted", "dropped_anchor_miss",
                "dropped_parse_fail", "errors_network"):
        c[key] = int(c.get(key) or 0)
    llm_records_in = (llm_product or {}).get("records") or []
    records = _merge_records(_rule_records((funding, software, datasets)), llm_records_in)
    uidmap = {}
    for b in list(fblocks) + list(ds_blocks) + list(blocks):
        uidmap.setdefault(b["uid"], (b["text"], b["page"], bool(b.get("in_ref"))))
    records, dropped = _prune_false_positives(records, uidmap, _ref_uid_set(meta))
    # 2026-12-02[T-20261202-JP-ENT-VALUE]: 值形态归一（raw=原文形态 / 长短写法合并）
    records, vstats = apply_value_forms(records, uidmap)
    c["value_form"] = vstats
    c["dropped_false_positive"] = sum(dropped.values())
    c["dropped_reasons"] = dropped
    c["records"] = len(records)
    c["locations"] = sum(len(r.get("locations") or []) for r in records)
    audit["llm_completed"] = bool(llm_audit is not None and c["blocks"] > 0 and c["batches"] > 0
                                  and not (c["errors_network"] or c["dropped_parse_fail"]
                                           or c["dropped_anchor_miss"])
                                  and not audit.get("kept_previous_product"))
    try:
        import ner_lite
        prompt_hash = hashlib.sha256((ner_lite.PROMPT_SYS + ner_lite.PROMPT_BODY).encode("utf-8")).hexdigest()
    except Exception:
        prompt_hash = "unavailable"
    generated = datetime.datetime.now(datetime.timezone.utc).isoformat()
    audit["provenance"] = {"unified_sha256": fingerprint, "unified_pages": page_count,
                           "source_commit": _source_commit(), "prompt_sha256": prompt_hash,
                           "model": audit.get("model"), "generated_utc": generated}
    product = {"doc": doc, "generated": generated, "input_sha256": fingerprint,
               "records": records,
               # 纯 LLM 记录（未与规则合并）：重跑时按这份回用，避免规则名覆盖 LLM 写法
               "records_llm": llm_records_in}
    os.makedirs(os.path.dirname(product_fp), exist_ok=True)
    _write_json(product_fp, product)
    _write_json(audit_fp, audit)
    try:
        import ner_lite
        with io.open(os.path.join(os.path.dirname(product_fp), "_audit.html"), "w",
                     encoding="utf-8") as fh:
            fh.write(ner_lite.render_html(audit))
    except Exception:
        pass

    by_kind = {"funding": [], "software": [], "datasets": []}
    for rec in records:
        key = "datasets" if rec["kind"] == "dataset" else rec["kind"]
        if key in by_kind:
            by_kind[key].append(rec)
    n_dedup = _dedup_abstract(meta, body, armed=body_has_mark)
    meta.update({"doc": doc, "generated": generated, "body": body,
                 "funding": by_kind["funding"], "software": by_kind["software"],
                 "datasets": by_kind["datasets"]})
    _write_json(meta_fp, meta)
    audit_meta = load_audit(doc_dir)
    audit_meta["entity"] = {"body_chars": len(body), "funding": len(by_kind["funding"]),
                            "abstract_dropped_as_body": n_dedup,
                            "software": len(by_kind["software"]), "datasets": len(by_kind["datasets"]),
                            "source": audit["extraction_mode"],
                            "unified_sha256": fingerprint, "source_commit": audit["provenance"]["source_commit"]}
    save_audit(doc_dir, audit_meta)
    print("== entity %s == body=%d字 funding=%d software=%d datasets=%d mode=%s" % (
        doc, len(body), len(funding), len(software), len(datasets), audit["extraction_mode"]))
    return meta


# ================= 自检 =================

def _selftest():
    n_ok = 0

    def blk(text, uid="u"):
        return {"uid": uid, "page": 1, "type": "Text", "text": text,
                "box": [0, 0, 100, 20]}

    # 1) 软件词典 + 版本外延
    sw = _extract_software([blk(u"자료 분석은 SPSS 21.0 프로그램을 사용하였다.")])
    ok1 = any(s["name"] == "SPSS" and s["version"] == "21.0" for s in sw)
    # 2) 数据集词典
    ds = _extract_datasets([blk(u"配列は GenBank に登録した (accession no. AB123456).")])
    ok2 = any(d["name"] == "GenBank" for d in ds)
    # 3) 基金触发 + 机构 + 编号
    fd = _extract_funding([blk(u"本研究は JSPS 科研費 (KAKENHI 21K00000) の助成を受けた。")])
    ok3 = any(f["kind"] == "funding" and f.get("agency") == "JSPS"
              and f.get("grant_no") for f in fd)
    # 4) 韩文基金
    fd2 = _extract_funding([blk(u"이 논문은 한국연구재단의 지원을 받아 수행되었음 (NRF-2023R1A2C1000000).")])
    ok4 = any("한국연구재단" in (f.get("agency") or "") for f in fd2)
    # 5) 去重
    ded = _dedup([{"kind": "software", "name": "SPSS", "uid": "a", "page": 1,
                   "evidence_span": "SPSS"},
                  {"kind": "software", "name": "SPSS", "uid": "b", "page": 2,
                   "evidence_span": "SPSS"}])
    ok5 = len(ded) == 1 and len(ded[0]["locations"]) == 2
    # 6) 日文谢辞: JSPS 科研費 + JP 编号
    fd3 = _extract_funding([blk(u"本稿で紹介した研究は, JSPS 科研費 (JP18H05224), "
                               u"特別研究員奨励費(22J21462)の助成を受けたものである。")])
    ok6 = {f["grant_no"] for f in fd3} == {"JP18H05224", "22J21462"}
    # 7) 日文谢辞: 文部科学省 + 課題番号
    fd4 = _extract_funding([blk(u"本研究は文部科学省科学研究費補助金の支援を受け，"
                               u"課題番号 20K12345 で実施した。")])
    ok7 = any("文部科学省" in (f.get("agency") or "") for f in fd4)
    # 8) 无机构/项目的泛致谢句不入库
    fd5 = _extract_funding([blk(u"本研究の一部は，研究成果の公表のために助成を受けた。")])
    ok8 = len(fd5) == 0
    # 9) 全角写法(ＳＰＳＳ ２６)可匹配, evidence_span 取原文全角
    sw2 = _extract_software([blk(u"統計解析にはＳＰＳＳ ２６を用いた。")])
    ok9 = any(s["name"] == "SPSS" and s.get("version") == "26"
              and u"ＳＰＳＳ" in s["evidence_span"] for s in sw2)
    # 10) 日文数据集写法 + 正文引用(报告书目)不入库
    ds2 = _extract_datasets([blk(u"構造はタンパク質立体構造データベース(PDB)に登録され，"
                                 u"国立国会図書館サーチでも公開されている。")])
    cit = _extract_funding([blk(u"文部科学省研究開発局・京都大学防災研究所（2021）により"
                                u"掘削されたコアを解析した。")])
    ok10 = any(d["name"] == "PDB" for d in ds2) and not any(d["name"] == "NDL Search" for d in ds2) \
        and len(cit) == 0
    cases = (ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10)
    for i, ok in enumerate(cases, 1):
        if ok:
            n_ok += 1
        else:
            print("FAIL [entity case %d]" % i)
    print("entity selftest: %d/%d PASS" % (n_ok, len(cases)))
    return n_ok == len(cases)


if __name__ == "__main__":
    raise SystemExit(0 if _selftest() else 1)
