# -*- coding: utf-8 -*-
"""失败档案 + 轮次台账 + 进度报告(2026-11-18 上游, 2026-11-26 移植)。

两种用法:
  python failures.py [--ws 名或路径]            # 看当前红单聚类(不落盘)
  python failures.py --round [--tokens N] [--did "这轮做了什么"] [--json x.json]
      # [--ws 名或路径] CLI 通用: --ws > KCI_WS_ROOT 环境变量 > GUI 当前工作区 > 主库;
      # 不设时自动跟 GUI 当前工作区(.gui_prefs.json), 开跑前打印一行解析结果防跑错库。
      # 记一轮台账(_rounds.jsonl) + 跟上轮对比 + 重新生成进度报告(_rounds_report.html)

台账字段: 轮号/时间/耗时/这轮的token消耗/这轮怎么收敛的/总篇数/没通过数/正确率/
          剩余红单(按刊分组, 组内篇目)。
token 消耗没有自动来源(运行者从界面抄), 不填就记"没记录"。
进度报告是给不干活的人看的: 不写术语, 每轮一节, 每节说清四件事——
什么时候跑的/花了多少/token 多少/这轮怎么收敛的/还剩哪些文档(带对照视图链接与原因)。

本库差异(-- 相对上游):
  - 聚类键用 **metadata 里的刊名**(折叠空白/大小写), 不用 metapy.journals 的刊例族表:
    本库是日文语料, 族表尚未按实证登记; 等某刊反复出现时再补族表才有意义。
  - 可修线索的日期/关键词标记同时认日文(受付日/受理日/キーワード)与韩文(접수일/키워드)。
  - 去掉了 --rebuild-registry(本库没有 DOI→刊名注册表, 那份逻辑在 metapy/issue._DOI_JOURNAL)。
"""
import io
import json
import os
import re
import sys
import time
import html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qc
import workspaces

OUT = "out"
UP = "uploads"
HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "_rounds.jsonl")
REPORT = os.path.join(HERE, "_rounds_report.html")
# 工作区覆盖: --ws 显式值 > KCI_WS_ROOT 环境变量 > GUI 当前工作区(.gui_prefs.json) > 主库。
# 台账仍共享一本, 条目带 ws 字段, 跨工作区的轮次互不比较。
WS = (os.environ.get("KCI_WS_ROOT") or "").replace("\\", "/")
if WS:
    OUT = os.path.join(WS, "out")
    UP = os.path.join(WS, "uploads")
NER_TRIAL = os.path.join(WS if WS else HERE, "out_llm_trial")


def _apply_ws(root):
    """CLI --ws 应用: 重指 WS/OUT/UP/NER_TRIAL(主库也锚到 HERE, 不再随 cwd 漂移)。
    WS 键斜杠归一为正斜杠(台账环比按字符串相等, 环境变量手敲/abspath 反斜杠是同一库)。"""
    global WS, OUT, UP, NER_TRIAL
    WS = root.replace("\\", "/")
    OUT = os.path.join(root, "out") if root else os.path.join(HERE, "out")
    UP = os.path.join(root, "uploads") if root else os.path.join(HERE, "uploads")
    NER_TRIAL = os.path.join(root, "out_llm_trial") if root \
        else os.path.join(HERE, "out_llm_trial")


# 出版日期线索: 韩文投稿历程行 + 日文受付/受理/掲載決定行。有这行 → 出版年可推。
_PUBDATE_ANY = re.compile(u"(?:원고)?접수일|게재\\s*확정일|受付日|受理日|原稿受付|"
                          u"掲載\\s*決定|アクセプト")
# 关键词抬头: 韩(키워드/핵심어/주제어) + 日(キーワード) + 英(Key words)。
_KW_HEAD = re.compile(u"(?:키\\s*워드|핵심\\s*어|주제\\s*어|중심\\s*어|주요\\s*어|"
                      u"キー\\s*ワード|Keywords?|Key\\s*words?)", re.I)
# 方括号双值行("[가나/Abc]")是韩文刊例的关键词行体例, 日文语料命中即说明有可修线索。
_KW_BRACKET = re.compile(r"(?m)^\s*\[[^\[\]]{4,80}/[^\[\]]{4,80}\]\s*$")


