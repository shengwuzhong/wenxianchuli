# T-20261125-NDL-UNINSTALL · 卸载 NDLOCR-Lite

**日期**：2026-11-25 17:15
**执行**：WorkBuddy（人类直接指示）
**结论**：NDLOCR-Lite 对 16 类实体提取准确率无收益（delta 严格为 0），连同其第 4 渠道接入一起清除；
未卸载前后的产物经 A/B 比对逐字节相同。

---

## 一、为什么卸载

`coordination/eval/ndl_entity_accuracy_report.md` 的实测结论：

- 所有实体抽取器（`metapy/*`、`ner_lite.load_blocks`）只读 `unified/`，而 ndl 只进 `merged/.../channels`，
  两条路径不相交 → 接入前后 **delta = 0**。
- 14 个失败案例的 GT 文本在 unified 中的存在度全部 **1.00**，即 OCR 没有漏读，是规则层没选中。
  换 OCR 源无法改善，瓶颈在段落归属、页首区识别、`front.py` 机构串切分。

## 二、删了什么

| 对象 | 大小 | 说明 |
|---|---|---|
| `D:\处理工具\2\_thirdparty\` | **647 MB** / 4,956 文件 | `ndl.zip` 166MB + `ndlocr-lite` 源码 188MB + `ndlvenv` 291MB + wheels/logs |
| `out_agent\deepseek\ndl_verify\` | **19 MB** | A/B 实验数据（52_230725 的 with_ndl / baseline / no_ndl 三版 unified） |
| pip 下载缓存（2026-11-25 09:00 后） | **302 MB** / 271 文件 | 装依赖时下载的 cv2 / onnxruntime / numpy 等；历史缓存 41MB 保留 |
| `%TEMP%\ndl_ab`、`%TEMP%\mc-ndl.log`、`%TEMP%\ndl_bk_path.txt` | 少量 | 我做的 A/B 沙箱与日志 |

合计释放 **≈968 MB**。

删除前清单见 `REMOVED_FILES.json`（逐条目文件数与字节）；
`ndl_verify` 删除前把 124 个文件的 sha256 存进 `ndl_verify_fingerprints.json`，日后要复核 A/B 结论仍有凭据；
pip 缓存的清理范围见 `pip_cache_purged.json`。

**未删**：`metapy/entity.py` 里的 `"NDL Search"` 是国立国会図書館サーチ这个**数据集名称**，与 NDLOCR-Lite 无关。

## 三、代码改动（5 个文件，-643 行）

| 文件 | 改了什么 |
|---|---|
| `merge_out.py` | 删 `NDL` 常量与 `render_channels()`；`adapt_channel` 去掉 `ch == NDL` 分支；`render_chs` 固定为 `CH` 三家。保留 `core`/`core_blocks` 的"merged 只放三家"结构，注释改为中性表述——将来接任何行级渠道仍是同一约束 |
| `pipeline.py` | 删 `chans.setdefault("ndl", None)`、`raw/ndl` 本地产物探测、`jobs` 里的 ndl 适配项、渠道来源汇总与 `_nch` 里的 ndl |
| `pipeline_io.py` | `scan_inbox` 删 `elif "__ndl" in nl` 分支 |
| `viewer.py` | `_CMP_DOT` / `_CMP_CN` 去掉 ndl；对照渠道元组去掉 ndl；列数自适应注释改为中性 |
| `tools/ndl_shadow.py` | **整文件删除**（597 行，NDLOCR 产物 → `page_N.json` 的转换器，程序没了就是死代码） |

保留的部分：`adapt_page_jsons()` 函数本身未动——它是通用的归一化坐标适配器，其他入口也在用。

## 四、验证（卸载后）

| 项 | 结果 |
|---|---|
| **A/B 逐字节** | 3 篇真实文档（1 页 / 2 页 / 10 页，共 13 个 `page_N.json` + 3 个 `merged.json`）改动前后 **16/16 sha256 相同**，块数 107/533/1 与基线一致 |
| **全量单测** | `128 tests OK (skipped=30)`，与卸载前一致（项目解释器 Python311） |
| **端到端** | 沙箱内跑完整 `pipeline.py` → EXIT=0；三渠道 OK（MinerU 29 块 / dots 37 / paddle 41）；产物齐全：`merged/`、`unified/`、`index.html`、`viewer_compare.html` + 三个单渠道 viewer、`metadata{,_audit,_normalized}.json` |
| **产物内容** | `viewer_compare.html` 中 `ndl`/`NDLOCR` 出现 **0** 次，渠道栏只有 MinerU / dots.ocr / PaddleOCR；`merged.json` 的 `channels` 只有三家 |
| **数据** | `out/`、`zones/zone_b/out/`、两个 `archive/`、`out_agent/`、`inbox/`、`examples/` 全扫：`raw/ndl` 与 ndl 命名文件 **0 处**（接入以来从未有 ndl 产物落库，本来就没跑过） |
| **未受影响** | `out/` 877 篇、`zones/zone_b/out/` 750 篇，与归档后的数字一致 |

## 五、如何恢复

代码恢复（不含程序本体）：

```bat
cd /d D:\处理工具\2\multidoc-ocr-compare-main
xcopy /Y coordination\backups\T-20261125-NDL-UNINSTALL-20261125-170135\*.py .
```

`MANIFEST.json` 里每个副本都有 sha256，可用它核对。若要恢复 `tools/ndl_shadow.py`，同一目录下也有副本。

程序本体已删，需重新安装：

```bat
:: 1) 取源码（原先走 gh-proxy 下载 zip）
::    https://github.com/ndl-lab/ndlocr-lite
:: 2) 建独立 venv 并装依赖（注意 PyYAML 6.0.1 无 cp313 轮子，需改版本）
python -m venv D:\处理工具\2\_thirdparty\ndlvenv
D:\处理工具\2\_thirdparty\ndlvenv\Scripts\pip install -r requirements.txt
```

装完把 `raw/ndl/page_N.json` 放进文档目录、把第 4 渠道代码恢复回来，即回到 2026-11-25 14:00 的状态。
但**不值得**：见第一节，它对实体准确率没有收益。
