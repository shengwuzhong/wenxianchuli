# -*- coding: utf-8 -*-
"""T-20261207-GUI-BADGE-BLIND20

对 20 篇逐篇做两件事：
  1) 重建 viewer_compare.html，从 HTML 里取「卷/期」后面真实渲染出的徽标文本与颜色 class
     （这是页面真正显示的东西，不是我从 metadata 推的）；
  2) 用 metadata 的 confidence.source / audit.issue 算「应有徽标」，与实渲染对比出 verdict。

verdict：
  对            —— 徽标文本与来源一致、颜色 class 一致、该有的冲突角标都在
  该有没显示     —— 页面上根本找不到卷/期徽标
  错            —— 文本或颜色与来源不符，或缺冲突角标

写 coordination/eval/gui_badge_blind20.csv。
"""
import collections
import csv
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "gui_badge_blind20.csv")
OUTPUT = os.path.join(ROOT, "coordination", "eval", "gui_badge_blind20.csv")
SHOTS = os.path.join(HERE, "shots")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

SRC_ZH = {"header_bare": ("页眉(OCR)", "ocr"), "filename": ("文件名·非OCR", "file"),
          "tongkwan_issue": ("通巻号", "tk"), "ledger": ("同刊账本", "ledger"),
          "regex": ("正则", "regex"), "none": ("未取到", "none")}
COLS = ["doc", "zone", "vol_source", "iss_source", "expect_badge", "actual_badge", "verdict",
        "conflict_badges", "note", "screenshot"]


def base_of(zone):
    return os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")


def badge_of(html, label):
    """取 `<b>卷</b> 值` 后面紧跟的 mfsrc 徽标与 mfconf 角标。"""
    mm = re.search(u"<b>%s(?: · [^<]*)?</b>" % label, html)
    if not mm:
        return None, []
    i = mm.start()
    seg = html[i:i + 900]
    # 到下一个 <b> 字段之前为止
    nxt = seg.find("<b>", 5)
    if nxt > 0:
        seg = seg[:nxt]
    m = re.search(r'<span class="mfsrc ([a-z]+)"[^>]*>([^<]*)</span>', seg)
    badge = (m.group(2), m.group(1)) if m else None
    confs = re.findall(r'<span class="mfconf"[^>]*>([^<]*)</span>', seg)
    return badge, [c.strip() for c in confs]


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    out = []
    for r in rows:
        doc, zone = r["doc"].strip(), r["zone"].strip()
        base = base_of(zone)
        mp = os.path.join(base, doc, "metadata.json")
        ap = os.path.join(base, doc, "metadata_audit.json")
        vp = os.path.join(base, doc, "viewer_compare.html")
        rec = dict((c, "") for c in COLS)
        rec.update({"doc": doc, "zone": zone,
                    "vol_source": r["vol_source"].strip(), "iss_source": r["iss_source"].strip()})
        if not os.path.isfile(mp):
            rec["verdict"] = "无产物"
            out.append(rec)
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        a = json.load(io.open(ap, encoding="utf-8")) if os.path.isfile(ap) else {}
        iss = a.get("issue") or {}

        html = io.open(vp, encoding="utf-8").read() if os.path.isfile(vp) else ""
        vb, vc = badge_of(html, "卷")
        ib, ic = badge_of(html, "期")

        want_v = SRC_ZH.get(r["vol_source"].strip(), (r["vol_source"].strip(), "regex"))
        want_i = SRC_ZH.get(r["iss_source"].strip(), (r["iss_source"].strip(), "regex"))
        rec["expect_badge"] = "卷=%s(%.0f) 期=%s(%.0f)" % (
            want_v[0], m.get("volume", {}).get("value") or 0, want_i[0], m.get("issue", {}).get("value") or 0)

        # 应有的冲突角标
        want_conf = []
        if iss.get("volume_conflict"):
            want_conf.append("⚠ 冲突")
        if iss.get("issue_dropped_same_as_volume") is not None:
            want_conf.append("⚠ 期=卷")
        if iss.get("issue_from_tongkwan") is not None:
            want_conf.append("通巻")
        got_conf = (vc or []) + (ic or [])
        rec["conflict_badges"] = "应有:%s 实有:%s" % (
            "/".join(want_conf) or "无", "/".join(got_conf) or "无")

        rec["actual_badge"] = "卷=%s 期=%s" % (
            ("%s[%s]" % (vb[0], vb[1])) if vb else "无",
            ("%s[%s]" % (ib[0], ib[1])) if ib else "无")

        probs = []
        if vb is None:
            probs.append("卷徽标缺")
        elif vb[0] != want_v[0] or vb[1] != want_v[1]:
            probs.append("卷徽标错(应%s/%s)" % (want_v[0], want_v[1]))
        if ib is None and m.get("issue", {}).get("value"):
            probs.append("期徽标缺")
        elif ib and (ib[0] != want_i[0] or ib[1] != want_i[1]):
            probs.append("期徽标错(应%s/%s)" % (want_i[0], want_i[1]))
        miss = [c for c in want_conf if c not in got_conf]
        if miss:
            probs.append("角标缺:" + "/".join(miss))
        if vb is None and ib is None:
            rec["verdict"] = "该有没显示"
        elif probs:
            rec["verdict"] = "错"
        else:
            rec["verdict"] = "对"
        rec["note"] = "；".join(probs) or "文本/颜色/角标均与来源一致"

        # 截图
        shot = os.path.join(SHOTS, doc + ".png")
        if os.path.isfile(vp):
            subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            "--window-size=1500,1100", "--screenshot=" + shot,
                            "file:///" + vp.replace("\\", "/")],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        rec["screenshot"] = os.path.basename(shot) if os.path.isfile(shot) else ""
        out.append(rec)

    with io.open(OUTPUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for x in out:
            w.writerow(x)

    print("wrote", OUTPUT, "rows", len(out))
    print("verdict:", dict(collections.Counter(x["verdict"] for x in out)))
    for x in out:
        print("%-42s %-6s %-6s %s | %s" % (
            x["doc"][:42], x["verdict"], "shot" if x["screenshot"] else "-",
            x["actual_badge"][:44], x["note"][:52]))


if __name__ == "__main__":
    main()
