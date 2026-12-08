# -*- coding: utf-8 -*-
"""T-20261208-ENTITY-LOCATE / annotate.py

把 95 行逐篇判定写回 coordination/eval/tasks_inputs/entity_rule_targets.csv。

写盘前硬断言（任一不过 SystemExit(1)，不写文件）：
  1. anchor 非空时，必须能在该篇 unified 里找到，且 offending 是**该块原文的连续子串**；
  2. 指定了 uid 的，该块必须存在且页码一致；
  3. 行数 95，doc/cls 与输入逐一对应。

cause（卡片口径 6 类）: 值截断 / 多值粘连 / 命中错误行 / 语种混用 / 应判无(源缺失) / 其它
blocker（真正卡住的环节，给集成侧排序用）:
  词典·软件 / 词典·数据集 / 后缀 / 机关 / accession / 基金触发 / 基金词典 / 编号 /
  词边界 / 块类型 / in_ref页 / head块 / 合并 / raw字段 / LLM / gold / 无
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "entity_rule_targets.csv")

# i: (cause, blocker, mech, anchor, uid, page, expect_fix, note)
# anchor="" 表示文本层没有该表述（源缺失），offending 写空并在 note 说明。
D = {
1: ("应判无(源缺失)", "gold", "评测·gold 过度具体",
    "Utsunomiya", "u0_0", 1,
    "无需改规则：gold 括号内的「monthly precipitation and average temperature， 2000 and 1971–2000」在本文任何块都不存在",
    "全文只出现地名 Utsunomiya（作者机构地址 p1/u0_0 与 p2 正文）。gold 是评测者按语义补写的观测站描述 → 建议回改 gold 或标为不可判"),
2: ("其它", "in_ref页", "_extract_datasets 只读非 in_ref 页",
    "平成25年版障害者白書", "u3_1", 4,
    "数据集也要能读 in_ref 页（或在评测口径上排除参考文献条目）——本条 gold 直接来自参考文献 [1]",
    "命中 p4/u3_1 与 u3_7，均为参考文献条目；数据集块集合 include_ref=False 故整页不可见。gold 取值等同于「把参考文献当数据来源」，口径需先定"),
3: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 Cluster Creator Kit",
    "Cluster Creator Kit", "u1_5", 2,
    "_SOFTWARE_DICT 补 Cluster Creator Kit / Unity / Cluster（日文语料常用）",
    "LLM 只给了 Cluster 与 Unity 两条；gold 的第三个 Cluster Creator Kit 在 p2/u1_5 与 p1/u0_7 表格里都有"),
4: ("其它", "基金词典", "_FUNDING_PROGRAM 缺项目名",
    "Utilization and Sequestration", "u3_8", 4,
    "_FUNDING_PROGRAM 不收「XX program, 机构」这种写法；可加「(?:Research |)Program(?:me)?，?\\s*[A-Z]{3,}」形态",
    "该句在 p4/u3_8（in_ref 页，基金块集合包含 in_ref 故可见），但项目名不在词典、也没有编号 → _is_funding_sent 通过后无 agency/program/no 可收"),
5: ("命中错误行", "raw字段", "_rule_records 把整句写进 raw",
    "respectively. This work was supported", "u3_3", 4,
    "评测取值应改 name_model（=Ministry of Education…）；若坚持用 raw，则 raw 只该存被收下的那一段而不是整句",
    "name_model 正确且等于 gold；pred 却是 raw 整句。**本条是 85/95 同源问题的样本**"),
6: ("命中错误行", "LLM", "LLM 取脚注机构行而非致谢句",
    "科学技術振興機構さきがけ", "u0_5", 1,
    "LLM 提名需排除「1) 机构」式脚注行；或 _merge_records 优先采纳与「本研究は…」共现的写法",
    "gold「JST 戦略的創造研究推進事業さきがけ」在 p6/u5_7 致谢句；pred 取 p1/u0_5 脚注的机构简写（同一资助方，属语种/写法变体）"),
7: ("其它", "后缀", "_DATASET_SUFFIX_* 不认描述型",
    "フリーの顔座標データ", "u0_10", 1,
    "「フリーの顔座標データ [3]」是描述串而非资料名；建议不强求，改 gold 或在 _clean_ds_name 剥 [n] 后按「データ」弱后缀试收",
    "gold 自身带引用标号 [3] → 存疑。原文「[3] のフリーの顔座標データであり」"),
8: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 OpenGL",
    "OpenGL", "u2_6", 3,
    "_SOFTWARE_DICT 补 OpenGL / OpenGL ES",
    "规则只认出 SPW 一类；OpenGL 在 p3/u2_6「ライブラリは OpenGL を使用した」。gold 的「c 言語」是编程语言不算软件 → 该条 gold 部分存疑"),
9: ("多值粘连", "raw字段", "_extract_funding 逐句造一条，raw=整句",
    "a grant-in-aid for Scientific Research (No. C20590829)", "u4_11", 5,
    "同一句里的多个资助方应各成一条（gold 是 3 条）；raw 只存本条的资助片段",
    "pred 一条含 3 个资助方；gold 拆成 3 条"),
10: ("值截断", "词典·软件", "_SOFTWARE_DICT 缺 日文工具名 + raw 带书名号",
     "カシミール 3D", "u2_13", 3,
     "补 カシミール3D / ホームページ・ビルダー / MANDARA / 地図を描く / 住所2KML；MANDARA 需保留「地理情報分析支援システム」全称",
     "pred 9 条缺 Excel（词典本有，见注）；MANDARA 被截成裸名。Excel 漏因未查明，建议复现"),
11: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 z-Tree/lme4/lmerTest/ggplot2",
     "z-Tree", "u5_14", 6,
     "补 z-Tree / lme4 / lmerTest / ggplot2 等 R 生态包名",
     "gold 的 R 文本层只有单个字母 R（未命中），其余 4 个都在正文可定位"),
12: ("多值粘连", "LLM", "LLM 名字带引文年份/作者",
     "ANEW database (Bradley & Lang", "u0_5", 1,
     "LLM 名不得含「(作者, 年)」；_merge_records 采纳规则名时可截到引文前",
     "pred「ANEW database (Bradley & Lang, 1999; for L1)」；gold 只要库名。另 pred 多出 BNC / New Academic Word List"),
13: ("命中错误行", "LLM", "LLM 把正文提到的平台当软件",
     "DAVID", "u9_3", 10,
     "与 01209 同类：需在 LLM 侧区分「本研究使用的工具」与「正文提及/引用他人工具」",
     "gold 的 SuperLab 5.0 在 p7/u6_4（词典缺该名）；pred 反而收了 DAVID"),
14: ("多值粘连", "后缀", "_DATASET_SUFFIX_STRONG 的 group(1) 吞掉并列书名",
     "『文部省年報』、『官報』", "u1_4", 2,
     "group(1) 里遇「、『」应截断；raw 不该跨并列项",
     "name_model=文部省年報（正确），raw 却是三项并列 → 又是 raw 当值"),
15: ("其它", "基金触发", "_ACK 无「委託研究」",
     "通信・放送機構の行う", "u1_17", 2,
     "_ACK 补 委託研究 / 受託研究 / 共同研究費；或把「〜として行われた」纳入致谢句式",
     "句在 p2/u1_17：* この研究は、通信・放送機構の行う…委託研究として…"),
16: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 STAT FLEX",
     "STAT FLEX", "u1_3", 2,
     "补 STAT FLEX（アーテック）",
     ""),
17: ("其它", "词典·软件", "_SOFTWARE_DICT 的 Origin 别名不含裸 Origin",
     "Origin 6.0j", "u1_5", 2,
     "Origin 的别名要从 originpro/originlab 扩到裸 origin（配版本号语境）",
     ""),
18: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 SENKIN/CHEMKIN2",
     "SENKIN", "u1_6", 2,
     "补 KIVA / SENKIN / CHEMKIN 系列（燃烧领域）",
     "KIVA 已抽到，另两个漏"),
19: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 Xcalibur",
     "Xcalibur", "u1_12", 2,
     "补 Xcalibur（Thermo）",
     ""),
20: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 MIKE by DHI",
     "MIKE by DHI", "u4_8", 5,
     "补 MIKE 系列（DHI）",
     ""),
21: ("其它", "LLM", "LLM 多出普通资料名 + 漏 2 条",
     "K-NET", "u2_6", 3,
     "「気象庁」「空中写真」这类机构/载体不该当数据集；同时 20万分の1日本シームレス地質図 / 阿蘇火山地質図 漏抽",
     "pred 9 条里 7 条是泛化资料；gold 3 条中 1 条文本层无（K-NET・KiK-net 合成名）"),
22: ("命中错误行", "LLM", "LLM 把 CNN 模型名当软件",
     "AlexNet", "u0_14", 1,
     "模型名（AlexNet/GoogLeNet/LeNet）不是软件；需在 LLM 侧加负例或后置过滤",
     "gold 的 DIGITS 4.0 / CUDA 8.0 / CuDNN / Caffe 全在 p2/u1_3，规则与 LLM 都没收到"),
23: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 IntelliSuite",
     "IntelliSuite", "u2_5", 3,
     "补 IntelliSuite",
     ""),
24: ("多值粘连", "合并", "_merge_records 把两个编号并成一条",
     "JP19H02154", "u1_11", 2,
     "同句多编号应各成一条（gold 2 条）",
     "pred「JSPS 科研費 JP19H02154, JP20H05886」"),
25: ("其它", "gold", "gold 含文本层没有的一条",
     "外国人雇用に関する特別調査", "u1_14", 2,
     "内閣府「外国人労働者の受け入れに関する世論調査」在全文不存在 → 建议回改 gold",
     "其余 3 条均已正确抽出"),
26: ("其它", "词典·软件", "_SOFTWARE_DICT 不收描述型软件名",
     "潮流計算プログラム", "u4_6", 5,
     "「潮流計算プログラム L 法」属自研程序，可不收；如要收需「プログラム」后缀规则",
     ""),
27: ("应判无(源缺失)", "gold", "评测·gold 文本层无",
     "", "", 0,
     "无需改规则：gold「国土地理院 1:25,000 地形図「Kotaki」「Echigohiraiwa」」在全文不存在",
     "全文只有地形図/国土地理院 的一般表述 → gold 存疑"),
28: ("命中错误行", "编号", "_FUNDING_NO_STRICT 在参考文献里命中",
     "Grant-in-Aid for Young Scientists", "u13_10", 14,
     "致谢句只在 in_ref 页时，要排除参考文献条目内部的编号（按 [n] 行首/年份括号判断）",
     "gold 是 p12/u11_8 的整句；pred 取 p14 参考文献 [..] 里的 Grant-in-Aid 串"),
29: ("命中错误行", "词典·数据集", "_DATASET_SUFFIX_STRONG 的「地形図」在其他页命中",
     "海底地形図", "u7_5", 8,
     "数据集应按「数据来源句」定位（共现 使用/提供/基づく），不是全文第一个后缀命中",
     "gold 在 p2/u1_3「Digital data from the Japan Coast Guard…」；pred 是 p8 的另一处"),
30: ("其它", "LLM", "LLM 把一条组合名拆成两条",
     "Eora（オーストラリア）", "u4_1", 5,
     "组合式数据来源（Eora と UNCTAD の…データ）应按 gold 合成一条，或评测侧接受拆分",
     "gold 1 条 vs pred 2 条，语义等价但边界不同"),
31: ("命中错误行", "词典·数据集", "弱后缀在其他页命中",
     "認識用船名データベース", "u0_12", 1,
     "同 01291：按「数据来源句」定位",
     "gold 的朝日新聞/日本経済新聞 那条文本层无 → 该条存疑；pred 的「認識用船名データベース」是 p1 另一处"),
32: ("值截断", "LLM", "LLM 名丢括号说明",
     "Besttrack data", "u0_7", 1,
     "gold 记「Besttrack data（Regional Specialized Meteorological Center…）」；LLM 只给裸名",
     "另 MOVE/MRI.COM 漏抽（词典缺）"),
33: ("值截断", "编号", "_extract_funding 只回编号不回项目名",
     "18750194", "u2_2", 3,
     "有编号时 name 应保留「平成18年度科学研究費補助金(若手研究(B)，課題番号18750194)」全串，而不是裸号",
     "gold 是全串；pred 只剩编号（另多出 2006B1024）"),
34: ("其它", "head块", "cross_page.role=head 的正文块被 load_body_blocks 丢弃",
     "SPSS 16.0 for Windows", "u4_7", 5,
     "该块标 head 且 from=u3_13，但 u3_13 只有 30 字（水印）→ 664 字正文连同 SPSS 一起从 body 消失。需修 merge_out 的跨页合并目标",
     "见 handoff §4「假合并」：95 篇里 90 个 head 块正文远长于 from 目标"),
35: ("命中错误行", "基金触发", "_is_funding_sent 阈值过松（机构名+支援即收）",
     "⑥子育て支援事業", "u0_10", 1,
     "须同时有「本研究/本調査」主语或致谢动词紧邻机构名",
     "pred 是正文政策名（厚生労働省，2017）；gold 在 p7/u6_5 学会研究助成"),
36: ("其它", "gold", "gold 第 2 条是合成描述",
     "", "", 0,
     "「各都道府県作成の…報告書 2019年データ（約2万活動組織）」是评测侧合成描述，全文无此串 → 回改 gold",
     "第 1 条已正确；pred 多出一条报告书"),
37: ("其它", "in_ref页", "数据集块集合不含 in_ref 页",
     "E-Stat 木材統計調査", "u4_8", 5,
     "同 00124：数据集需读 in_ref 页（此页是参考文献 [3][4] 的引用）",
     "另一条「資源エネルギー庁 B表…」也在同一 in_ref 页"),
38: ("其它", "gold", "gold 是自建系统",
     "病床予約システム", "u0_4", 1,
     "「病床予約システム（レジメン登録機能…）」是院内自建系统，是否算 software 需定口径",
     "pred 反而收了 SPSS 与ファイルメーカー（正文别处）"),
39: ("其它", "后缀", "「〜会の統計」描述型",
     "日本産業機械工業会の統計", "u0_20", 1,
     "可加「(協会|工業会|学会)の統計」形态；否则改 gold",
     ""),
40: ("值截断", "后缀", "group(1) 不含机构前缀",
     "平成14年度情報通信白書", "u1_12", 2,
     "group 应从「総務省「…白書」」整体取，而不是从书名号内开始；香港センサス 同样丢了「統計局」",
     "gold「総務省「平成14年度情報通信白書」」/「香港センサス統計局」；pred 各少一段"),
41: ("其它", "in_ref页", "数据集块集合不含 in_ref 页",
     "JCPDS 26-1479", "u3_7", 4,
     "同 00124/02115",
     "该串在参考文献 [1] 里"),
42: ("其它", "accession", "_extract_datasets 无 accession 号分支",
     "NP_955618", "u5_6", 6,
     "补「[A-Z]{1,2}_?\\d{5,}」accession 形态（配合 データ/配列/GenBank 语境）",
     "gold 5 条里 4 条是 NP_ 号"),
43: ("其它", "accession", "同上",
     "AB050439", "u1_17", 2,
     "同上；gold 7 条全是 AB/L/X/U/J 开头 accession",
     "pred 只收了库名 DDBJ/GenBank/EMBL"),
44: ("值截断", "编号", "只回编号",
     "99L01203", "u5_20", 6,
     "同 01597：name 应含资助项目名",
     "gold「Research for the Future Program of the Japan Society for the Promotion of Science (JSPS-RFTF97L01203)」"),
45: ("值截断", "编号", "只回编号",
     "23K09266", "u6_12", 7,
     "同 01597",
     "gold「JSPS KAKENHI (ID No. 23K09266 and Kao Crescent award to E. …)」，另漏 JSPS Cooperative Research Program 一条"),
46: ("值截断", "词典·软件", "版本/商标被丢",
     "MATLAB® 7.0", "u5_7", 6,
     "版本号要右向外延到「®/™ + 数字.数字」；LabView 也漏（词典缺 LabView）",
     "pred 只有 MATLAB"),
47: ("其它", "基金词典", "中国基金不在 _FUNDING_AGENCY",
     "National Natural Science Foundation of China", "u5_5", 6,
     "_FUNDING_AGENCY 已有 NSFC 中文/英文，但此处是带编号的整句，需编号+机构共同成立；实际未成条",
     "gold 3 条（国家自然科学基金/湖南省自然科学基金/湖南省科技计划）；pred 只给了 12C0393"),
48: ("其它", "后缀", "描述型数据集",
     "唐津魚市場", "u2_5", 3,
     "「唐津魚市場で撮影した魚画像データ（1308 枚，5 種）」属自建数据集，需「データ（…枚…）」形态或改 gold",
     ""),
49: ("其它", "in_ref页", "数据集块集合不含 in_ref 页",
     "農林業センサス", "u8_0", 9,
     "同 00124；三条都在 p9 的参考文献/资料表里",
     "gold 三条（農林業センサス/農業構造動態調査報告書/就業構造基本調査）同块"),
50: ("其它", "块类型", "值在 Picture 块的图注里",
     "国土地理院基盤地図情報", "u1_3", 2,
     "数据集块集合应纳入 Picture（图注常写数据来源），或至少纳入 Caption",
     "u1_3 类型是 Picture，text 里带「陰影起伏図の作成には国土地理院基盤地図情報数値標高モデル」"),
51: ("其它", "词典·软件", "_SOFTWARE_DICT 有 QGIS 但值在 Picture 块",
     "QGIS", "u1_3", 2,
     "QGIS 词典已有；本条是块类型问题（Picture）",
     "pred 只有 SPW Ver. 2"),
52: ("其它", "后缀", "「〜が開示した〜データ」描述型",
     "国土交通省が開示した堆砂データ", "u0_5", 1,
     "可加「(省|庁|機構)が(開示|公開)した.+データ」形态",
     ""),
53: ("多值粘连", "raw字段", "整句一条含两个资助",
     "河川環境財団研究助成と", "u0_5", 1,
     "同 00492：一句多资助应各成一条；另 pred 多出裸 Cfa",
     "gold 2 条（河川環境財団研究助成 / 文科省 SI-CAT）"),
54: ("其它", "LLM", "LLM 多出 3 条 + 漏 1 条",
     "国土数値情報（国土交通省，2009）", "u2_7", 3,
     "LLM 名不应带「（机构，年）」；「公共用水域水質測定結果」漏抽",
     ""),
55: ("应判无(源缺失)", "gold", "gold 的 R 文本层无",
     "", "", 0,
     "无需改规则：该篇无 R 的任何出现（正文只有 SPW Ver. 2）→ gold 存疑",
     ""),
56: ("其它", "后缀", "弱后缀「データベース」需上下文，名字自带该词时反而被排除",
     "熱力学データベース MALT", "u7_13", 8,
     "「X データベース Y」形态（名字在前、产品名在后）应能收；现按名字之后 40 字找上下文，命不中",
     ""),
57: ("其它", "基金触发", "_ACK 无「委託事業」",
     "電源開発促進対策特別会計法", "u9_9", 10,
     "同 00569：补 委託事業/受託事業",
     "gold 是长句（〜に基づく文部科学省からの委託事業「…」（東京工業大学））"),
58: ("其它", "gold", "gold 内部重复（xgboost 与 XGBoost 同物）",
     "xgboost", "u0_6", 1,
     "gold 去重后 pred 已全中",
     "pred 4 条 = gold 5 条去重"),
59: ("其它", "后缀", "「標準気象データ（東京）」不命中",
     "標準気象データ", "u3_13", 4,
     "可加「標準.+データ」形态或补 気象データ 词典",
     ""),
60: ("其它", "基金词典", "英文项目名不在 _FUNDING_PROGRAM",
     "Long-Term Research Project", "u4_11", 5,
     "补「Long-Term Research Project」类长名；或允许「(Project|Program) in [A-Z]{3,}」",
     ""),
61: ("其它", "后缀", "机构+资料名组合",
     "公益財団法人東京都予防医学協会", "u0_5", 1,
     "「機構 定期健康診断データベース」应整体成条；gold 第 2 条文本层无",
     ""),
62: ("其它", "基金词典", "SIP/ImPACT 立项名不在词典",
     "SIP（戦略的イノベーション創造プログラム）", "u3_5", 4,
     "补 SIP / ImPACT 及「プログラム）「…」」形态",
     "pred 反而收了 p2 正文里的国プロ名"),
63: ("命中错误行", "机关", "_DATASET_ORG 只凭「データ」共现就收机关名",
     "気象庁", "u0_5", 1,
     "机关名要收到「作为数据来源」的句子里（提供/使用/基づく），不是任意共现",
     "gold 是 p1/u0_8「NTTレゾナント社のgooリサーチ」"),
64: ("多值粘连", "raw字段", "整句一条含两个研究",
     "平成14年度京都大学防災研究所特定共同研究", "u1_8", 2,
     "同 00492；gold 3 条 pred 2 条",
     ""),
65: ("其它", "in_ref页", "数据集块集合不含 in_ref 页",
     "社会医療診療行為別調査", "u8_3", 9,
     "同 00124",
     "该串在参考文献条目里"),
66: ("其它", "LLM", "LLM 多出 5 条（各种年份/国别普查）",
     "英領期センサス1901", "u11_1", 12,
     "「1983 年センサス」「英領期の人口センサス」这类需按 gold 的粒度归一；多出项应过滤",
     "gold 3 条中 1 条漏（2014年センサス）"),
67: ("其它", "词典·数据集", "ENSEMBL 因词边界被 EMBL 别名挡掉；gnomAD 词典无",
     "ENSEMBL", "u1_3", 2,
     "_alias_rx 对「embl」要求左右非字母数字 → ENSEMBL 命中不了；补 ENSEMBL 独立词条 + gnomAD",
     "PDBj 被并进 PDB（b_in_a）"),
68: ("值截断", "编号", "只回编号",
     "JP18am0101065", "u10_6", 11,
     "同 01597；gold 是「Basis for Supporting Innovative Drug Discovery and Life Science Research (BINDS)…」",
     ""),
69: ("值截断", "词典·软件", "版本后缀被丢",
     "ANSYS Fluent 13.0", "u0_4", 1,
     "ANSYS 应右向外延到 Fluent 13.0；ICEM 13.0 也在正文但词典缺",
     "pred 只有 ANSYS"),
70: ("其它", "后缀", "长描述型",
     "東京都福祉サービス第三者評価", "u2_6", 3,
     "「…における利用者調査結果（とうきょう福祉ナビゲーション）」需「調査結果（…）」形态",
     ""),
71: ("其它", "词边界", "_alias_rx 的 (?![A-Za-z0-9]) 挡住紧贴版本号的写法",
     "SPSS21.0", "u1_9", 2,
     "右边界允许紧跟数字（SPSS21.0 / SPSS16.0 是日文常见写法），改用「(?![A-Za-z])」或特判版本号",
     "「統計処理はSPSS21.0を用い」：spss 后是 2 → 被挡"),
72: ("其它", "后缀", "英文资料名（Statistical Data on …）",
     "Statistical Data on Nursing Service", "u0_4", 1,
     "英文语料需「Statistical Data on …」「Report on …」形态",
     "gold 3 条全在 p1/u0_4 与 p10/u9_2"),
73: ("其它", "基金触发", "「研究費」（无助成/支援）不触发",
     "大阪医科薬科大学医学研究支援センター", "u5_4", 6,
     "_ACK 有「研究費」但该句是「共同研究プロジェクト研究費」→ 需 支援センター/研究費 的组合判定",
     ""),
74: ("值截断", "raw字段", "pred 缺机构与年份范围",
     "農業経営統計調査", "u0_8", 1,
     "gold「農林水産省 農業経営統計調査 畜産物生産費統計（2013年～2015年）」；pred 两个裸名",
     "另 gold 2 条文本层无（家畜改良事業団 牛群検定記録 是合成）"),
75: ("其它", "基金触发", "「委託プロジェクト研究」不触发",
     "農林水産省委託プロジェクト研究", "u5_2", 6,
     "同 00569/00256：补 委託プロジェクト",
     ""),
76: ("应判无(源缺失)", "gold", "gold 文本层无",
     "", "", 0,
     "无需改规则：全文无「みりん製造企業・化工でんぷん製造企業からの受託研究費」→ gold 存疑",
     "pred 只剩乱码 1882（另属编号噪声）"),
77: ("其它", "后缀", "漏「広島県果樹農業振興計画」；pred 反而更长",
     "広島県果樹農業振興計画", "u4_3", 5,
     "「…計画」类资料名需单独形态；pred 的「神奈川県の近代的果樹園経営の指標」比 gold 多前缀，属归一问题",
     ""),
78: ("其它", "gold", "gold 前 2 条文本层无",
     "地球環境に関するデータベース", "u4_7", 5,
     "「Webページアーカイブ（1999年以降、200億ページ以上）」「Twitter・ブログのクロールデータ」都不在原文 → 回改 gold",
     "第 3 条可抽但未抽"),
79: ("值截断", "LLM", "LLM 丢括号说明",
     "標準ディジタル画像データベース", "u0_1", 1,
     "gold 带「（胸部腫瘤陰影像および非腫瘤陰影像）」，pred 裸名；另「マンモグラフィ典型症例画像データベース」漏",
     ""),
80: ("其它", "gold", "gold 1 条文本层无 + LLM 多 2 条",
     "", "", 0,
     "两条 gold 都不在文本层：「S·F·X KnowledgeBase」与「CrossRef MDDB」（全文只有裸 CrossRef）→ 回改 gold",
     ""),
81: ("其它", "词典·软件", "_SOFTWARE_DICT 缺 S・F・X / OpenURL Generator / LinkFinderPlus",
     "S・F・X", "u0_1", 1,
     "补这三个（图书馆链接解析领域）",
     "三条全漏"),
82: ("多值粘连", "raw字段", "整句一条含两个资助",
     "the Asahi Glass Foundation (to HT) and by", "u1_6", 2,
     "同 00492：一句多资助各成一条；「(to XX)」括号应剥",
     "gold 2 条 pred 1 条"),
83: ("其它", "块类型", "值在 Section-header 块里（正文挂在小节头下）",
     "SPSS Version 14.0", "u3_5", 4,
     "Section-header 块常带正文（「Statistical analysis\\nThe SPSS…」）：软件/数据集抽取应纳入该类型",
     "u3_5 类型 Section-header，不在 CONTENT_TYPES|Caption"),
84: ("其它", "后缀", "描述型（UGC 数据集）",
     "Instagram投稿写真データ", "u0_1", 1,
     "「XX投稿写真データ」形态或改 gold；gold 第 2 条「4観光スポットの公式サイト掲載写真・説明文」文本层无",
     ""),
85: ("其它", "LLM", "MeCab 被 mecab-ipadic-NEologd 覆盖；多出 NaiveBayes",
     "NaiveBayes", "u3_13", 4,
     "同 01150：长短名共存时两条都要留；NaiveBayes 属算法非软件",
     "gold 4 条 pred 4 条，命中 3（MeCab 被并）"),
86: ("其它", "词典·软件", "ASP.net 词典无（Oracle9i 已中）",
     "ASP.net", "u0_7", 1,
     "补 ASP.net / .NET",
     ""),
87: ("其它", "基金触发", "长句含两个资助方，规则未成条",
     "船舶からのCO2削減技術開発支援事業", "u7_12", 8,
     "「委託/補助対象事業として選定を受け、…財団の助成」这类需按分句各取",
     ""),
88: ("其它", "后缀", "弱后缀上下文不足",
     "KGデータベース", "u0_9", 1,
     "「KGデータベース」名字自带 データベース，需在名字**之前**也找一次上下文",
     ""),
89: ("其它", "后缀", "「学会の統計調査」形态",
     "日本透析医学会の統計調査", "u1_3", 2,
     "可加「(学会|協会)の統計調査」形态",
     ""),
90: ("命中错误行", "LLM", "取到参考文献里的科研費条目",
     "科学研究費補助金 肝炎等克服政策研究事業", "u6_3", 7,
     "与 01281 同类：致谢句在 p6/u5_11「本調査は，アッヴィ合同会社の研究助成金提供により実施した．」，pred 却取 p7 参考文献",
     "gold 是那句致谢全句"),
91: ("其它", "后缀", "遥感数据名",
     "IKONOS", "u4_3", 5,
     "可加「(IKONOS|QuickBird|Landsat)\\s*.+画像」形态",
     ""),
92: ("其它", "词典·软件", "词典缺 Definiens/eCognition",
     "Definiens", "u0_6", 1,
     "补 Definiens / eCognition",
     ""),
93: ("命中错误行", "基金触发", "阈值过松，收了正文机构名",
     "厚生労働省", "u1_3", 2,
     "同 01827：需致谢主语约束；gold 的「公益社団法人JR西日本あんしん社会財団の平成 年度研究助成」在 p8/u7_3",
     "pred 3 条全是正文出现的省厅/科研費名"),
94: ("多值粘连", "raw字段", "整句一条含两个项目",
     "JST先端的低炭素化技術開発事業（ALCA）および", "u4_7", 5,
     "同 00492：按「および/ならびに/、」切分；产総研コンソーシアム 那条漏",
     "gold 3 条 pred 1 条"),
95: ("其它", "基金词典", "英文项目名不在 _FUNDING_PROGRAM",
     "This study was a research project", "u5_3", 6,
     "补「research project for …」形态（本项目为农林水产省「先端技術を活用した農林水産研究高度化事業」）",
     ""),
}


def fold_map(t):
    buf, idx = [], []
    for i, ch in enumerate(t or ""):
        if ch.isalnum():
            buf.append(ch.lower())
            idx.append(i)
    return "".join(buf), idx


def load_pages(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ud = os.path.join(base, doc, "unified")
    if not os.path.isdir(ud):
        return None
    out = {}
    for n in os.listdir(ud):
        m = re.match(r"page_(\d+)\.json$", n)
        if m:
            out[int(m.group(1))] = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
    return out


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    assert len(rows) == 95, len(rows)
    bad, out = [], []
    for i, r in enumerate(rows, 1):
        if i not in D:
            bad.append("%02d 缺判定" % i)
            continue
        cause, blocker, mech, anchor, uid, page, fix, note = D[i]
        doc, zone = r["doc"].strip(), r["zone"].strip()
        rec = dict(r)
        rec.update({"cause": cause, "blocker": blocker, "mech": mech,
                    "expect_fix": fix, "note": note})
        if anchor:
            pages = load_pages(doc, zone)
            if pages is None:
                bad.append("%02d 无 unified" % i)
                continue
            found = None
            for pg in sorted(pages):
                for u in pages[pg]["unified"]:
                    if uid and u["uid"] != uid:
                        continue
                    t = u["main_text"] or ""
                    ft, idx = fold_map(t)
                    ns = "".join(ch.lower() for ch in anchor if ch.isalnum())
                    for cut in (len(ns), 20, 14, 8):
                        probe = ns[:cut]
                        pos = ft.find(probe) if probe else -1
                        if pos < 0:
                            continue
                        k = idx[pos]
                        n = min(max(len(anchor), 12), len(t) - k)
                        found = (pg, u["uid"], u["type"], t[k:k + n].strip())
                        break
                    if found:
                        break
                if found:
                    break
            if not found:
                bad.append("%02d anchor 未命中: %r" % (i, anchor))
                continue
            pg, uid2, typ, off = found
            rec["block_uid"], rec["page"] = uid2, str(pg + 1)
            rec["offending"] = re.sub(r"\s+", " ", off).strip()[:120]
            if uid and uid2 != uid:
                bad.append("%02d uid 不符: 期望 %s 实际 %s" % (i, uid, uid2))
                continue
        else:
            rec["block_uid"], rec["page"] = "", ""
            rec["offending"] = ""
        out.append(rec)
    if bad:
        print("断言失败 %d 条：" % len(bad))
        for b in bad:
            print("   ", b)
        raise SystemExit(1)
    cols = ["cls", "doc", "zone", "gold", "pred", "block_uid", "page", "offending",
            "expect_fix", "note", "cause", "blocker", "mech"]
    with io.open(INPUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    import collections
    print("wrote %s | %d 行 × %d 列" % (INPUT, len(out), len(cols)))
    print("按错因:", dict(collections.Counter(x["cause"] for x in out)))
    print("按阻塞点:", dict(collections.Counter(x["blocker"] for x in out)))


if __name__ == "__main__":
    main()
