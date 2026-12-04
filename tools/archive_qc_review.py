# -*- coding: utf-8 -*-
"""归档文献 A 版重评：重算 QC，回写 auto_note/doc_class/presence/qc_level_v2。

覆盖 A/B 两库的 archive/index.json。
默认 dry-run，只输出差异；--apply 才写索引。
写前备份到 coordination/backups/<task>/archive_index/<zone>/，
并生成 MANIFEST.json / RESTORE.md。旧字段 qc_level/qc_issues/note/reason 保留。
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import qc  # noqa: E402

TASK = "T-20261204-QC-B"
ALLOWED = ("auto_note", "doc_class", "type_special", "presence", "qc_level_v2",
           "qc_issues_v2", "qc_level_a", "reviewed_at", "review_task")


def load_history(fp):
    out = {}
    if not os.path.isfile(fp):
        return out
    with io.open(fp, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("doc"):
                out[rec["doc"]] = rec
    return out


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def review(index_fp, history, ner_root, zone="?"):
    rows = []
    if not os.path.isfile(index_fp):
        return rows
    arch_root = os.path.dirname(index_fp)
    with io.open(index_fp, encoding="utf-8") as fh:
        idx = json.load(fh)
    for i, (doc, it) in enumerate(sorted((idx.get("items") or {}).items()), 1):
        if i % 25 == 0:
            sys.stderr.write("[archive %s] %d\n" % (zone, i))
            sys.stderr.flush()
        if not it.get("has_out"):
            continue
        dd = os.path.join(arch_root, doc, "out")
        if not os.path.isfile(os.path.join(dd, "metadata.json")):
            rows.append({"doc": doc, "skip": "无 metadata"})
            continue
        r = qc.qc_of_dir(dd, doc=doc, ner_root=ner_root, run_state=history.get(doc))
        rows.append({
            "doc": doc,
            "old_level": it.get("qc_level") or "",
            "old_issues": it.get("qc_issues") or [],
            "new_level": r.get("level") or "",
            "new_issues": r.get("issues") or [],
            "doc_class": r.get("doc_class") or "article",
            "type_special": bool(r.get("type_special")),
            "presence": r.get("presence") or {},
            "auto_note": r.get("auto_note") or "",
            "integrity": r.get("integrity") or {},
        })
    return rows


def apply_one(zone, index_fp, rows, backup_root):
    arch_root = os.path.dirname(index_fp)
    with io.open(index_fp, encoding="utf-8") as fh:
        idx = json.load(fh)
    items = idx.get("items") or {}
    backup_dir = os.path.join(backup_root, zone)
    os.makedirs(backup_dir, exist_ok=True)
    before_fp = os.path.join(backup_dir, "before.json")
    shutil.copy2(index_fp, before_fp)
    before_sha = sha256(before_fp)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    updated = 0
    for r in rows:
        if "skip" in r or r["doc"] not in items:
            continue
        it = items[r["doc"]]
        immutable = {k: it.get(k) for k in ("sha256", "size", "pdf_name", "archived_at")}
        # 保留 A 版 v2 档位，便于回看"当时为什么是 nonregular"。
        if "qc_level_v2" in it and "qc_level_a" not in it:
            it["qc_level_a"] = it.get("qc_level_v2")
        it["auto_note"] = r["auto_note"]
        it["doc_class"] = r["doc_class"]
        it["type_special"] = r.get("type_special", r["doc_class"] != "article")
        it["presence"] = r["presence"]
        it["qc_level_v2"] = r["new_level"]
        it["qc_issues_v2"] = r["new_issues"]
        it["reviewed_at"] = now
        it["review_task"] = TASK
        for k, v in immutable.items():
            if it.get(k) != v:
                raise RuntimeError("immutable field changed: %s/%s/%s" % (zone, r["doc"], k))
        updated += 1

    tmp = index_fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(idx, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, index_fp)
    after_sha = sha256(index_fp)
    manifest = {
        "task": TASK, "zone": zone, "updated_at": now, "items": len(items),
        "updated": updated, "backup": before_fp,
        "before_sha256": before_sha, "after_sha256": after_sha,
        "allowed_fields": list(ALLOWED),
        "restore": "copy before.json over index.json, then reload GUI",
    }
    with io.open(os.path.join(backup_dir, "MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    with io.open(os.path.join(backup_dir, "RESTORE.md"), "w", encoding="utf-8") as fh:
        fh.write(u"# 恢复 %s archive/index.json\n\n" % zone)
        fh.write(u"任务: %s\n\n" % TASK)
        fh.write(u"```powershell\nCopy-Item '%s' '%s' -Force\n```\n\n"
                 % (before_fp, index_fp))
        fh.write(u"恢复后重启 GUI 或点「刷新」；本次只改备注/级别字段，"
                 u"不改 out/ 产物，不需要重跑抽取阶段。\n")
    return {"zone": zone, "items": len(items), "updated": updated,
            "backup": before_fp, "before_sha256": before_sha,
            "after_sha256": after_sha}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--zone", choices=("A", "B", "all"), default="all")
    ap.add_argument("--out", default=os.path.join(tempfile.gettempdir(),
                                                  "archive_qc_review_20261204.json"))
    ap.add_argument("--backup-dir", default=os.path.join(tempfile.gettempdir(),
                                                        "archive_qc_backup", TASK))
    a = ap.parse_args()

    hist_a = load_history(os.path.join(ROOT, "gui_runs.jsonl")) or {}
    hist_b = load_history(os.path.join(ROOT, "zones", "zone_b", "gui_runs.jsonl")) or {}
    targets = (
        ("A", os.path.join(ROOT, "archive", "index.json"),
         os.path.join(ROOT, "out_llm_trial"), hist_a),
        ("B", os.path.join(ROOT, "zones", "zone_b", "archive", "index.json"),
         os.path.join(ROOT, "zones", "zone_b", "out_llm_trial"), hist_b),
    )

    all_rows = []
    summaries = {}
    for zone, index_fp, ner_root, hist in targets:
        if a.zone != "all" and a.zone != zone:
            continue
        rows = review(index_fp, hist, ner_root, zone)
        for r in rows:
            r["zone"] = zone
        all_rows.extend(rows)
        summary = {}
        for r in rows:
            if "skip" in r:
                summary["skip"] = summary.get("skip", 0) + 1
                continue
            key = "%s -> %s" % (r["old_level"] or "pass", r["new_level"] or "pass")
            summary[key] = summary.get(key, 0) + 1
        summaries[zone] = summary

    payload = {"task": TASK,
               "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
               "n": len(all_rows), "summaries": summaries, "rows": all_rows}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps({"n": len(all_rows), "summaries": summaries}, ensure_ascii=False, indent=1))
    print("diff ->", a.out)

    if not a.apply:
        print("dry-run: 未写 archive/index.json（加 --apply 才写）")
        return

    applied = []
    for zone, index_fp, _ner_root, _hist in targets:
        rows = [r for r in all_rows if r.get("zone") == zone]
        applied.append(apply_one(zone, index_fp, rows, a.backup_dir))
    print(json.dumps(applied, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