def _fold(s):
    return re.sub(r"\s+", "", (s or "")).lower()


# 本库 doc id 形如 `00038_tjem_208_3_208_3_261`(序号_刊键_卷_期_…): 刊键是 J-STAGE 的
# 期刊代码。红单的主要成因就是"刊名抽不出来", 此时按 metadata 刊名聚不了类,
# 按 doc id 里的刊键聚仍然能把"同一刊的同一处版式缺陷"收成一组。
_DOC_JKEY = re.compile(r"^[0-9A-Za-z]+_([A-Za-z][A-Za-z0-9.\-]*)_")


def _journal_key(doc, journal):
    """聚类键: 有刊名用刊名(折叠), 没有则退到 doc id 里的刊键。"""
    j = _fold(journal)
    if j:
        return j
    m = _DOC_JKEY.match(doc or "")
    return ("#" + m.group(1).lower()) if m else "?"


def _doc_text(doc, max_pages=3):
    ud = os.path.join(OUT, doc, "unified")
    if not os.path.isdir(ud):
        return "", ""
    pages = sorted(f for f in os.listdir(ud) if re.match(r"page_\d+\.json$", f))
    first, alltxt = [], []
    for i, f in enumerate(pages):
        try:
            j = json.load(io.open(os.path.join(ud, f), encoding="utf-8"))
        except Exception:
            continue
        t = "\n".join((u.get("main_text") or "") for u in j.get("unified") or [])
        alltxt.append(t)
        if i < max_pages:
            first.append(t)
    return "\n".join(first), "\n".join(alltxt)


def _journal_of(meta):
    v = (meta or {}).get("journal")
    v = v.get("value") if isinstance(v, dict) else v
    return (v or "").strip()


def collect():
    rows = []
    if not os.path.isdir(UP):
        return rows
    for f in sorted(os.listdir(UP)):
        if not f.endswith(".pdf"):
            continue
        doc = f[:-4]
        dd = os.path.join(OUT, doc)
        if not os.path.isdir(dd):
            rows.append({"doc": doc, "level": "无产物", "issues": [], "note": "",
                         "journal": "", "hints": {}})
            continue
        # ner_root 必须跟工作区走: 漏传时 qc_of 会回落到主库 NER_ROOT,
        # 工作区模式下会把已被本区 NER 满足的"机构"误判为缺失(台账虚增红单)。
        r = qc.qc_of(doc, out_dir=OUT, ner_root=NER_TRIAL)
        if r["level"] != "bad":
            continue
        meta = {}
        mp = os.path.join(dd, "metadata.json")
        if os.path.isfile(mp):
            try:
                meta = json.load(io.open(mp, encoding="utf-8"))
            except Exception:
                pass
        first, alltxt = _doc_text(doc)
        hints = {
            "has_doi": bool(re.search(r"10\.\d{4,9}/", first)),
            "date_fn": bool(_PUBDATE_ANY.search(alltxt)),
            "kw_marker": bool(_KW_HEAD.search(first)),
            "kw_bracket": bool(_KW_BRACKET.search(first)),
        }
        rows.append({"doc": doc, "level": r["level"], "issues": r["issues"],
                     "note": "", "journal": _journal_of(meta), "hints": hints})
    return rows


def _load_notes():
    # 备注跟工作区走: GUI 读写的是 <WS>/gui_notes.json(主库则是仓库根)。
    nfp = os.path.join(WS, "gui_notes.json") if WS else os.path.join(HERE, "gui_notes.json")
    if os.path.isfile(nfp):
        try:
            return json.load(io.open(nfp, encoding="utf-8"))
        except Exception:
            pass
    return {}


def _cluster(rows, notes):
    groups = {}
    for row in rows:
        key = (_journal_key(row.get("doc"), row.get("journal")),
               "/".join(row["issues"]) if row["issues"] else row["level"])
        groups.setdefault(key, []).append(row)
    out = {}
    for (jkey, miss), rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        label = "%s|%s" % (jkey, miss)
        docs = sorted(r["doc"] for r in rs)
        shown = next((r.get("journal") for r in rs if r.get("journal")), "") \
            or (u"刊键 %s" % jkey[1:] if jkey.startswith("#") else u"(未识别刊)")
        out[label] = {
            "display": "%s · 缺 %s" % (shown, miss),
            "docs": docs,
            "issues_by_doc": {r["doc"]: r["issues"] for r in rs},
            "all_noted": all(notes.get(d, "").strip() for d in docs),
            "hinted": sum(1 for r in rs if any((r.get("hints") or {}).values())),
        }
    return out


