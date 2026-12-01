# -*- coding: utf-8 -*-
"""全库 16 类"原文文本命中"预扫 —— 只用于分层与配额核算, 不写进 gold。

为什么不用 metadata 的预测值:
  · 分层若按预测值做, 评估就成了"用预测抽样再评预测", 存在循环;
  · 工单第 0 条要求 gold 只记原文事实, 分层依据也应是原文事实。
所以这里只读 unified/page_N.json 的 OCR 文本, 逐类跑**字面规则**
(关键词标记行 / 基金号 / 软件名 / 数据 accession 等明确字符串),
命中与否记为 1/0, 与 metapy 的抽取结果完全无关。

用法:
  python presence_scan.py            # 全库扫描, 写 presence_scan.json
  python presence_scan.py --limit 50 # 抽 50 篇试跑
"""
from __future__ import print_function

import argparse
import collections
import io
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
ZONES = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))

# ---- 16 类的字面规则 -------------------------------------------------------
# 只放"几乎无歧义"的字符串; 拿不准的宁可不命中, 因为这里只做分层配额。

RE_KW = re.compile(u"キーワード|キーワード：|Key\\s*words?|KEY\\s*WORDS?|索引用語|"
                   u"索引語|術語|Keywords", re.I)
RE_ABS = re.compile(u"要\\s*旨|抄\\s*録|梗\\s*概|概\\s*要|Abstract|ABSTRACT|SUMMARY|Summary")
RE_REF = re.compile(u"参考文献|引用文献|参照文献|References|REFERENCES|Bibliography|"
                    u"文\\s*献\\s*表|引用・参考文献")
RE_FUND = re.compile(u"科研費|科学研究費|科学硏究費|JSPS|KAKENHI|Grants?-in-Aid|"
                     u"課題番号|文部科学省|科学研究助成|研究助成|助成金|"
                     u"科学研究費補助金|厚生労働省|AMED|JST|NEDO|"
                     u"Grant[- ]in[- ]Aid|grant (?:No|number)|"
                     u"受託研究|共同研究費|奨学研究")
RE_SOFT = re.compile(
    u"(?<![A-Za-z])(?:ImageJ|Fiji|MATLAB|Simulink|Python|R\\s*(?:version|ver\\.|\\d+\\.\\d+)|"
    u"SAS(?![A-Za-z])|SPSS|Stata|Origin(?:Pro)?|LabVIEW|ChemDraw|COMSOL|ANSYS|"
    u"SolidWorks|AutoCAD|Fluent|FLUENT|OpenFOAM|Gaussian\\s*0?9|Gaussian\\s*16|"
    u"VASP|GAMESS|Molpro|Prism|SigmaPlot|JMP|StatView|EViews|"
    u"Tableau|Excel|Photoshop|Illustrator|Tinker|Modeller|Rosetta|"
    u"Astral|RAxML|BEAST|MEGA\\s*\\d|Clustal|BLAST|Bowtie|BWA|SAMtools|GATK|"
    u"TensorFlow|PyTorch|Keras|scikit-learn|OpenCV|Mathematica|Maple|"
    u"Fortran|C\\+\\+|Java|Perl|Ruby|Julia|Rcpp|Jupyter|Anaconda)(?![A-Za-z])")
RE_DATA = re.compile(
    u"(?<![A-Za-z])(?:PDB|Protein Data Bank|NCBI|GenBank|EMBL|DDBJ|UniProt|"
    u"Swiss-Prot|TrEMBL|KEGG|Pfam|Ensembl|RefSeq|ArrayExpress|Gene Expression Omnibus|"
    u"GEO\\s*\\(|MetaboLights|PRIDE|ProteomeXchange|Zenodo|Dryad|Figshare|"
    u"JGI|IMG/M|MG-RAST|SILVA|GreenGenes|RDP|"
    u"ICSD|COD\\s*\\(Crystallography|Cambridge Structural|"
    u"WorldClim|GBIF|SRTM|ASTER GDEM|MODIS|Landsat|Sentinel-\\d|"
    u"JMA|気象庁|国土地理院|e-Stat|RESAS|"
    u"IPCC|CMIP\\d?|ERA-Interim|ERA5|MERRA|JRA-55|"
    u"PDBj|BMRB|EMDB|EMPIAR|CATH|SCOP|GO\\s*term|Gene Ontology)(?![A-Za-z])")
