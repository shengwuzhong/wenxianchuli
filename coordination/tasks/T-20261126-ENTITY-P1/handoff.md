# T-20261126-ENTITY-P1 交接

- 分支/提交：`agent/workbuddy/T-20261126-ENTITY-P1` / `b468d40`（含 P0 `d2fc259`）。
- 基金：同句全部课题号逐条保留，agency/program/grant_no 分列，名称与证据均为连续原文。
- 软件：支持整数版本、多版本共存；NumPy/SciPy/pandas/scikit-learn/Matplotlib/RStudio 不再归并为 Python/R。
- 数据集：排除 ICD/DSM 分类标准与 CiNii/NDL Search 文献检索平台。
- 后处理：NFKC + 空白 + 大小写归并；保留不同版本/课题号；仅参考文献脚注提及不进入实际使用产物。
- 验证：pipeline 109 OK（skip 30）；定向 18 OK；entity selftest 10/10；ner_lite selfcheck OK。
- 未展开：题录规则未复现新缺陷，未盲改；LLM 阅读序/跨批定位属 `ner_lite.py` owner 且需独立样本验证；未重写共享 out，未跑真实 LLM。