def _print_clusters(clusters, total):
    print("== 失败聚类(刊 × 缺项) ==  共 %d 篇" % total)
    for label, c in clusters.items():
        print("  %-26s x%-3d 可修线索: %-2d %s%s" % (
            c["display"][:26], len(c["docs"]), c["hinted"], c["docs"][:4],
            "  [全部已标原因]" if c["all_noted"] else "  [还有没写原因的!]"))


def _read_ledger():
    if not os.path.isfile(LEDGER):
        return []
    out = []
    for ln in io.open(LEDGER, encoding="utf-8"):
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except Exception:
                pass
    return out


def _compare(now, prev, prev2):
    """返回人话对比结果: 每组现在是 消失/缩小/没动/连续没动/新出现。"""
    res = {"消失": [], "缩小": [], "没动": [], "连续没动": [], "新出现": []}
    for label, c in now.items():
        if label not in prev:
            res["新出现"].append((label, len(c["docs"])))
            continue
        pn = len(prev[label]["docs"])
        cn = len(c["docs"])
        if cn < pn:
            res["缩小"].append((label, pn, cn))
            continue
        stuck_prev2 = prev2 and label in prev2 and len(prev2[label]["docs"]) <= pn
        res["连续没动" if stuck_prev2 else "没动"].append((label, cn))
    for label, pc in prev.items():
        if label not in now:
            res["消失"].append((label, len(pc["docs"])))
    return res