# 日文稿里"科学数据集"不止英文 accession: 全国消費実態調査 / 国勢調査 / 地域がん登録 /
# 気象庁 / CCDC 番号 都算。词表只收「明确指代某个数据集」的形态, 不收裸「調査」(会命中
# "アンケート調査を行った")。这是**分层召回**用的宽口径, 真伪由人工标注判。
RE_DATA_JA = re.compile(
    u"データベース|データセット|データ・ベース|統計データ|調査データ|"
    u"国勢調査|統計調査|センサス|(?i:census)|レジストリ|全国登録|登録データ|"
    u"CCDC\\s*\\d{4,}|CSD\\s*\\d{4,}|気象庁|国土地理院|e-Stat|総務省統計|統計局|"
    u"オープンデータ|データリポジトリ|Data ?Repository")
RE_CITE_SUP = re.compile(u"\\^\\{\\s*\\d+[\\d,\\s\\-–]*\\}")
RE_CITE_BRK = re.compile(u"\\[\\s*\\d{1,3}(?:\\s*[,，\\-–]\\s*\\d{1,3})*\\s*\\]")
RE_CITE_AUTH = re.compile(u"[（(]\\s*[A-Za-z一-龥ぁ-んァ-ヶ]{2,20}\\s*(?:ら|他)?\\s*[,，]?\\s*"
                          u"(?:19|20)\\d{2}[a-z]?\\s*[)）]")
RE_FOOT = re.compile(u"注\\s*\\d+|\\*\\s*\\d+|\\(\\s*注\\s*\\d+\\s*\\)")
RE_VOL = re.compile(u"(?i:vol\\.?)\\s*\\d{1,4}|第\\s*\\d{1,4}\\s*巻|\\d{1,3}\\s*巻")
RE_ISSUE = re.compile(u"(?i:\\bno\\.?)\\s*\\d{1,4}|第\\s*\\d{1,4}\\s*号|"
                      u"\\d{1,3}\\s*号|(?i:\\bsuppl)")
RE_YEAR = re.compile(u"(?:19|20)\\d{2}\\s*[年\\.\\)/]|(?i:jan|feb|mar|apr|may|jun|jul|aug|"
                     u"sep|oct|nov|dec)[a-z]*\\.?\\s*(?:19|20)\\d{2}|"
                     u"平成|昭和|令和")
RE_PAGE = re.compile(u"pp?\\.\\s*\\d{1,4}|\\d{1,4}\\s*[-–—]\\s*\\d{1,4}\\s*$|"
                     u"(?i:page)\\s*\\d{1,4}")
RE_AFFIL = re.compile(u"大学|大學|研究所|研究科|学部|学院|株式会社|有限会社|"
                      u"(?i:university|institute|college|department|dept\\.|faculty|"
                      u"laborator|school of|graduate school|corporation|co\\.,? ?ltd)")
RE_AUTHOR_LINE = re.compile(u"○|○\\s*|正会員|学生会員|名誉会員|"
                            u"(?:[一-龥ぁ-んァ-ヶ]{1,6}[\\s　]+){1,6}[一-龥ぁ-んァ-ヶ]{1,6}")
RE_JOURNAL = re.compile(u"学会誌|学会論文集|学会誌|会誌|雑誌|ジャーナル|"
                        u"(?i:journal of|proceedings of|bulletin of|transactions on|"
                        u"journal|proceedings|letters|review)")

CLASSES = ("标题", "作者", "机构", "期刊", "出版年", "卷", "期", "页码",
           "关键词", "摘要", "正文", "引文句", "参考文献", "基金", "软件", "数据集")


