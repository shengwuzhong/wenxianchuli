# -*- coding: utf-8 -*-
"""NER-P2 真实模型 A/B: 旧韩文提示词 vs 新日文提示词(同模型/同解析/同重试)。

只读 out/，不写任何产物；key 由外部环境变量提供，不落盘。
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import ner_lite  # noqa: E402
import pipeline  # noqa: E402

OLD_PROMPT = (
    u"아래 텍스트에서 연구 지원(펀딩)의 기관·사업·과제명, 연구에 사용된 소프트웨어명, "
    u"과학 데이터셋·자료집명을 모두 찾아라.\n"
    u"규칙: 원문에 있는 명칭만; 원문을 그대로 복사(한 글자도 바꾸거나 고치지 말 것); "
    u"없으면 빈 배열; 설명·번호·코드블록 금지.\n"
    u"출력 형식: [{\"kind\":\"funding|software|dataset\",\"name\":\"...\"}]\n\n[텍스트]\n"
)

DOCS = ["2025_1", "43_10814", "9_1", "5_55", "00461_jssst_35_4_35_44", "00506_jssep_31_0_31_183", "01681_jsmemsd_2011_0_2011_35", "01532_jin_125_0_125_KJ00007563162", "01208_jkg_75_11_75_553", "00546_ciqs_2015_0_2015_124"]


def main():
    cfg = pipeline.load_cfg()
    llm = cfg.get("llm") or {}
    model = ner_lite.make_model(llm)
    new_prompt = ner_lite.PROMPT_BODY
    out = []
    for doc in DOCS:
        row = {"doc": doc, "arms": {}}
        for arm, prompt in (("old_ko", OLD_PROMPT), ("new_ja", new_prompt)):
            ner_lite.PROMPT_BODY = prompt
            product, audit = ner_lite.run_doc(doc, model, echo=lambda s: None, out_root=os.path.join(ROOT, "out"))
            c = audit["counts"]
            row["arms"][arm] = {
                "counts": {k: c.get(k) for k in ("batches", "blocks_succeeded", "input_coverage",
                                                 "nominations", "admitted", "dropped_anchor_miss",
                                                 "dropped_parse_fail", "errors_network",
                                                 "batch_retries", "records")},
                "records": [{"kind": r["kind"], "name": (r.get("name") or r.get("name_model") or "")} for r in product["records"]],
            }
        out.append(row)
        print("done", doc, flush=True)

    fp = os.path.join(ROOT, "coordination", "eval", "ner_p2_ab.json")
    io.open(fp, "w", encoding="utf-8").write(json.dumps({"model": model.model_name, "docs": out},
                                                        ensure_ascii=False, indent=1))
    for row in out:
        print("=====", row["doc"])
        for arm in ("old_ko", "new_ja"):
            a = row["arms"][arm]
            print("  %-6s records=%s admitted=%s anchor_miss=%s parse_fail=%s retries=%s cov=%s" % (
                arm, a["counts"]["records"], a["counts"]["admitted"],
                a["counts"]["dropped_anchor_miss"], a["counts"]["dropped_parse_fail"],
                a["counts"]["batch_retries"], a["counts"]["input_coverage"]))
            for r in a["records"]:
                print("      %-8s %s" % (r["kind"], r["name"][:60]))
    print("written", fp)


if __name__ == "__main__":
    main()