def _write_report(rounds, current_clusters, notes):
    e = html.escape
    total = rounds[-1]["total"]
    red = rounds[-1]["red"]
    acc = rounds[-1]["acc"]
    conv = "已收敛：剩余红单均已逐篇标注原因（原文证据缺失或明确规则缺口），本轮不再展开。" if \
        all(c["all_noted"] for c in current_clusters.values()) and current_clusters else \
        "还没收敛：有的组没写原因，或还有组在动。"
    h = []
    h.append(u"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>抽取修复进度报告</title><style>
body{font-family:'Microsoft YaHei',sans-serif;max-width:1100px;margin:24px auto;color:#222;line-height:1.6}
h1{font-size:22px} h2{font-size:18px;border-bottom:2px solid #4a7ebb;padding-bottom:4px;margin-top:36px}
.now{background:#f0f6ff;border:1px solid #bcd3f5;border-radius:8px;padding:14px 18px;font-size:15px}
.round-meta{color:#666;font-size:13px;margin:4px 0 10px}
table{border-collapse:collapse;width:100%;font-size:13px}
td,th{border:1px solid #ddd;padding:4px 8px;text-align:left;vertical-align:top}
th{background:#f7f7f7}
.tag{display:inline-block;border-radius:4px;padding:0 6px;font-size:12px;margin-right:4px}
.ok{background:#e2f5e2}.warn{background:#fdeec2}.bad{background:#fbdcdc}.new{background:#e6e0f8}
a{color:#2a6fd6} .muted{color:#888;font-size:12px}
details{margin:8px 0} summary{cursor:pointer;color:#2a6fd6}
</style></head><body>""")
    h.append(u"<h1>抽取修复进度报告</h1>")
    h.append(u'<p class="muted">每修一轮就记一笔。下面按时间顺序列出每一轮：什么时候跑的、跑了多久、'
             u'花了多少 token、这轮怎么收敛的、修完还剩哪些文档没通过。</p>')
    h.append(u'<div class="now">当前：共 <b>%d</b> 篇 · 没通过 <b>%d</b> 篇 · '
             u'正确率 <b>%.1f%%</b>（没通过 = 该抽的字段没抽全）<br>%s</div>' % (
                 total, red, acc, e(conv)))
    for rd in rounds:
        n = rd["round"]
        h.append(u"<h2>第 %d 轮</h2>" % n)
        tok = u"%s" % rd["tokens"] if rd.get("tokens") not in (None, "", 0) else u"没记录"
        h.append(u'<div class="round-meta">%s · 跑了 %.1f 秒 · 这轮消耗 token：%s</div>' % (
            e(rd["ts"]), rd.get("took_s") or 0.0, e(tok)))
        h.append(u"<p><b>这轮怎么收敛的：</b>%s</p>" % e(rd.get("did") or "没写说明"))
        chg = rd.get("change") or {}
        line = []
        if rd.get("prev_red") is not None:
            line.append(u"没通过 %d → %d 篇（正确率 %.1f%% → %.1f%%）" % (
                rd["prev_red"], rd["red"], rd.get("prev_acc") or 0.0, rd["acc"]))
        for tag, zh, cls in (("消失", "修好了", "ok"), ("缩小", "缩小了", "ok"),
                             ("连续没动", "连续没动⚠", "bad"), ("没动", "没动", "warn"),
                             ("新出现", "新冒出来的⚠", "new")):
            items = chg.get(tag) or []
            if items:
                txt = u"、".join(u"%s(%d篇)" % (e(i[0].split("|")[0]), i[-1]) for i in items)
                line.append(u'<span class="tag %s">%s %d 组</span>%s' % (cls, zh, len(items), txt))
        if line:
            h.append(u"<p>%s</p>" % u"<br>".join(line))
        cl = rd.get("clusters") or {}
        if not cl:
            h.append(u"<p>这轮修完没有红单了。</p>")
            continue
        h.append(u"<p>这轮修完还剩 <b>%d</b> 篇没通过：</p>" % rd["red"])
        for label, c in cl.items():
            h.append(u"<details><summary>%s · %d 篇%s</summary><table>" % (
                e(c["display"]), len(c["docs"]),
                u" · 全部已标原因" if c.get("all_noted") else u" · <b style='color:red'>有没写原因的</b>"))
            h.append(u"<tr><th>文档号</th><th>没通过的字段</th><th>原因</th><th></th></tr>")
            for d in c["docs"]:
                miss = u"、".join((c.get("issues_by_doc") or {}).get(d) or []) or u"(无产物)"
                note = (notes.get(d, "") or "")[:80]
                _prefix = (rd["ws"] + "/") if rd.get("ws") and rd["ws"] != "main" else ""
                h.append(u"<tr><td>%s</td><td>%s</td><td class='muted'>%s</td>"
                         u"<td><a href='%sout/%s/viewer_compare.html'>对照视图</a></td></tr>" % (
                             e(d), e(miss), e(note), e(_prefix), e(d)))
            h.append(u"</table></details>")
    h.append(u'<p class="muted">报告生成于 %s · 由 failures.py --round 生成, 每跑一轮自动刷新</p>'
             % time.strftime("%Y-%m-%d %H:%M"))
    h.append(u"</body></html>")
    with io.open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("".join(h))


def _round(tokens, did):
    t0 = time.time()
    notes = _load_notes()
    rows = collect()
    for r in rows:
        r["note"] = notes.get(r["doc"], "")
    clusters = _cluster(rows, notes)
    took = time.time() - t0

    history = _read_ledger()
    # 台账是多工作区共用一本(ws 字段); 环比必须取"本工作区最近一轮",
    # 否则 A 区记完一笔后, B 区下一轮会误把 A 区当上轮/无法对比。
    # ws 键比较双侧都斜杠归一: 环境变量手敲正斜杠与 abspath 反斜杠是同一库。
    _ws_key = (WS or "main").replace("\\", "/")
    same_ws = [r for r in history
               if (r.get("ws", "main") or "main").replace("\\", "/") == _ws_key]
    prev = same_ws[-1] if same_ws else None
    prev2 = same_ws[-2] if len(same_ws) >= 2 else None
    total = len([f for f in os.listdir(UP) if f.endswith(".pdf")]) if os.path.isdir(UP) else 0
    red = len(rows)
    acc = round(100.0 * (total - red) / total, 1) if total else 0.0

    rec = {
        "round": len(history) + 1,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "took_s": round(took, 1),
        "tokens": tokens or None,
        "did": did or "",
        "ws": WS or "main",
        "total": total, "red": red, "acc": acc,
        "clusters": clusters,
    }
    if prev and (prev.get("ws", "main") or "main").replace("\\", "/") == _ws_key:
        rec["prev_red"] = prev["red"]
        rec["prev_acc"] = prev["acc"]
        rec["change"] = _compare(clusters, prev.get("clusters") or {},
                                 (prev2 or {}).get("clusters"))
    else:
        # 跨工作区(或首轮)无可比对象: change 置空同形, 打印/报告块无需分支。
        rec["change"] = {"消失": [], "缩小": [], "没动": [], "连续没动": [], "新出现": []}
    with io.open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # 控制台人话摘要
    print("== 第 %d 轮已记录 %s  耗时 %.1fs ==" % (rec["round"], rec["ts"], took))
    print("没通过 %d/%d 篇, 正确率 %.1f%%" % (red, total, acc))
    if prev:
        ch = rec["change"]
        print("跟上轮比: 修好 %d 组 / 缩小 %d 组 / 没动 %d 组 / 连续没动 %d 组 / 新出现 %d 组" % (
            len(ch["消失"]), len(ch["缩小"]), len(ch["没动"]), len(ch["连续没动"]), len(ch["新出现"])))
        for label, cnt in ch["连续没动"]:
            print("  ⚠ 这组连续两轮没动: %s(%d篇) —— 要么当初诊断错, 要么该上 LLM" % (label, cnt))
        for label, cnt in ch["新出现"]:
            print("  ⚠ 这组是新冒出来的: %s(%d篇) —— 警惕是不是改代码改出来的" % (label, cnt))
    else:
        print("(首轮记录, 无对比)")
    uncovered = [c["display"] for c in clusters.values() if not c["all_noted"]]
    if uncovered:
        print("还有 %d 组没写原因(先补备注), 前 8 组:" % len(uncovered))
        for x in uncovered[:8]:
            print("  -", x)
    else:
        print("剩下的组全部标了原因(原文证据缺失或明确规则缺口)。")

    _write_round_report(history + [rec], clusters, notes)
    print("报告 ->", os.path.basename(REPORT))
    if "--json" in sys.argv:
        i = sys.argv.index("--json")
        fp = sys.argv[i + 1] if i + 1 < len(sys.argv) else "_failures.json"
        with io.open(fp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rows, ensure_ascii=False, indent=1))
        print("JSON ->", fp)


def _write_round_report(rounds, current_clusters, notes):
    try:
        _write_report(rounds, current_clusters, notes)
    except Exception as ex:
        print("HTML 报告生成失败(不影响台账):", ex)


def main():
    # --ws 工作区: 口径同 golden/meta_diff(workspaces.resolve_ws_root)。
    ws_val = None
    if "--ws" in sys.argv:
        i = sys.argv.index("--ws")
        if i + 1 >= len(sys.argv):
            raise SystemExit("--ws 需要一个工作区名或路径")
        ws_val = sys.argv[i + 1]
        del sys.argv[i:i + 2]
    if ws_val is not None:
        try:
            root, name, src = workspaces.resolve_ws_root(explicit=ws_val, here=HERE)
        except ValueError as e:
            raise SystemExit(str(e))
        _apply_ws(root)
        print("[工作区] %s (%s) · 来源 %s" % (name, root or HERE, src))
    elif WS:
        print("[工作区] %s · 来源 环境变量 KCI_WS_ROOT" % (WS or "main"))
    if "--rebuild-registry" in sys.argv:
        print("(本库无 DOI→刊名注册表, --rebuild-registry 已忽略)")
    if "--round" in sys.argv:
        tokens = did = None
        for flag, var in (("--tokens", "tokens"), ("--did", "did")):
            if flag in sys.argv:
                i = sys.argv.index(flag)
                if i + 1 < len(sys.argv):
                    val = sys.argv[i + 1]
                    if var == "tokens":
                        try:
                            tokens = int(val)
                        except ValueError:
                            tokens = None
                    else:
                        did = val
        _round(tokens, did)
        return
    rows = collect()
    notes = _load_notes()
    for row in rows:
        row["note"] = notes.get(row["doc"], "")
    _print_clusters(_cluster(rows, notes), len(rows))
    if "--json" in sys.argv:
        i = sys.argv.index("--json")
        fp = sys.argv[i + 1] if i + 1 < len(sys.argv) else "_failures.json"
        with io.open(fp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rows, ensure_ascii=False, indent=1))
        print("JSON ->", fp)


if __name__ == "__main__":
    main()