def load_text(docdir):
    """拼出整篇 OCR 文本 + 每页文本 + uid 索引。读不到就返回 None。"""
    ud = os.path.join(docdir, "unified")
    if not os.path.isdir(ud):
        return None
    pages = []
    for fn in os.listdir(ud):
        m = re.match(r"^page_(\d+)\.json$", fn)
        if m:
            pages.append((int(m.group(1)), fn))
    if not pages:
        return None
    pages.sort()
    per_page, uids = {}, {}
    for pno, fn in pages:
        try:
            with io.open(os.path.join(ud, fn), encoding="utf-8-sig") as f:
                d = json.load(f)
        except Exception:
            continue
        buf = []
        for b in (d.get("unified") or []):
            t = b.get("main_text")
            if not t:
                rs = b.get("readings") or []
                t = (rs[0].get("text") if rs else "") or ""
            if t:
                buf.append(t)
                uids.setdefault(pno, []).append(b.get("uid"))
        per_page[pno] = "\n".join(buf)
    if not per_page:
        return None
    return per_page, "\n".join(per_page[k] for k in sorted(per_page))


def scan_doc(zone, docdir, doc):
    got = load_text(docdir)
    if got is None:
        return None
    per_page, text = got
    pgs = sorted(per_page)
    head = "\n".join(per_page[p] for p in pgs[:2])          # 首页 2 页
    tail = "\n".join(per_page[p] for p in pgs[-3:])         # 尾 3 页
    body = text

    hit = {
        "标题": bool(head.strip()),
        "作者": bool(RE_AUTHOR_LINE.search(head)),
        "机构": bool(RE_AFFIL.search(head)),
        "期刊": bool(RE_JOURNAL.search(head)),
        "出版年": bool(RE_YEAR.search(head) or RE_YEAR.search(tail)),
        "卷": bool(RE_VOL.search(head)),
        "期": bool(RE_ISSUE.search(head)),
        "页码": bool(RE_PAGE.search(head) or RE_PAGE.search(tail)),
        "关键词": bool(RE_KW.search(head) or RE_KW.search(text)),
        "摘要": bool(RE_ABS.search(head) or RE_ABS.search(text)),
        "正文": len(body) > 1500,
        "引文句": bool(RE_CITE_SUP.search(body) or RE_CITE_BRK.search(body)
                    or RE_CITE_AUTH.search(body) or RE_FOOT.search(body)),
        "参考文献": bool(RE_REF.search(text)),
        "基金": bool(RE_FUND.search(body)),
        "软件": bool(RE_SOFT.search(body)),
        "数据集": bool(RE_DATA.search(body) or RE_DATA_JA.search(body)),
    }
    return {"doc": doc, "zone": zone, "pages": len(per_page),
            "chars": len(text), "hit": hit}


def iter_docs(limit=None):
    n = 0
    for zone, rel in ZONES:
        base = os.path.join(WT, rel)
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            yield zone, base, doc
            n += 1
            if limit and n >= limit:
                return


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=os.path.join(HERE, "presence_scan.json"))
    a = ap.parse_args(argv)

    t0 = time.time()
    rows, bad = [], []
    for zone, base, doc in iter_docs(a.limit or None):
        r = scan_doc(zone, os.path.join(base, doc), doc)
        if r is None:
            bad.append("%s/%s" % (zone, doc))
            continue
        rows.append(r)
        if len(rows) % 200 == 0:
            sys.stderr.write("  %d 篇 %.0fs\n" % (len(rows), time.time() - t0))

    cnt = collections.Counter()
    for r in rows:
        for k, v in r["hit"].items():
            if v:
                cnt[k] += 1
    n = len(rows)
    q = collections.OrderedDict()
    for k in CLASSES:
        q[k] = {"docs": cnt[k], "q": round(cnt[k] / float(n), 4) if n else 0.0,
                "need_for_60": int(-(-60 * n // cnt[k])) if cnt[k] else None}

    out = {"corpus": "out/ + zones/zone_b/out/ (有 metadata.json 的目录)",
           "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "pool_size": n, "unreadable": bad, "classes": q, "docs": rows}
    with io.open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print("池 %d 篇, 读不到 %d 篇, 耗时 %.0fs" % (n, len(bad), time.time() - t0))
    print("%-8s %6s %8s %10s" % ("类", "命中", "q", "达 60 需"))
    for k in CLASSES:
        v = q[k]
        print("%-8s %6d %8.4f %10s" % (k, v["docs"], v["q"],
                                       v["need_for_60"] if v["need_for_60"] else "—"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
