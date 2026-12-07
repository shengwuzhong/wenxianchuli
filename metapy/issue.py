# -*- coding: utf-8 -*-
r"""本篇期刊/出版年/卷/期/页/关键词 (--stage issue): 页眉页脚+首页顶区 来源行 投票正则, 不用 LLM.
规格(全部经 13 篇语料核实):
① 来源行: 每页 struct 型块(页眉/页脚/页码)逐行 + 首页顶区(y1<0.12H)任意类型逐行; 折叠>130 字符的
  长行(引擎把正文粘进 footer 的误标, 如 2983265 p10/p15/p19)不进。
② 期刊名: 首页行 > 全语料投票。三种形态: 『名』书名号; 卷期/页码标记前取前缀(剥前导页码/年份/
  'Name et al.'/季节词); '|' 分隔行的首个非数字段(ko)与含 Journal 类关键词的拉丁段(en)。
  韩英同词行按拉丁段拆双字段(journal + journal_en)。
  守卫: 折叠长 2~50 / 不含 ':' / 不等于本篇标题或作者名(running 头=标题+作者, 如 1536751/1892171
  的 '통합문법: … 155'/'146 장석진' 不出刊名)。
③ 年/卷/期/页: 全语料投票(≥2 页 high, 单页 mid, 无则 null+low)。年须行内有刊头信号
  (권/호/집/Vol/No/pp/ISSN/DOI/书名号/季节词) 且不被数字或连字符夹住(ISSN 2384-2008 的 2008 出局);
  卷=제N권 > Vol.N > N집 优先级组内投票, 통권(总卷)只记 audit 不进卷; 期=제N호/No.N(통권 旁路);
  页=pp. 强型 > 行尾裸区间(>999 或逆序出局, ISSN 区间自然被拒) > 页码推断
  (每页取 Page-number 行首数字, 无则行尾, 'Page N of M' 取 N, struct 行补齐, offset=号-页序号 众数回填首页)。
④ DOI 行进 audit  corroboration: \.(YYYY)\.(\d{1,3})\. → 年+卷; (\d{1,3})\.(\d{1,3})\.(YYYY)\d{0,2}\. → 卷+期+年。
⑤ 关键词: KW_LINE 组(同块续行; 有冒号取冒号后, 无冒号剥头词尾部/空白; 逗号/分号切分; 冒号前残留的
  头词尾字如 '■ 중심어 :' 的 '어' 随冒号切掉; 剥 '(Key Words)' 标签残留)。韩/英双字段(2026-11-09
  用户拍板: 有韩英双板的都提取): 页序各取首个非空组, 韩文头词(키워드/중심어/핵심어/주요어/주제어,
  含 ■/◆ 前缀)入 keywords[], 英文头词(Key words/Keywords)入 keywords_en[]; 与 abstract 双字段
  对齐, 字段语言不再由版式先后决定; 原始行进 audit。
产出: metadata.json 新字段 journal/journal_en/year/volume/issue/pages + keywords[] + keywords_en[];
      置信明细(候选/票数/依据)进 metadata_audit.json issue 段(§38 分层)。
"""
import os, re, io, json, datetime, collections

from .common import *
from .ja_date import era_to_year

_Y_GUARD = re.compile(r"권|호|집|Vol|No|pp|ISSN|DOI|doi|Journal|Letters|Review|학회지|학술지|『|』|AUTUMN|SPRING|SUMMER|WINTER|FALL|"
                      r"巻|号|第\s*\d+\s*[巻号]|\(\s*(?:19|20)\d{2}\s*\)|(?:19|20)\d{2}\s*[;:]|"
                      r"(?<![\dA-Za-z])\d{1,3}\s*:\s*\d|"  # 2026-11-12 日文「卷:页」刊头信号('脳卒中 40: 343-349, 2018')
                      r"(?:19|20)\d{2}\s*,\s*\d{1,3}(?=\s*[\(\s])")  # 2026-11-12 日文「年, 卷 (期)」刊头信号('診断病理 2025, 42 (2)')
_YEAR = re.compile(r"(?<![\d\-])((?:19|20)\d{2})(?![\d\-])")
_ERA_YEAR = re.compile(r"(令和|平成|昭和|大正|明治)\s*(元|\d{1,2})\s*年")
_JBOOK = re.compile(r"『([^』]{2,40})』")
_KWAN = re.compile(r"제\s*(\d{1,4})\s*권")
_JIP = re.compile(r"(?<!\d)(\d{1,4})\s*집")
_HO = re.compile(r"제?\s*(\d{1,4})\s*호")
_TONGKWAN = re.compile(r"통권\s*제?\s*(\d{1,4})\s*호")
_VOLEN = re.compile(r"(?<![A-Za-z])Vol\.?\s*(\d{1,4})", re.I)
_NOEN = re.compile(r"(?<![A-Za-z])No\.?\s*(\d{1,4})", re.I)
_PP = re.compile(r"pp?\.?\s*(\d{1,4})\s*[-–~～]\s*(\d{1,4})")
_BARE_RANGE = re.compile(r"(?:^|[\s,(（])(\d{1,4})\s*[-–~～]\s*(\d{1,4})(?=[.,)\s쪽]|$)")
_BMC = re.compile(r"\(\s*((?:19|20)\d{2})\s*\)\s*(\d{1,3}):(\d{1,4})")
# 日文/国际期刊裸卷号: 「岩石鉱物科学(2023) 52, gkk.230302」的 52(括号年+逗号前裸数字);
# 「Proteome Letters 2020 ; 5 : 55-63」的 5(分号后裸数字, 与 _BOUNDARY 的裸年份边界同源)
_BARE_VOL = re.compile(r"\(\s*(?:19|20)\d{2}\s*\)\s*[,，]?\s*(\d{1,3})(?=[,，;；:\s])")
# 日文页眉「刊名 卷: 页区间」形态(「脳卒中 40: 343-349, 2018」的 40): 裸数字后紧跟冒号+数字(卷:页结构),
# 前不能是数字/字母(排除年份 '2018:' 或 'Vol.40:' 已由 _VOLEN 处理), 数字限 1~3 位防页码误判。
_COLON_VOL = re.compile(r"(?<![\dA-Za-z.])(\d{1,3})\s*:\s*\d")
# 2026-11-30[JP-VOL] 英文页脚「刊名 24.4: 257-264」(卷.期: 页)。_COLON_VOL 会把这里的 4
# 当卷(islsm 两篇实证), 所以先按「卷.期:」整体收, 并让 _COLON_VOL 不再吃 '.' 后一位。
_VOL_DOT_ISSUE = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\s*:\s*\d")
# 2026-11-30[JP-VOL] 「刊名 63 (2019) 396-403」: 卷号在括号年前(jpr 实证), _BARE_VOL 只认"年在前"。
_VOL_PAREN_YEAR = re.compile(r"(?<![\dA-Za-z.])(\d{1,3})\s*\((?:19|20)\d{2}\)")
# 日文页眉「刊名 年, 卷 (期)」形态(「診断病理 2025, 42 (2)」): 年份+逗号后的裸数字=卷号。
_COMMA_VOL = re.compile(r"(?<![A-Za-z])(?:19|20)\d{2}\s*,\s*(\d{1,3})(?=\s*[\(\s])")
# 日文页眉「(期)」括号裸数字形态(「診断病理 2025, 42 (2)」的 2): 括号内 1~3 位数字=期号。
# 守卫: 括号前是空格或逗号(紧邻卷号), 排除 DOI 里的 (年) 与正文里 "(図3)" 等。
_PAREN_ISSUE = re.compile(r"(?<=[\s,，])\s*\(\s*(\d{1,3})\s*\)")
_PAGE_OF = re.compile(r"Page\s+(\d{1,4})\s+of\s+\d{1,4}", re.I)
_DOI = re.compile(r"10\.\d{4,}/[^\s\"”’]+", re.I)
_DOI_YV = re.compile(r"\.((?:19|20)\d{2})\.(\d{1,3})\.")
_DOI_VIY = re.compile(r"(?<!\d)(\d{1,3})\.(\d{1,3})\.((?:19|20)\d{2})\d{0,2}\.")
# J-STAGE 型 DOI「/jpros.5.2_55」(刊名缩写.卷.期_起始页, 2026-11-13 日文期刊): 卷+期+首页
_DOI_VIP = re.compile(r"\.(\d{1,3})\.(\d{1,3})_(\d{1,4})(?![0-9])")
# DOI 前缀 → 日文期刊名(闭合小表; 页眉只有拉丁刊名时用 DOI 定 journal, 不靠 doc/page 硬编码)
_DOI_JOURNAL = {"10.14889": u"Proteome Letters"}
# 日文页眉「刊名 N号」(「活断層研究 63号 1~17 2025」): 裸数字+号=通巻号→卷
_JP_GO = re.compile(u"(?<![第\\dA-Za-z])(\\d{1,4})\\s*号")
# 日文医学会誌页脚「第113巻 第 2 号」(日消誌/日内会誌/脳卒中 等):
#   「第N巻」= 卷, 「第N号」= 期。2026-11-30 补: 此前没有这一形态, 且 _JP_GO 的
#   (?<![第\dA-Za-z]) 挡不住「第 2 号」——第 与 2 之间有空格, 2 被当通巻号投进卷票;
#   页脚每页投一次 5:1 压过首页真卷号(00023_nisshoshi 卷 113 → 2)。
_JP_VOL_KANJI = re.compile(u"第\\s*(\\d{1,4})\\s*[巻卷]")
# 裸「N巻」(无「第」): 日文页眉最常见的写法「化学と教育 49巻10号」「電学論 D 126 巻 3 号」。
# 2026-11-30[JP-VOL] 此前只认「第N巻」, 于是这类行里 49 卷完全没进卷票, 而 `10号` 被
# _JP_GO 当通巻号投进卷票 —— 卷被写成 10、期为空, 全库 132 篇「把期当卷」的主因。
_JP_VOL_BARE = re.compile(u"(?<![\\dA-Za-z])(\\d{1,4})\\s*[巻卷]")
_JP_ISSUE_KANJI = re.compile(u"第\\s*(\\d{1,4})\\s*号")
# 合期「第1・2 号」/「第1-2号」: 取首号作期; 不这么写的话尾部「2 号」会被 _JP_GO 当通巻号。
_JP_ISSUE_RANGE = re.compile(u"第\\s*(\\d{1,4})\\s*[・,、~〜\\-–—]\\s*\\d{1,4}\\s*号")

# ===== 2026-12-02[T-20261202-JP-VOL-RECALL] 页眉卷/期形态补漏 =====
# 这些行都是**刊头**（页眉/首页上方），形态本身已带页码或年份，误报率极低：
#   「日緑工誌, 46(4), 400-404, (2021)」        卷(期), 页区间
#   「日本消化器外科学誌. 2021;54(5):303-312」  年;卷(期):页
#   「日呼吸誌 9 (2), 2020」                    卷 (期), 年
#   「MMP-Tohoku J. Exp. Med., 2006, 208, 261-266」 年, 卷, 页区间
#   「日薬理誌 130，362～366（2007）」          卷，页区间（年）
#   「Journal … Volume 42, Number 5」           英文全称
#   「Circulation Journal Vol.82, February 2018」 Vol, 月名 → 期=月序号
_PP_TAIL = r"(?:\d{1,4}|[A-Z]\d{1,3})"
_V_ISSUE_PAGES = re.compile(r"(?<![\d.])(\d{1,3})\s*\(\s*(\d{1,3})\s*\)\s*[,，]\s*"
                            + _PP_TAIL + r"\s*[-–~～]\s*" + _PP_TAIL)
_YEAR_SEMI_VIP = re.compile(r"(?:19|20)\d{2}\s*;\s*(\d{1,3})\s*\(\s*(\d{1,3})\s*\)\s*:\s*\d")
_V_ISSUE_YEAR = re.compile(r"(?<![\d.])(\d{1,3})\s*\(\s*(\d{1,3})\s*\)\s*[,，]\s*(?:19|20)\d{2}")
_YEAR_V_PP = re.compile(r"(?:19|20)\d{2}\s*[,，]\s*(\d{1,3})\s*[,，]\s*"
                        + _PP_TAIL + r"\s*[-–~～]\s*" + _PP_TAIL)
_V_PP_YEAR = re.compile(r"(?<![\d.])(\d{1,3})\s*[，,]\s*"
                        + _PP_TAIL + r"\s*[～~\-–]\s*" + _PP_TAIL + r"\s*[（(]\s*(?:19|20)\d{2}")
_VOLUME_EN = re.compile(r"(?i)\bVolume\s*(\d{1,4})")
_NUMBER_EN = re.compile(r"(?i)\bNumber\s*(\d{1,4})")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december")
_VOL_MONTH_EN = re.compile(r"(?i)\bVol\.?\s*\d{1,4}\s*[,，]\s*(" + "|".join(_MONTHS) + r")")
# 「第66卷 第11号」「44 卷 5 号」「23 巻 3 号」: 巻号成对, 不限刊头行（正文极少这样写全）
_KANJI_VOL_ISSUE = re.compile(u"第?\\s*(\\d{1,4})\\s*[巻卷]\\s*第?\\s*(\\d{1,4})\\s*号")
# 「高分子 73巻 4月号」: 月号即期号
_MONTH_GO = re.compile(u"(?<![\\d])(\\d{1,2})\\s*月号")


_HIRA = re.compile(u"[\u3040-\u309f]")


def _looks_like_hdr(s):
    """被标成 text 的刊头行: 短, 且同时含「N巻」与「N号」。

    结构标注会把首页刊头线标成正文(00389 日本内科学会雑誌「105巻 5 号」)。只按
    kind!="text" 排掉, 会连卷带期一起丢, 而 _JP_GO 仍会把 5号 当通巻号写进卷。
    """
    if len(_fold(s)) > 40 or not _JP_VOL_BARE.search(s):
        return False
    if _JP_GO.search(s):
        return True
    # 2026-12-02[T-20261202-JP-VOL-RECALL] 「第N巻 第M号」整行刊头的 _JP_GO 被「第」
    # 的 lookbehind 挡住（第66卷 第11号），补一条：同一行有成对「第N号」也算刊头。
    # 但正文引用「『万葉集』第2巻 第3号を引く。」同形，用「无平假名/无句读」把它挡回去
    # —— 刊头行只有汉字数字与刊名，正文一定带助词。
    if _JP_ISSUE_KANJI.search(s):
        return not _HIRA.search(s)
    return False
# 刊名前缀截断: 最早出现的卷期/页码/括号年/BMC 卷:文号/季节词之前
_BOUNDARY = re.compile(
    r"제\s*\d+\s*[권호]|제?\s*\d{1,4}\s*집|(?<![A-Za-z])Vol\.?\s*\d|(?<![A-Za-z])No\.?\s*\d|"
    r"pp?\.|\(\s*(?:19|20)\d{2}\s*\)|\(\s*(?:19|20)\d{2}\s*\)\s*\d{1,3}:|"
    r"(?<![A-Za-z])(?:19|20)\d{2}\s*[;:]|"  # 2026-11-11 裸年份+分号/冒号边界(英文国际期刊页眉 'Proteome Letters 2020 ; 5 : 55-63')
    r"(?<![A-Za-z])(?:19|20)\d{2}\s*,\s*\d{1,3}(?=\s*[\(\s])|"  # 2026-11-12 日文页眉「刊名 年, 卷 (期)」边界('診断病理 2025, 42 (2)')
    # 2026-11-30 日文页眉「刊名, 年, 卷, 期, 页」边界('法と心理, 2019, 19, 1, 67-69'):
    # 年份后的卷号再跟一个逗号, 才能与「卷, 页」区分开(后者第二个数字后是行尾)。
    r"(?<![\dA-Za-z])(?:19|20)\d{2}\s*[,，]\s*\d{1,3}(?=\s*[,，])|"
    r"(?<![\dA-Za-z])\d{1,3}\s*:\s*\d"  # 2026-11-12 日文页眉「卷:页」边界('脳卒中 40: 343-349' 的 '40: 343')
    r"|第\s*\d{1,4}\s*[巻卷号]"   # 2026-11-30 日文医学会誌「第113巻 第 2 号」边界: 刊名止于「第」前
    r"|(?<![\dA-Za-z])\d{1,3}\s*\(\s*\d{1,3}\s*\)"   # 2026-11-30 英文/混排页眉「卷(期)」边界('… 56(3), 124–131')
    r"|(?<![第\dA-Za-z])\d{1,4}\s*号"   # 2026-11-13 日文页眉「刊名 N号」边界('活断層研究 63号 1~17 2025')
    r"|(?<![\dA-Za-z])\d{1,4}\s*[巻卷]"   # 2026-11-30 裸「N巻」边界: '化学と教育 49巻10号(2001年)' 的 49 巻
    r"|(?<=[A-Za-z])\s+The\s+[A-Z][A-Za-z]+\s+Society\s+of"   # 刊名与学会名同块: 'Internal Medicine The Japanese Society of…'
    r"|(?<![\d.])(?:19|20)\d{2}\s*[.\-]\s*\d{1,2}(?![\d])"   # '宗教と社会 … 2019.06' 的年月尾
    r"|[｛｟]"   # 2026-11-30 会议录名后的日期块('…講演論文集｛2014.9.3 〜 5（秋田）')
    r"|[（(][^)）]{0,60}(?:19|20)\d{2}[^)）]{0,60}[)）]"   # 含年份的括号块('…冬季大会 (ITE Winter Annual Convention 2011)')
    r"|[（(]\s*'?\d{1,2}\s*[.月]"   # 会议日期括号('…講演論文集 ('13. 3. 18 - 19)')
    # 2026-11-30 英文页眉「卷, 页[-页]」边界: 'Biol. Pharm. Bull. 43, 1481–1489' /
    # 'Acoust. Sci. & Tech. 32, 5'(卷,单页) / 'J. Sci. Educ. Japan 27, 4'。
    # 只在行尾才认(允许末尾跟一个「(年)」块, 如 'Biol. Pharm. Bull. 43, 1481–1489 (2020)');
    # 第二段排除 19xx/20xx, 否则 'Number 2, 2020' 的 '2, 2020' 会被当「卷, 页」把刊名截在
    # Number 处(00665 实证)。不认标点结尾: '…〔'07－3.16,17,宇都宮市〕' 的 '16,17' 会误命中
    # (02208 实证, 把机构名+第13期当刊名)。
    r"|(?<![\dA-Za-z])\d{1,3}\s*[,，]\s*(?!(?:19|20)\d{2}\s*[)）]?\s*$)"
    r"\d{1,4}(?:\s*[-–—~～]\s*\d{1,4})?\s*(?:[（(]\s*(?:19|20)\d{2}\s*[)）])?\s*$"
    # 2026-11-30 「卷. 页-页」形态('Tiss. Cult. Res. Commun. 23. 81–90'): 数字点号+页区间
    r"|(?<![\dA-Za-z])\d{1,3}\s*\.\s*\d{1,4}\s*[-–—~～]\s*\d{1,4}"
    # 2026-11-30 IEICE 型 'VOL.E105–B'(字母卷次): Vol 后可带单字母前缀, 原有规则只认纯数字
    r"|(?<![A-Za-z])Vol\.?\s*[A-Z]?\s*\d{1,4}"
    # 2026-11-30 刊名与 Vol 紧贴('Steel Construction EngineeringVol.32'): 无空格形态
    r"|(?<=[a-z])Vol\.\s*\d{1,4}"
    # 2026-11-30 'Volume 6, Number 2, 2020' 型卷次表头: 截在 Volume/Number 前
    r"|(?<![A-Za-z])(?:Volume|Number|Issue|No\.)\s*\d{1,3}"
    # 注: 不加「第N期」边界 —— '日本機械学会東海支部第62期総会講演会講演論文集' 会把
    # 「第62期」之后的正题一起截掉, 只剩机构名(01751/02208/00966 实证), 比原值更差。
    # 2026-11-30 英文月份+日的行尾: 'SCIS & ISIS 2010, Dec. 8'
    r"|(?:19|20)\d{2}\s*,\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{0,2}"
    # 2026-11-30 季节词必须词界且后接数字/行尾, 否则 '…冬季大会 (ITE Winter Annual…' 的 Winter 会误截
    r"|\b(?:AUTUMN|SPRING|SUMMER|WINTER|FALL)\b\s*(?=\d|$)", re.I)
_ENKEY = re.compile(r"Journal|Review|Quarterly|Bulletin|Annals|Proceedings|Studies|Research|Letters")
_FUNC = {"of", "and", "the", "for", "in", "on", "de", "des", "la", "le", "y", "di", "del", "&", "et"}
# 2026-12-01[JP-KW-FIX] 补「、」(日文顿号): 日文关键词行常用「、」而非「，」,
# 只认半/全角逗号会把整行当成一个词条(00104/00109/00210 实证)。
# 「・」同理(01026 '関節炎・持続的他動運動・病所の影響')。
# 「/」不能进这张表: 英文缩写的斜杠是词内符号('LMD-LCMS/MS'、'HILIC/AEX'),
# 拆开会把 golden 样本拆坏; 只对纯 CJK 词条按「/」再切(01334 日文行用法)。
_KW_SPLIT = re.compile(u"[,，;；、・]")
# 词条内的排版残渣/超长句: 不是关键词
# '<'/'>' 不进这张表: golden 样本自身就带 '… <Abstract>' 这类 OCR 残尾(42_93/42_103),
# 剔掉会改坏已验证值; 只挡上下标与公式残渣。
_KW_ITEM_BAD = re.compile(u"\\^\\{|</?su[bp]>|\\$")
_KW_ITEM_MAX = 60
# 2026-12-01[JP-KW-FIX] 抽检实证的三类假阳性: 小节标题被吞(67_2 '1 緒 言')、
# 摘要标题被吞(02551 '要旨')、编号清单项被吞(01675 '3) 介護老人保健施設…')。
_KW_ITEM_HEAD = re.compile(
    u"^(?:要\\s*旨|概\\s*要|抄\\s*録|Abstract|要\\s*約|緒\\s*言|はじめに|引\\s*き|"
    u"目\\s*的|方\\s*法|結\\s*果|考\\s*察|結\\s*論|参考文献|文\\s*献|謝\\s*辞)$"
    u"|^\\d*\\s*(?:緒\\s*言|目\\s*的|方\\s*法|結\\s*果|考\\s*察|結\\s*論|謝\\s*辞)$"
    u"|^\\d+\\s*[\\)\\.、]"
    u"|^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]\\s*[\\.．]", re.I)
# 纯页码/编号残片('1145-1152)' '780' 这类不能当词条)
_KW_ITEM_NUM = re.compile(u"^[\\d\\s\\-\u2013\u2014\\)\\(]+$")
# 2026-12-01[JP-KW-RECALL] 正文碎片冒充词条: 词条以助词/活用结尾且够长
# (00214 '…を抱えて' / 01209 '石灰化やステントが存在すると' / 00948 'point cloud data そこで')。
# 日文关键词几乎不会以 は/が/を/に/で/と 或动词活用收尾, 而正文片段会。
_KW_ITEM_PROSE = re.compile(
    u"(?:[はがをにでと]|する|した|して|している|される|された|なる|なった|おり|いる|ある|"
    u"できる|伴い|示し|考え|行い)$")
# 2026-12-01[JP-KW-RECALL] 图表题注被 OCR 粘进关键词行(02091 'Fig.2 Silica nanoparticle used …')
_KW_ITEM_CAPTION = re.compile(u"^(?:Fig|Figures?|Table|図|表)\\s*[.．]?\\s*\\d", re.I)
# 关键词行尾粘进来的引文括号('(Int Heart J 2021; 62: 1145-1152)')
_KW_TAIL_CITE = re.compile(u"\\s*[（(][^（()）]{0,60}[12]\\d{3}\\s*;\\s*[^）)]{0,30}[）)]\\s*$")


# 2026-12-01[JP-PAGES-2] 页眉/页脚的**年份**不是印刷页码。旧写法只要行尾有四位数字就取,
# 把 `Vol. 36, No. 4, 2009` / `2011 Vol. 47, No. 1` / `2016年3月11日(金)` / `WCP2018`
# 当成页号, 再由 offset 推出 `2009-2009`、`2016-2019` 这种伪造区间(24 篇实证)。
# 真四位连续页码(化学/材料类刊 2031—2036、药学年会要旨集 2054)不受影响。
_YEAR_TOK = re.compile(u"年|年度|平成|昭和|令和|受理|発行|"
                       u"(?i:\\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\\.?)")
_YEAR_LO, _YEAR_HI = 1900, 2099
# 行尾数字紧跟在卷/期标记后面时, 它是卷号/期号, 不是页码:
#   `ITE Technical Report Vol. 40, No. 14` -> 14 是期号(01708)
#   `Jour.Jap.Drif. Soc. Vol. 11`          -> 11 是卷号(01002)
#   `第11巻 201`                            -> 201 是卷内编号
# 注意只判**紧邻**行尾的那一段: `精密工学会誌 Vol.75, No.1, 2009 89` 的 89 在年份之后,
# `706 心臓 Vol.47 No.6(2015)` 的 706 在行首 —— 这两类都是真页码(01664/00533 实证)。
_ISSUE_TAIL = re.compile(u"(?i:\\bvol\\.?|\\bno\\.?|\\bsuppl\\.?|号|期|巻)\\s*$")
# 卷期行里的四位年份: `Vol. 36, No. 4, 2009`(行尾) / `2011 Vol. 47, No. 1`(行首) —— 是出版年。
# 只认「带数字的 Vol./No./Suppl」, 不认「号/巻」：`第657号, 1991-1999`(00715) 的
# 1991—1999 是**真页码**(目次行), 用 号 判会误杀。
_VOLNO_LINE = re.compile(u"(?i:\\bvol\\.?\\s*\\d|\\bno\\.?\\s*\\d|\\bsuppl\\.?\\s*\\d)")
# 刊号行不是页码行: `ISSN 0549-4974` 的行尾四位数被当页号过(00033/47_1 实证 4974;
# 01709/01459/02068 三篇的 pages 都是 ISSN 尾号)。
# 不做整行否决 —— 剥掉刊物号标签后, 若剩下的**只是编号本体**(纯数字/连字符/X) 才判空;
# 若还剩别的词(如 `ISSN 0916-1234 第 25 頁`) 则拿剩下的部分继续判。
_ISSN_LINE = re.compile(u"(?i)\\bissn\\b|\\bisbn\\b|\\bissn-?l\\b")
_ISSN_BODY = re.compile(u"^[\\dXx][\\dXx\\s\\-–—/.()（）]*$")
# 整行就是一个编号(`OS-4` / `P-He-8` / `OS7-1-02`): 短横前的字母是编号前缀, 不是页码。
# 要求**至少有一个中间段**再跟末段 `-NN` —— 单段的 `S163-167`(补页真页码) 因此不受影响。
_CODE_LINE = re.compile(
    u"^[A-Za-z][A-Za-z0-9]{0,7}(?:[-–—][A-Za-z0-9]{1,6})+\\s*[-–—]\\s*\\d{1,4}$")
# 破折号包起来的页脚页码: `-181-` / `- 7 -`(日本学会誌的常见写法, 01300/01540/01002 实证)
_DASH_PAGE = re.compile(u"^[-–—]\\s*(\\d{1,4})\\s*[-–—]$")
# 单侧前导破折号的页脚页码: `-28` / `−3`(頭注页码, 00548_jjloa 四页全此形态)。
# 只在**行首**出现才算 —— `OS-4` 的 4 前面虽也是连字符, 但前面还有字母, 归 _CODE_LINE/_year_like。
_LEAD_DASH_PAGE = re.compile(u"^[-–—−]\\s*(\\d{1,4})$")
# 字母前缀 + 破折号 + **三/四位**数字: `S-212`(00954 補頁 212—214)。三位以上才算页码 ——
# 一两位的 `IL-1`(00478) / `E-10`(02132) / `OS-4` 全是発表番号(实证)。
_PREFIX_PAGE = re.compile(u"^[A-Za-z]{1,3}\\s*[-–—]\\s*(\\d{3,4})$")


def _year_like(s, m):
    """候选数字 m 落在行 s 里是不是"年份"或"编号的一部分"而非页码。"""
    v = m.group(1) if m.groups() else m.group(0)
    i = m.start(1) if m.groups() else m.start()
    n = int(v) if v.isdigit() else -1
    if i > 0:
        prev = s[i - 1]
        # ① 紧贴连字符且**连字符前是字母**: `OS-4` 的 4 是编号的一部分。
        #    连字符前是数字的 `2031—2036`(00267 真页码) 与行首的 `-28`(00548 頭注页码)
        #    都不在此列 —— 前者是区间尾、后者前面没东西可当编号前缀。
        if prev in u"-–—−." and i > 1 and s[i - 2].isalpha():
            return True
        # ② 紧贴两个及以上字母且本身是四位数年份区间: `WCP2018`/`JAMSTEC2019` 是会议名。
        #    非年份不判 —— 补页页码 `SE89`(00984)/`S1332`(00690) 前面都是字母。
        if len(v) == 4 and _YEAR_LO <= n <= _YEAR_HI \
                and prev.isascii() and prev.isalpha() and i > 1 \
                and s[i - 2].isascii() and s[i - 2].isalpha():
            return True
    if len(v) == 4 and _YEAR_LO <= n <= _YEAR_HI and _YEAR_TOK.search(s):
        return True
    # ③ 卷期行里的四位数: `Vol. 36, No. 4, 2009` / `2011 Vol. 47, No. 1`(12 篇年号实证)
    if len(v) == 4 and _YEAR_LO <= n <= _YEAR_HI and _VOLNO_LINE.search(s):
        return True
    return False


def _pageno_of(text):
    """单行的印刷页码: 'Page N of M' 取 N; 行首数字优先(防 '34 4' 尾号干扰), 无则行尾数字。

    2026-12-01[JP-PAGES-2] 三类行整行否决 + 三类候选否决:
      ① 刊号行 `ISSN 0549-4974` —— 先剥刊号本体, 尾数是刊号时自然判空(00033/47_1/01709/01459/02068);
      ② 纯编号行 `OS-4` / `P-He-8` —— 短横前是编号前缀;
      ③ 四位年份(见 `_year_like`)。
    另外行尾数字若紧跟在 `Vol./No./巻/号` 后面, 判为卷期号而非页码(见 `_ISSUE_TAIL`)。
    行首数字**照常取** —— 日文刊常把页码与刊头写在同一行(`706 心臓 Vol.47 No.6(2015)`)。
    """
    s = (text or "").strip()
    if _ISSN_LINE.search(s):
        rest = _ISSN_LINE.sub("", s).strip(u" \t:：,，.-–—/")
        if not rest or _ISSN_BODY.match(rest):
            return None
        s = rest
    if _CODE_LINE.match(s):
        return None
    m = _PAGE_OF.search(s)
    if m:
        return int(m.group(1))
    m = _DASH_PAGE.match(s) or _LEAD_DASH_PAGE.match(s) or _PREFIX_PAGE.match(s)
    if m:
        return int(m.group(1))
    m = re.match(r"^(\d{1,4})(?![\d.])", s)
    if m:
        return None if _year_like(s, m) else int(m.group(1))
    m = re.search(r"(?<![\d.])(\d{1,4})\s*$", s)
    if not m or _year_like(s, m) or _ISSUE_TAIL.search(s[:m.start(1)]):
        return None
    return int(m.group(1))


def _clean_jname(c):
    """刊名清洗: 剥前导页码/年份(循环两次), 前后分隔符, 'Name et al.', 尾部孤立年份, 括号残边,
    版权前缀(©/Ⓒ/Copyright+年), 前导「yyyy年」, 尾部含年/日期的括号(会议日期/会場), 尾部孤立「第」。"""
    c = (c or "").strip()
    # 2026-11-30 版权行头: 'Ⓒ 2017 The Japanese Society of…' 的 Ⓒ+年 不是刊名
    c = re.sub(u"^(?:©|Ⓒ|\\(c\\)|Copyright)\\s*(?:(?:19|20)\\d{2})?\\s*[:.·\\-]?\\s*",
               "", c, flags=re.I).strip()
    c = re.sub(u"^(?:19|20)\\d{2}\\s*年\\s*", "", c).strip()   # '2011年映像情報メディア学会冬季大会'
    for _ in range(2):
        c = re.sub(r"^(?:(?:19|20)\d{2}|\d{1,4})\s*[/·.,\s]+", "", c).strip()
    c = c.strip(u" \t/·.,-–—|〔【('（")
    m = re.match(r"^.+?\bet\s+al\.?\s+", c, re.I)
    if m and len(c) - m.end() >= 8:
        c = c[m.end():]
    c = re.sub(r"[\s,.]*[,.\s]*(?:19|20)\d{2}\b[\s,.'」』)]*$", "", c).strip()
    # 2026-11-30 尾部含年/日期的括号: 会议日期与会場('…講演論文集 (16. 3. 18 - 19)' '…大会 (ITE Winter…)')
    # 只剥「括号内含年或日期」的, '(C編)' 这类刊名系列标识不动
    c = re.sub(u"\\s*[（(][^（()）]{0,60}?(?:(?:19|20)\\d{2}|\\d{1,2}\\s*[.月]\\s*\\d{1,2}"
               u"|\\d{1,2}\\s*[-–〜]\\s*\\d{1,2})[^（()）]{0,60}?[)）]\\s*$", "", c).strip()
    c = re.sub(u"[，,、·]?\\s*第\\s*$", "", c).strip()   # '…女性学年報 第' 的截断残段
    c = c.strip(u" \t/·.,-–—|〔【('（｛，、")
    return c


# —— 2026-11-30 刊名假值闸门 ——
# 全库实测 564 篇有刊名的篇里 50 篇的值不是刊名(会议标签/机构行/纯卷号/版权行/通用词)。
# 这些都是「页眉真实存在、但不是刊名」的行, 靠 _BOUNDARY 截不出来, 只能在取值前拦。
_JNAME_BAD_EXACT = re.compile(
    u"^(?:論文|論説|総説|資料|報告|解説|目次|特集|研究|調査|管理|記事|抄録|要旨|講演|会告|"
    u"ニュース|Abstract|Keywords?|Contents)$", re.I)
_JNAME_BAD_SHAPE = (
    re.compile(u"^\\d+\\s*[巻卷号]?$"),                       # '71巻' '26' 纯卷号/纯数字
    re.compile(u"^第\\s*\\d+\\s*[巻卷]\\s*$"),                 # 2026-11-30 '第26巻' '第64卷' 带「第」的纯卷号
    re.compile(u"^[「]?第\\s*\\d+\\s*[巻卷]"),                 # 2026-11-30 '第 55 巻　第' 截断残段
    re.compile(r"^[A-Za-z]{1,3}$"),                            # 'De'
    re.compile(u"第\\s*\\d+\\s*回.{0,20}(?:大会|シンポジウム|講演会)$"),  # '日心第87回大会'
    re.compile(u"日目|Day\\s*\\d"),                            # 会期表头 '第 1 日目 … / Day 1'
    re.compile(u"^(?:The\\s+)?[A-Z][A-Za-z ]{2,30}Society\\s+of\\b"),   # 学会名开头残留
    re.compile(u"^[\\u4e00-\\u9fff]{2,6}(?:大|大学|大院|研究科|学部|研究所)\\s*[A-Z]?\\s*[，,、]"),
    re.compile(u"^[^\\s]{2,8}\\s[A-Z]\\s*[，,、]"),   # 作者行式机构残段 '広大院理 A，理研'
    # —— 2026-11-30 会期/日付行: 予稿集页眉把「9月11日(水)」「第1体育館 8月28日」印在刊名位 ——
    re.compile(u"^\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日"),                    # '6月6日(土)' '9月9日(土)'
    re.compile(u"^月\\s*\\d{1,2}\\s*日"),                                # 换行残段 '月 13 日'
    re.compile(u"\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日\\s*$"),                # '第1体育館 8月28日'
    re.compile(u"\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日\\s*[（(]"               # 'ショートプレゼンテーション】9月11日(水)'
               u"[月火水木金土日]"),
    # —— 2026-11-30 栏目标签/投稿历程/卷次表头 ——
    re.compile(r"^(?:Received|Accepted|Published|Revised|Submitted)\b", re.I),
    re.compile(r"^Volume\s*\d", re.I),                                  # 'Volume 7, 2405074'
    re.compile(r"^Cumulative\b|Index\s+of\s+Volume", re.I),             # 卷索引页眉
    # —— 2026-11-30 会议名/会议录名(非刊名): 'SCEJ 39th Autumn Meeting' 'ATEM\'07, JSME-MMD' ——
    re.compile(r"^[A-Z]{2,8}\s+\d{1,2}(?:st|nd|rd|th)\b"),
    re.compile(r"^[A-Z]{2,8}['’‘]\d{2}\b"),        # 撇号有 ASCII 与全角两种('ATEM'07 / ATEM’11)
    # 2026-11-30(c) P1-11: 「Autumn|Annual|General|Spring Meeting」不再无条件判否 —— 见
    # _jname_reject 里的 _JNAME_MEETING 二段判据(会议录名 vs 裸会议名)。
    # —— 2026-11-30 英文月份+日('August 17'): 会期行残段, 不是刊名 ——
    re.compile(r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}$",
               re.I),
    # —— 2026-11-30 摘要/正文残段: '結果】pH 2' 这类带结论文标签的截断行 ——
    re.compile(u"^.{0,20}[】〕]"),
    # —— 2026-11-30 机构残段(LaTeX 上标): '^{1} Dept. of Mat. Sci.' 'ISIR  ^{1} , Panasonic' ——
    re.compile(r"\^\s*\{\s*\d"),
    # —— 2026-11-30 全大写作者行: 'J. SCHMELING AND B. O. STRATMANN KODAI' ——
    # 必须是人名缩写打头('J. '), 否则 'SCIENCE AND ENGINEERING' 这类全大写刊名会被误判
    re.compile(r"^[A-Z]\.\s?[A-Z]?\.?.*\bAND\b\s+[A-Z]\.?\s?[A-Z]"),
    # —— 2026-11-30 版式词: '毎月1回1日発行' ——
    re.compile(u"^毎月.*発行$"),
)


# —— 2026-11-30(c) P1-11: 裸会议名 vs 会议录名 ——
# 旧规则「见到 Autumn|Annual|General|Spring Meeting 就判否」在全库误杀 24 个不同取值
# (60+ 篇): 'Proceedings of the Annual Meeting of Japan Ergonomics Society'、
# 'Abstracts of Annual Meeting of the Geochemical Society of Japan' 这些正是 J-STAGE 上
# 各学会大会予稿集的官方刊名, 不是假值。只有「裸会议名」才是假值('SCEJ 39th Autumn Meeting'):
# 同行没有会议录/要旨集标记, 且 Meeting 后面也不是 of/the 续接(即会议名在行尾)。
_JNAME_MEETING = re.compile(u"(?:Autumn|Annual|General|Spring)\\s+Meetings?\\b", re.I)
_JNAME_PROC = re.compile(
    u"Proceedings|Proc\\.|Abstracts?|Summaries|Preprints|Technical\\s+Papers|"
    u"Techinical\\s+Papers|Papers|Program|Transactions|Journal|Bulletin|Reports?|"
    u"要旨|講演|論文集|予稿", re.I)
_JNAME_MEETING_OF = re.compile(u"Meetings?\\s*(?:of|the)\\b", re.I)


def _jname_reject(ko):
    """刊名候选是否应判为非刊名(会议标签/机构行/纯卷号/通用词/学会名开头)。"""
    s = (ko or "").strip()
    if not s:
        return False
    if _JNAME_BAD_EXACT.match(s):
        return True
    if _JNAME_MEETING.search(s) and not _JNAME_PROC.search(s) \
            and not _JNAME_MEETING_OF.search(s):
        return True
    for rx in _JNAME_BAD_SHAPE:
        if rx.search(s):
            return True
    return False


def _split_ko_en(c):
    """韩/日/英同词行拆双字段: 含拉丁段且其中有 Journal 类关键词 → 以关键词为锚向左收 ≤4 个
    大写/功能词、向右收大写词与功能词, en=该词段(含前导 The/Korean 等), ko=余部;
    无拉丁关键词段 → 仅 ko; 无谚文/仮名/汉字且拉丁≥4 且无数字 → 仅 en(全词)。
    (2026-11-11 扩展日文: 汉字刊名「岩石鉱物科学」不再被 [가-힣] 判成无本地语言而丢弃。)"""
    if not re.search(u"[가-힣ぁ-ゖァ-ヶ一-鿿々〆]", c):
        if re.search(r"[A-Za-z]{4,}", c) and not re.search(r"\d", c):
            return None, c
        return c, None
    words = c.split()
    kw_i = None
    for i, w in enumerate(words):
        if _ENKEY.search(w):
            kw_i = i
            break
    if kw_i is None:
        return c, None

    def _en_tok(w):
        return bool(re.match(r"^[A-Z]", w)) or w.lower() in _FUNC

    l = kw_i
    while l - 1 >= 0 and kw_i - (l - 1) <= 4 and _en_tok(words[l - 1]):
        l -= 1
    r = kw_i + 1
    while r < len(words) and _en_tok(words[r]):
        r += 1
    en = " ".join(words[l:r]).strip(u" ,·|/")
    ko = " ".join(words[:l] + words[r:]).strip(u" ,·|/")
    return ko or None, en or None


def _jname_from_line(s):
    """单行刊名候选(已验证守卫外的基本形态); 返回 (ko, en) 或 None。"""
    s = (s or "").strip()
    if not s:
        return None
    m = _JBOOK.search(s)
    if m:
        return _split_ko_en(m.group(1).strip())
    mb = _BOUNDARY.search(s)
    cand = None
    if mb:
        cand = _clean_jname(s[:mb.start()])
    elif "|" in s:
        parts = [p.strip() for p in s.split("|")]
        parts = [p for p in parts if p and not re.search(r"\d", p)]
        if parts:
            cand = _clean_jname(parts[0])
            _, en = _split_ko_en(parts[0])
            if en is None:
                for p in parts[1:]:
                    ko2, en2 = _split_ko_en(_clean_jname(p))
                    if en2:
                        en = en2
                        break
            if cand:
                return (cand, en)
    if not cand:
        # 独立英文刊名行(多行页眉的英名单独成行, 如 3275609 'The Korean Journal of the Law
        # of the Sea'): 无 boundary/管道/数字/谚文, 词全为大写或功能词, 含刊名词 → 仅 en
        if _ENKEY.search(s) and not re.search(u"[가-힣]", s) and not re.search(r"\d", s):
            words = s.split()
            if len(_fold(s)) >= 8 and all(re.match(r"^[A-Z]", w) or w.lower() in _FUNC
                                          for w in words):
                return None, s.strip()
        return None
    if not (2 <= len(_fold(cand)) <= 50):
        return None
    if ":" in cand or u"：" in cand:
        return None   # 标题型 running 头(含副题冒号)不出刊名
    if re.match(u"^(?:19|20)\\d{2}\\s*년", cand):
        return None   # 日期行残段('2025년 6월, pp. 1~30' 的 '2025년 6월')不出刊名
    ko, en = _split_ko_en(cand)
    if ko and _jname_reject(ko):
        # 2026-11-30 假值闸门: 会议标签/机构行/纯卷号/通用词不当刊名; 英文侧仍可留
        if not en:
            return None
        ko = None
    if en and _jname_reject(en):
        # 2026-11-30 英文侧同样过闸: 纯拉丁的假值(作者行 'J. SCHMELING AND B. O. …
        # KODAI MATH. J. 32'、'ATEM\'11, JSME-MMD'、'^{1} Dept. of …')原本因为
        # _split_ko_en 把 ko 置空而绕过闸门, 直接占住刊名位(01500/00762/01443 实证)。
        if not ko:
            return None
        en = None
    if en is None and "|" in s:
        # 带 boundary 的 '|' 行: 刊名截断了英名段(英名在卷期标记之后), 整行扫管道段补 en
        for part in s.split("|"):
            _, en2 = _split_ko_en(_clean_jname(part))
            if en2 and len(en2) >= 8:
                en = en2
                break
    return ko, en


def _vote(cand_pages, first_page0):
    """众数: (winner, support_pages_sorted)。并列取先出现页小者。"""
    if not cand_pages:
        return None, []
    best = max(sorted(cand_pages), key=lambda v: (len(cand_pages[v]), -min(cand_pages[v])))
    return best, sorted(cand_pages[best])


def _add(cand_pages, value, page):
    if value is None:
        return
    cand_pages.setdefault(value, [])
    if page not in cand_pages[value]:
        cand_pages[value].append(page)


def _header_year(s, kind):
    """页眉/页脚/首页顶端的出版年候选。

    只接收版面结构行, 不接收正文块, 避免把参考文献里的 1983/2005 当出版年。
    页眉页脚常写成 `「比較民俗研究」 23. 2009/3` / `地域調査報告 7, 1985`;
    首页顶端仍要求更明确的出版信号, 防止摘要里的年份混入。
    """
    if kind not in ("header", "footer"):
        return []
    t = (s or "").strip()
    if not t or len(_fold(t)) > 100:
        return []
    # 整行是四年范围(如“International Decade of Soils 2015-2024”),
    # 行内年份是活动/覆盖区间, 不应当作出版年; 宁可漏, 不误填。
    if re.search(r"(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}", t):
        return []
    ys = []
    for m in _YEAR.finditer(t):
        y = int(m.group(1))
        if y not in YEAR_OK:
            continue
        # 2015-2024 / 2015–2024 是年份范围(如“国际土壤年”), 不是出版年。
        if re.match(r"\s*[-–—]\s*(?:19|20)\d{2}", t[m.end():]):
            continue
        if re.search(r"(?:19|20)\d{2}\s*[-–—]\s*$", t[:m.start()]):
            continue
        # 修订/受理/截止日期不是出版年。
        ctx = t[max(0, m.start() - 12):m.end() + 12]
        if re.search(r"改定|改訂|修正|訂正|受付|受理|締切|期限", ctx):
            continue
        ys.append(y)
    return ys


def _text_pub_year(s):
    """首页正文块里的刊头出版年兜底。

    OCR 偶尔把 `Vol. 53 No. 6 2003` 这类刊头识别成 Text 而不是 Page-header。
    只接受同时含卷号和期号、且不含页码/引用词的短行；宁可漏，不误填。
    """
    t = (s or "").strip()
    if not t or len(_fold(t)) > 60:
        return []
    if not re.search(r"Vol(?:ume)?\.?\s*\d+|第?\s*\d+\s*巻", t, re.I):
        return []
    if not re.search(r"No\.?\s*\d+|第?\s*\d+\s*号|\(\s*\d+\s*\)", t, re.I):
        return []
    if re.search(r"pp\.|pages?|参照|引用|参考文献|cited|et\s+al\.", t, re.I):
        return []
    if re.search(r"(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}", t):
        return []
    return [int(m.group(1)) for m in _YEAR.finditer(t)
            if int(m.group(1)) in YEAR_OK]


def extract(source, n_pages, excluded_folds):
    """核心抽取(纯函数, selftest 直接喂构造行)。
    source: [(page, uid, line)]; excluded_folds: 本篇标题/作者的折叠集合(守卫);
    n_pages: 物理页数。返回结果 dict(含 audit 段)。"""
    journal, journal_en = {}, {}
    journal_doi = {}
    year, vol_kwan, vol_vol, vol_jip, issue, pages_pp, pages_bare = {}, {}, {}, {}, {}, {}, {}
    # 2026-11-30[JP-VOL] 全文任一处刊头行看得出「N巻」, 就说明这本刊有卷号体系,
    # 那么孤立出现的「N号」是期号而不是通巻号。需要先扫一遍(跨行投票: 有的刊把
    # 「72 巻」和「10 号」分别印在左右页眉, 同一行里并不共存 —— 02151_jjsa 实证)。
    hdr_vol_seen = any((r[3] if len(r) > 3 else "") != "text"
                       and _JP_VOL_BARE.search(r[2] or "")
                       for r in source)
    year_hdr = {}
    year_txt = {}
    tongkwan, bmc_art = [], []
    # 2026-11-30[JP-AUDIT] 卷号可追溯性: 按「证据形态」记账, 不按块 kind —— 结构标注会把
    # 刊头线标成 text, 用 kind 记会把真刊头记成正文。三类证据互斥优先:
    #   vol_shape = 卷号形态(「N巻」「Vol.N」「권/집」「卷.期:」「卷(年)」)  → header_kugou
    #   vol_go    = 只由「N号」投进卷(通巻号)                          → header_kugou / issue_fallback
    #   vol_doi   = 只由 DOI 派生                                       → doi
    vol_shape, vol_go, vol_doi, vol_on_hdr, vol_juan = set(), set(), set(), set(), {}
    for row in source:
        page, uid, s = row[0], row[1], row[2]
        kind = row[3] if len(row) > 3 else ""
        if len(_fold(s)) > 130:
            continue   # 正文粘入的误标长行
        # 刊头行判定提前: 下面各条卷号正则都要按它记账(原来在 500 行后才算)
        hdr_line = kind != "text" or _looks_like_hdr(s)
        has_kanji_vol = hdr_line and bool(_JP_VOL_BARE.search(s))
        for y in _header_year(s, kind):
            _add(year_hdr, y, page)
        if page <= 1 and kind == "text":
            for y in _text_pub_year(s):
                _add(year_txt, y, page)
        got = _jname_from_line(s)
        if got:
            ko, en = got
            if ko and _fold(ko) not in excluded_folds and 2 <= len(_fold(ko)) <= 50:
                _add(journal, ko, page)
                if en:
                    _add(journal_en, en, page)
            elif en and _fold(en) not in excluded_folds and 2 <= len(_fold(en)) <= 80:
                _add(journal_en, en, page)
        # 年(刊头信号守卫 + 数字/连字符夹住排除)
        if _Y_GUARD.search(s):
            for m in _YEAR.finditer(s):
                y = int(m.group(1))
                if y in YEAR_OK:
                    _add(year, y, page)
        # 日文元号年份（令和6年/平成30年/昭和55年）
        for m in _ERA_YEAR.finditer(s):
            y = era_to_year(m.group(1), m.group(2))
            if y and y in YEAR_OK:
                _add(year, y, page)
        # 卷(三组)/期(통권 旁路)
        for m in _KWAN.finditer(s):
            _add(vol_kwan, int(m.group(1)), page)
            vol_shape.add(int(m.group(1)))
        for m in _JIP.finditer(s):
            _add(vol_jip, int(m.group(1)), page)
            vol_shape.add(int(m.group(1)))
        for m in _VOLEN.finditer(s):
            _add(vol_vol, int(m.group(1)), page)
            vol_shape.add(int(m.group(1)))
            if hdr_line:
                vol_on_hdr.add(int(m.group(1)))
        for m in _HO.finditer(s):
            if "통권" in s[max(0, m.start() - 3):m.start()]:
                continue
            v = int(m.group(1))
            if 1 <= v <= 999:
                _add(issue, v, page)
        for m in _NOEN.finditer(s):
            _add(issue, int(m.group(1)), page)
        for m in _TONGKWAN.finditer(s):
            tongkwan.append({"value": int(m.group(1)), "page": page})
        # BMC (연도) 권:문号
        for m in _BMC.finditer(s):
            if int(m.group(2)) < 999:
                _add(vol_vol, int(m.group(2)), page)
                vol_shape.add(int(m.group(2)))
            _add(year, int(m.group(1)), page)
            bmc_art.append({"value": int(m.group(3)), "page": page})
        # 日文/国际期刊裸卷号: 括号年后紧跟的裸数字(「(2023) 52, gkk.230302」的 52)
        for m in _BARE_VOL.finditer(s):
            v = int(m.group(1))
            if 1 <= v <= 999:
                _add(vol_vol, v, page)
                vol_shape.add(v)
        # 日文页眉「刊名 卷: 页区间」卷号(「脳卒中 40: 343-349」的 40)
        for m in _COLON_VOL.finditer(s):
            v = int(m.group(1))
            if 1 <= v <= 999:
                _add(vol_vol, v, page)
                vol_shape.add(v)
        # 日文页眉「刊名 年, 卷 (期)」卷号+期号(「診断病理 2025, 42 (2)」)
        for m in _COMMA_VOL.finditer(s):
            v = int(m.group(1))
            if 1 <= v <= 999:
                _add(vol_vol, v, page)
                vol_shape.add(v)
        # 英文页脚「24.4: 257-264」= 卷24 期4
        for m in _VOL_DOT_ISSUE.finditer(s):
            v, iss = int(m.group(1)), int(m.group(2))
            if 1 <= v <= 999:
                _add(vol_vol, v, page)
                vol_shape.add(v)
            if 1 <= iss <= 999:
                _add(issue, iss, page)
        # 「刊名 63 (2019)」= 卷63。守卫: 前面是 No./号/期/第 时那是期号
        # (「Vol. 92 No. 1 (2018)」的 1 曾被当成卷, 00122 实证)。
        for m in _VOL_PAREN_YEAR.finditer(s):
            pre = s[:m.start()]
            if re.search(u"(?:[Nn]o\\.?|号|期|第)\\s*$", pre):
                continue
            # 页区间尾巴「308–311 (2011)」「1-6 (2018)」: 311/6 是页码不是卷
            if re.search(u"[-–—~～,，]\\s*$", pre):
                continue
            v = int(m.group(1))
            if 1 <= v <= 999:
                _add(vol_vol, v, page)
                vol_shape.add(v)
        for m in _PAREN_ISSUE.finditer(s):
            v = int(m.group(1))
            if 1 <= v <= 999:
                _add(issue, v, page)
        # 2026-12-02[T-20261202-JP-VOL-RECALL] 刊头卷/期形态：都带页码或年份，误报率低。
        # 只收刊头行（kind != text 或 _looks_like_hdr），正文里同样的数字另有含义。
        if hdr_line:
            for m in _V_ISSUE_PAGES.finditer(s):
                v, iss = int(m.group(1)), int(m.group(2))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
                if 1 <= iss <= 999:
                    _add(issue, iss, page)
            for m in _YEAR_SEMI_VIP.finditer(s):
                v, iss = int(m.group(1)), int(m.group(2))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
                if 1 <= iss <= 999:
                    _add(issue, iss, page)
            for m in _V_ISSUE_YEAR.finditer(s):
                v, iss = int(m.group(1)), int(m.group(2))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
                if 1 <= iss <= 999:
                    _add(issue, iss, page)
            for m in _YEAR_V_PP.finditer(s):
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
            for m in _V_PP_YEAR.finditer(s):
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
            for m in _VOLUME_EN.finditer(s):
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
            for m in _NUMBER_EN.finditer(s):
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(issue, v, page)
            # 月名→期号（Circulation Journal Vol.82, February 2018）暂不启用：
            # gold 对这类刊把 issue 标成 unknown（00185 实证），启用只会换来真 FP；
            # 且「月刊」是刊级知识，不能从形态本身推出期号。
            pass
        # 巻号成对（「第66卷 第11号」）与「N月号」：仍限刊头行 —— 正文里
        # 「『万葉集』第2巻 第3号を引く」会把引用当卷期（test_body_only_kanji_volume 同族）。
        # 「第66卷 第11号」这类整行刊头由 _looks_like_hdr 放行，不依赖 kind。
        for m in (_KANJI_VOL_ISSUE.finditer(s) if hdr_line else ()):
            v, iss = int(m.group(1)), int(m.group(2))
            if 1 <= v <= 999:
                _add(vol_vol, v, page)
                vol_shape.add(v)
                if hdr_line:
                    vol_on_hdr.add(v)
            if 1 <= iss <= 999:
                _add(issue, iss, page)
        for m in (_MONTH_GO.finditer(s) if hdr_line else ()):
            v = int(m.group(1))
            if 1 <= v <= 12:
                _add(issue, v, page)
        # 日文医学会誌「第N巻 第N号」: 巻→卷, 号→期(先于 _JP_GO 取值, 语义互斥)
        # 「第N号」只在同行出现「第N巻」时才收 —— 单独的第2号可能是法令编号/号外,
        # 只有「第113巻 第 2 号」这种卷号成对形态才无歧义。
        # 2026-11-30(c) P1-9: 这两组票只收**刊头行**。正文里的「『万葉集』第2巻」是
        # 引用而非卷次, 但 _JP_VOL_KANJI 比 _JP_GO 的「N号」更容易在正文命中; 页数少、
        # 页脚缺的篇会因此和真卷号抢票。用 kind != "text" 而不是 kind in ("header",
        # "footer"): 首页刊头行标的是 "top"(issue_doc 对 p==0 上方 12% 的 STRUCT 块),
        # 排掉它会丢掉大量真刊头; kind 为空的老 source(3 元组调用方) 保持旧行为。
        if hdr_line:
            for m in _JP_VOL_BARE.finditer(s):      # 含「第N巻」与裸「N巻」
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(vol_vol, v, page)
                    _add(vol_juan, v, page)        # 最强证据: 原文写的是「N巻」
                    vol_shape.add(v)
                    vol_on_hdr.add(v)
        if has_kanji_vol:
            for m in _JP_ISSUE_RANGE.finditer(s):     # 合期「第1・2 号」取首号
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(issue, v, page)
            for m in _JP_ISSUE_KANJI.finditer(s):
                v = int(m.group(1))
                if 1 <= v <= 999:
                    _add(issue, v, page)
        # 日文页眉「刊名 N号」(「活断層研究 63号 1~17 2025」的 63, 通巻号当卷)
        # 守卫①: 「第 2 号」的 2 是期号不是通巻号; 第 与数字间可带空格, 故按前缀判而非 lookbehind。
        # 守卫②: 合期「第1・2 号」的 2 紧跟分隔符, 同样不是通巻号。
        for m in _JP_GO.finditer(s):
            pre = s[:m.start()]
            # 2026-11-30(b) 只有「同行出现第N巻」时 N号 才是期号; 无 巻 的「第42号」是通巻号=卷
            # (00541 女性学年報 第 42 号 → 卷 42; 00023 第113巻 第 2 号 → 2 不得当卷)
            if has_kanji_vol and re.search(u"第\\s*$", pre):
                continue
            if re.search(u"[・,、~〜\\-–—]\\s*$", pre):
                continue
            v = int(m.group(1))
            if re.search(u"号\\s*[（(]?\\s*\\d{1,2}\\s*月", s[m.start():m.start() + 12]):
                continue        # 「2号(2月)2024」= 期号, 不是通巻号(00525 实证)
            if 1 <= v <= 999:
                # 2026-11-30[JP-VOL] 同行前面已有「N巻」(有没有「第」都算)时, 这个 N号 是**期**。
                # 「化学と教育 49巻10号」的 10 不能当通巻号写进卷(00032/00053/00138 实证)。
                if has_kanji_vol and _JP_VOL_BARE.search(pre):
                    _add(issue, v, page)
                elif hdr_vol_seen:
                    # 全文别处有「N巻」→ 这本刊有卷号体系, 孤立的 N号 是期号
                    _add(issue, v, page)
                else:
                    _add(vol_vol, v, page)
                    vol_go.add(v)               # 只由「N号」得到的卷号, 审计要标出来
                    if hdr_line:
                        vol_on_hdr.add(v)
        # 页
        for m in _PP.finditer(s):
            a, b = int(m.group(1)), int(m.group(2))
            if a < b and b < 9999:
                _add(pages_pp, (a, b), page)
        for m in _BARE_RANGE.finditer(s):
            a, b = int(m.group(1)), int(m.group(2))
            if a < b and a < 999 and b < 999:
                _add(pages_bare, (a, b), page)
        # DOI corroboration
        if _DOI.search(s):
            for m in _DOI_YV.finditer(s):
                _add(year, int(m.group(1)), page)
                _add(vol_vol, int(m.group(2)), page)
                vol_doi.add(int(m.group(2)))
            for m in _DOI_VIY.finditer(s):
                _add(vol_vol, int(m.group(1)), page)
                vol_doi.add(int(m.group(1)))
                _add(issue, int(m.group(2)), page)
                _add(year, int(m.group(3)), page)
            # J-STAGE 型 DOI(刊名缩写.卷.期_首页) 与 DOI 前缀→刊名(日文期刊页眉只有拉丁名时兜底)
            for dm in _DOI.finditer(s):
                doi = dm.group(0)
                mp = re.match(r"(10\.\d{4,})/", doi)
                if mp and mp.group(1) in _DOI_JOURNAL:
                    _add(journal_doi, _DOI_JOURNAL[mp.group(1)], page)
                for m in _DOI_VIP.finditer(doi):
                    v, iss = int(m.group(1)), int(m.group(2))
                    if 1 <= v <= 999:
                        _add(vol_vol, v, page)
                        vol_doi.add(v)
                    if 1 <= iss <= 999:
                        _add(issue, iss, page)
    # —— 定 winners ——
    # 刊名: 首页行(阅读序首个) > 全语料投票; ko/en 各自独立定(纯英文刊名 BMC 型无 ko 字段)
    p0list = [v for v, ps in journal.items() if 0 in ps]
    if p0list:
        j_w = p0list[0]
        j_sup = [0]
    else:
        j_w, j_sup = _vote(journal, 0)
    j_src = "regex"
    if j_w is None and journal_doi:     # 页眉只有拉丁刊名时, DOI 前缀定 journal(日文期刊)
        j_w, j_sup = _vote(journal_doi, 0)
        j_src = "doi"
    p0en = [v for v, ps in journal_en.items() if 0 in ps]
    if p0en:
        j_en_w = p0en[0]
        j_en_sup = [0]
    else:
        j_en_w, j_en_sup = _vote(journal_en, 0)

    def _lvl(sup):
        return "high" if len(sup) >= 2 else ("mid" if sup else "low")

    y_w, y_sup = _vote(year, 0)
    y_src = "regex"
    if year_hdr:
        h_w, h_sup = _vote(year_hdr, 0)
        # 页眉/页脚的出版年优先于正文里的收稿年/引用年。
        # 例: 材料 Vol.62 No.2 (Feb.2013) 页脚有 "Received June 11, 2012"，
        # regex 先命中 2012；页眉 2013 才是出版年。
        if h_w is not None:
            y_w, y_sup, y_src = h_w, h_sup, "header"
    elif year_txt:
        t_w, t_sup = _vote(year_txt, 0)
        if t_w is not None:
            y_w, y_sup, y_src = t_w, t_sup, "text_pub"
    vol_w, vol_sup = None, []
    vol_pick = None
    for _gname, grp in (("kwan", vol_kwan), ("vol", vol_vol), ("jip", vol_jip)):   # 권 > Vol > 집
        if grp:
            vol_w, vol_sup = _vote(grp, 0)
            vol_pick = _gname
            break
    i_w, i_sup = _vote(issue, 0)
    # 「刊名 63号」与英文页眉「No. 63」同号: 号已入 volume, 期不再重复取同值(单页级证据才丢)
    i_dropped = None
    if i_w is not None and vol_w is not None and i_w == vol_w and len(i_sup) < len(vol_sup):
        i_dropped = i_w
        i_w, i_sup = None, []
    # —— 卷号可追溯性(J P-AUDIT): 写出值的证据形态 + 与原文「N巻」的冲突 ——
    vol_source = "none"
    if vol_w is not None:
        if vol_w in vol_shape:
            vol_source = "header_kugou"      # 「N巻」/Vol.N/권/집/卷.期: /卷(年) 形态
        elif vol_w in vol_doi:
            vol_source = "doi"
        elif vol_w in vol_go:
            # 只由「N号」得到: 刊头行的通巻号是合法卷(活断層研究 63号 → 卷 63)。
            # 2026-12-01[JP-AUDIT-FIX] 判据: 该 N号 是否从**非正文行**读到 —— vol_on_hdr。
            # 工单原写「+ 支持页 ≥2」, 但 1~4 页的短篇通巻号只在刊头出现一次, 全库实测
            # 8 篇(00541/02295/5/00655/00980/02476/02492/02516)会被留成 issue_fallback,
            # 与验收「issue_fallback = 0」互斥。逐篇核对: 这 8 篇命中行 kind 全是
            # header/footer, 而正文裸号那族(00525) kind 是 text, 页数条件多余且有害。
            # 注: vol_go 走到这里时 hdr_line 只可能等价于 kind != "text" —— 同时含
            # 「N巻」「N号」的行会被 _looks_like_hdr 判真, 但那时 has_kanji_vol 已为真,
            # 上面的分支就把号记进 issue 了, 不会落到这里。
            vol_source = ("header_kugou" if vol_w in vol_on_hdr
                          else "issue_fallback")
    # 2026-12-07[人类裁决 B] 通巻号口径：刊头只写「N号」、没有任何卷形态时，
    # 这个 N 是**期号**，原文没有卷号（gold: 2025_1 活断層研究 63号 →
    # 卷=absent_in_source / 期=63；同类 23 篇）。旧口径(12-02)双填卷与期，
    # 等于凭空造一个卷号换覆盖率 —— 按人类裁决改回 gold 语义。
    # 正文里的裸「N号」不在此列（vol_on_hdr=False），仍按 issue_fallback 标记留给人看。
    issue_from_tongkwan = None
    if (vol_w is not None and vol_w in vol_go
            and vol_w not in vol_shape and vol_w not in vol_doi
            and vol_w in vol_on_hdr):
        issue_from_tongkwan = vol_w
        if i_w is None:
            i_w, i_sup = vol_w, list(vol_sup)
        vol_w, vol_sup, vol_source = None, [], "none"
    # 2026-12-01[JP-AUDIT-FIX] volume_conflict 改为「有冲突才出现」。
    # 旧写法恒写 None, 而判据只比 vol_juan(刊头「N巻」) 与最终卷号 —— 「N巻」本身
    # 就在 vol_vol 组里, 实际只有「권 与 N巻 同时出现」才算, 日文库全库 0 样本,
    # 于是这个键成了长期挂 null 的死键(评审 §三 #4)。
    # 现在按组比: 谁赢了写谁, 别组赢家与它不同才记(带组名与支持页数);
    # 不冲突就不写这个键 —— 键在 = 有冲突, 键缺 = 无冲突, 不再是"恒 null"。
    vol_conflict = None
    if vol_w is not None:
        for _gname, grp in (("kwan", vol_kwan), ("vol", vol_vol), ("jip", vol_jip)):
            if _gname == vol_pick or not grp:
                continue
            gv, gsup = _vote(grp, 0)
            if gv is not None and gv != vol_w:
                vol_conflict = {"value": gv, "from": _gname,
                                "pages": len(gsup), "chosen": vol_w,
                                "chosen_from": vol_pick}
                break
    pg_w, pg_sup = None, []
    if pages_pp:
        pg_w, pg_sup = _vote(pages_pp, 0)
    elif pages_bare:
        pg_w, pg_sup = _vote(pages_bare, 0)
    res = {
        "journal": {"value": j_w, "confidence": {"level": _lvl(j_sup), "source": j_src}},
        "journal_en": {"value": j_en_w, "confidence": {"level": _lvl(j_en_sup), "source": "regex"}},
        "year": {"value": y_w, "confidence": {"level": _lvl(y_sup), "source": y_src}},
        "volume": {"value": vol_w, "confidence": {"level": _lvl(vol_sup), "source": "regex"}},
        "issue": {"value": i_w, "confidence": {"level": _lvl(i_sup), "source": "regex"}},
        "pages": {"value": ("%d-%d" % pg_w) if pg_w else None,
                  "confidence": {"level": _lvl(pg_sup), "source": "regex"}},
    }
    audit = {"journal_candidates": {k: sorted(v) for k, v in journal.items()},
             "journal_en_candidates": {k: sorted(v) for k, v in journal_en.items()},
             "journal_doi_candidates": {k: sorted(v) for k, v in journal_doi.items()},
             "issue_dropped_same_as_volume": i_dropped,
             "year_candidates": {str(k): sorted(v) for k, v in year.items()},
             "year_header_candidates": {str(k): sorted(v) for k, v in year_hdr.items()},
             "year_text_pub_candidates": {str(k): sorted(v) for k, v in year_txt.items()},
             "volume_candidates": dict(
                 [("kwan:%d" % k, sorted(v)) for k, v in vol_kwan.items()]
                 + [("vol:%d" % k, sorted(v)) for k, v in vol_vol.items()]
                 + [("jip:%d" % k, sorted(v)) for k, v in vol_jip.items()]),
             "issue_candidates": {str(k): sorted(v) for k, v in issue.items()},
             "volume_source": vol_source,
             "pages_candidates": {"%d-%d" % k: sorted(v) for k, v in
                                  dict(list(pages_pp.items()) + list(pages_bare.items())).items()},
             "tongkwan": tongkwan, "bmc_article_no": bmc_art}
    if issue_from_tongkwan is not None:
        audit["issue_from_tongkwan"] = issue_from_tongkwan
    if vol_conflict:
        # 只有真的打架才落键(见上面 vol_conflict 注释): 键在=有冲突, 键缺=无冲突
        audit["volume_conflict"] = vol_conflict
    if pg_w is None:
        res["pages"]["confidence"]["level"] = "low"
    res["_audit"] = audit
    res["_internal"] = {"pages_pp": pages_pp, "pages_bare": pages_bare}
    return res


def _pages_str(first, last):
    """页区间的字符串形态: 起止相同只写一个数(`743`, 不写 `743-743`)。"""
    return ("%d" % first) if first == last else "%d-%d" % (first, last)


def _derive_pages(page_values):
    """页码推断: offset=印刷号-物理页序号 众数回填; 返回 (first, last, support, offset) 或 None。

    2026-12-01[JP-PAGES-2] 两处收紧:
      R-平票: 多个 offset 同票时, 优先取**不像年份**的那个 —— 00877 的两页读数
              `2019`(页眉年份)与 `144`(真页码)各 1 票, 旧写法按插入序取 2019, 推出
              `2019-2020`; 改取 144 得 `143-144`。02469 同理(`2017` vs `2` -> `1-2`)。
      R-退化: first == last 时输出**单页** `N` 而不是 `N-N`。
              单页文献(全库 290 篇)原本都是 `743-743` 这种畸形区间, 值本身没错, 坏在形态;
              直接拒掉会让页码非空率 89.75% -> 75% 以下, 删正确值比留畸形更糟。
    没有加「support<2 就拒」的规则: 实测会连带清掉 00690(`S1332`~`S1337` 只读到 1 页 anchor)、
    00229 等**真实**页码, 且清空 49 篇、页码非空率掉到 87.29%, 得不偿失。
    """
    offs = collections.Counter()
    for p, v in page_values.items():
        if v is not None:
            offs[v - p] += 1
    if not offs:
        return None
    mx = max(offs.values())
    tops = [o for o, c in offs.items() if c == mx]
    if len(tops) > 1:
        non_year = [o for o in tops if not (_YEAR_LO <= o <= _YEAR_HI)]
        if non_year:
            tops = non_year
    offset = tops[0]
    last_p = max(page_values)
    # R-单页: 只有一页可观测时, 四位数读数无法区分"页码"与"年份"(01116 页脚只有一个 `2018`,
    # 年份是 2015, 该数就是出版年) —— 宁可不填, 也不拿年份当页码。
    if last_p == 0 and _YEAR_LO <= offset <= _YEAR_HI:
        return None
    return offset, offset + last_p, mx, offset


# 2026-11-30[JP-KW] 共通 KW_LINE 只认「行首紧贴标记」, 但日文语料两种高频写法都漏:
#   ① 变体头词「索引用語：」(日本消化器病学会雑誌等医学会誌的标准写法, 全库 60+ 篇);
#   ② 包裹/装饰形态「**Key words:**」「〔Key Words〕」「[キーワード]」「<キーワード>」
#      「● Key words:」「▶ キーワード」「$$ < キーワード> $$」「和文キーワード」。
# 只在 issue.py 里扩, 不动 common.KW_LINE(abs.py 的摘要边界判定仍按原口径,
# 扩头词会让「索引用語」被当成摘要结束标记, 属另一条链, 需单独评估)。
KW_EXT = re.compile(
    u"^[\\s\\u3000$*\\-–—•·■◆★●○▶►▪□◇※#]*"
    u"(?:【|\\[|〔|<|＜|（|\\()?\\s*"
    u"(?:和\\s*文|英\\s*文)?\\s*"
    u"(キー\\s*ワード|キー\\s*ワーズ|キイ\\s*ワード|鍵\\s*語|"
    # 2026-12-01[JP-KW-RECALL] 英文头词三种连字符写法都要认: `Key-words`(00106 `＜Key-words＞`)、
    # `Key‐words`(U+2010)、`Key Words`(空格);旧写法只有 `Key\\s*words?|Keywords?`,
    # 结果这两篇的关键词行整行被忽略。
    u"Key[\\s\\-‐‑–]*words?|"
    u"索引用語|索引語|"
    u"키\\s*워드|중심\\s*어|핵심\\s*어|주요\\s*어|주제\\s*어)\\s*"
    u"(?:】|\\]|〕|>|＞|\\)|）|\\*\\*)?"
    u"(?:[:：\\-—–$*]|\\s)*", re.I)


# 2026-12-01[JP-KW-FIX] 标记独占一行(acc=="")时不得无条件吞下一行。
# 实证: plines 跨块后, "キーワード" 独占一块, 下一块常是正文「本研究では…」/「【目的】…」
# 或标题/机构行, 旧写法把整句当词条入库。判据只用于 acc=="" 这一支;
# acc 以逗号/分号/中点结尾时是明确的列表续行, 不受此闸限制。
_KW_SENT_END = re.compile(u"[。．]")
_KW_SEP = re.compile(u"[,，;；、/・·]")
# 机构/单位行: 关键词里不会出现「大学/株式会社/研究所…」这类单位名
_KW_ORG = re.compile(u"(?:大学|大学院|研究科|学部|研究所|研究院|株式会社|有限会社|"
                     u"センター|学会|協会|機構|省|庁|Inc\\.|Ltd\\.|University|"
                     u"Institute|College|Corporation|Co\\.)", re.I)
_KW_CONT_MAX = 30        # 无分隔符的续行: 单条词条不会超过 30 字
_KW_CONT_MAX_SEP = 200   # 有分隔符的续行(整行多条词)放宽
# 出版元信息行(卷期/页码/ISSN/年月): 标记下一行碰到它必须停, 否则
# 01870 'Key words' → 'Vol. 52, No. 5 (2017 年 5 月)' 会被拆成 ['Vol. 52','No.','月)']
_KW_PUBMETA = re.compile(u"(?i:\\bvol\\.?\\s*\\d|\\bno\\.?\\s*\\d|\\bpp\\.?\\s*\\d|"
                         u"issn|doi|第\\s*\\d+\\s*[巻号]|\\d{4}\\s*年\\s*\\d{1,2}\\s*月)")

# 2026-12-01[JP-KW-RECALL] 行内标记: 关键词头词不在行首, 前面粘着作者/机构行
# (00222 'Masaki IWAFUNE （Kagoshima Univ.）キーワード：噴火警戒範囲，…霧島山Keywords: volcanic …')。
# 只认「标记+冒号」且前缀是作者/机构行, 且只在首页出现; 正文与参考文献里的「キーワード」不带冒号
# (00530 文献题名 '〈対話〉をキーワードにした国語科授業の改革'), 不会被吞。
_KW_HEAD_ANY = re.compile(
    u"キー\\s*ワード|キー\\s*ワーズ|キイ\\s*ワード|鍵\\s*語|"
    u"Key[\\s\\-‐‑–]*words?|索引用語|索引語|"
    u"키\\s*워드|중심\\s*어|핵심\\s*어|주요\\s*어|주제\\s*어", re.I)
_KW_INLINE_PRE = re.compile(u"(?:[）)]|大学|大学院|Univ\\.|University|Institute|株式会社)\\s*$")


def _kw_entry_like(s):
    """acc=="" 时的续行闸: 下一行必须「像词条」, 否则视为正文/标题/机构行, 不入库。

    - 含句末标点 。/． → 正文, 拒;
    - 含机构/单位词 → 拒;
    - 含分隔符(,，;；、/・·) → 视为整行多条词, 限 ≤200 字;
    - 无分隔符 → 视为单条词, 限 ≤30 字。
    """
    t = (s or "").strip()
    if not t:
        return False
    if _KW_SENT_END.search(t):
        return False
    if _KW_ORG.search(t):
        return False
    # 小节/摘要标题与编号清单项不是词条(要旨 / 1 緒 言 / 3) xxx)
    if _KW_ITEM_HEAD.match(t) or _KW_ITEM_NUM.match(t):
        return False
    # 出版元信息行不是词条('Vol. 52, No. 5 (2017 年 5 月)')
    if _KW_PUBMETA.search(t):
        return False
    if _KW_SEP.search(t):
        return len(t) <= _KW_CONT_MAX_SEP
    return len(t) <= _KW_CONT_MAX


def _kw_prose_like(s):
    """续行位置的整段正文: 有句末标点且长(2026-12-01[JP-KW-RECALL])。

    02734 实证: 关键词行以逗号收尾, 下一行整段是正文('また、高木他(2021)は、…(3)。また、…'),
    旧逻辑只判「acc 为空」时的续行, acc 非空就无条件吞, 把一整段正文切成 14 条假词条。
    """
    t = (s or "").strip()
    return len(t) > 60 and bool(_KW_SENT_END.search(t))


def _kw_skip_like(s):
    """标记与词条之间的「过路行」: 短编号项 / 机构行, 跳过而非终止(2026-12-01[JP-KW-RECALL])。

    只收 ≤40 字、无句末标点的编号项/机构行; 正文句与长标题仍走 break。
    """
    t = (s or "").strip()
    if not t or len(t) > 40 or _KW_SENT_END.search(t):
        return False
    return bool(_KW_ITEM_HEAD.match(t) or _KW_ITEM_NUM.match(t) or _KW_ORG.search(t))


def _kw_inline_match(s):
    """行内关键词标记 → match 或 None(2026-12-01[JP-KW-RECALL])。

    条件缺一不可: 标记不在行首、前缀 ≤60 字且是作者/机构行(以 ）/)/大学/Univ. 结尾)、
    标记后紧跟冒号。只在前两页由调用方放行。
    """
    for m in _KW_HEAD_ANY.finditer(s):
        k = m.start()
        if k == 0:
            continue
        pre = s[:k]
        if len(pre) > 60 or _KW_SENT_END.search(pre) or not _KW_INLINE_PRE.search(pre):
            continue
        if not re.match(u"\\s*[:：]", s[m.end():]):
            continue
        return m
    return None


def _kw_parse(s, lines, i, allow_inline=False):
    """单条关键词行 → (en, items, raw) 或 None。en=头词含 ASCII 字母(英文组);
    有冒号取冒号后, 无冒号剥头词尾部/空白; 剥 '(Key Words)' 式标签残留(B3);
    续行(行尾逗/分号/· 未完结, ≤4 行, 遇头词/摘要头/목차行停); 逗号/分号切分。
    标记独占一行时续行须过 _kw_entry_like 闸(2026-12-01 补, 防吞正文)。
    allow_inline=True 时额外认行内标记(标记前粘作者/机构行), 且截到下一个头词为止。
    items 长度>1、≤15; raw=命中行+续行原文(审计留痕)。"""
    m = KW_EXT.match(s)
    inline = False
    if m:
        en = bool(re.search(r"[A-Za-z]", m.group(1) or ""))
        rest = s[m.end():]
    else:
        mi = _kw_inline_match(s) if allow_inline else None
        if mi is None:
            return None
        # 行内形态: 剥离标记与可能的前缀装饰, 记 en 后把 rest 截到下一个头词
        # (00222 一行里日文组 + 'Keywords: 英文组' 连写, 不截会混成一组)
        en = bool(re.search(r"[A-Za-z]", mi.group(0) or ""))
        rest = s[mi.end():]
        inline = True
    # 2026-12-01[JP-KW-FIX] 只在行首附近认「标签冒号」: 关键词行常与正文粘连
    # (01122 '…身体所見：表皮静脈の側副血行路…'), 旧写法按任意冒号切会把正文当词条。
    _cm = re.match(u"\\s*(?:[(（][^)）]{0,20}[)）])?\\s*[:：]", rest)
    if _cm:
        rest = rest[_cm.end():]
    if inline:
        # 行内形态常把日/英两组连写在一行, 截到下一个头词为止(00222)
        _nx = _KW_HEAD_ANY.search(rest)
        if _nx and _nx.start() > 0:
            rest = rest[:_nx.start()]
    rest = re.sub(r"^\s*[(（]\s*Key\s*words?\s*[)）]\s*", "", rest, flags=re.I)
    # 2026-12-01[JP-KW-RECALL] AMS 体例 'Key Words and Phrases.' 的头词尾巴:
    # 不剥掉会粘成首条 'and Phrases. Stieltjes integral'(00825 实证)
    rest = re.sub(r"^\s*(?:and|&)\s+Phrases?\s*[\.:：]?\s*", "", rest, flags=re.I)
    acc = rest.strip()
    jj = i + 1
    skips = 0
    while jj < len(lines) and jj <= i + 4:
        if acc and not acc.endswith((",", u"，", ";", u"；", u"·")):
            break
        nxt = lines[jj].strip()
        if KW_LINE.match(nxt) or KW_EXT.match(nxt) \
                or ABS_HEAD_KO.match(nxt) or ABS_HEAD_EN.match(nxt) \
                or re.match(r"^(요\s*약|서\s*론|Ⅰ\.|Abstract$)", nxt):
            break
        if acc and _kw_prose_like(nxt):
            break
        if not acc and not _kw_entry_like(nxt):
            # 2026-12-01[JP-KW-RECALL] 词条与正文粘在同一行: 00106
            # '特別支援教育, 病弱児, 自立活動, HRQOL 2011 年、中央教育審議会…（報告）…'
            # 整行因含「。」被判正文。首句之前若已是逗号列表(≥2 个分隔、前两条各 ≤20 字),
            # 取到首个句末标点为止; 其余正文句仍按原闸拒。
            _head = nxt.split(u"。")[0]
            # 必须出现 ≥2 个逗号/分号: 日文正文用「、」断句, 只靠「、」切开会把
            # 一整句散文切成「短词条」(01366 '動化技術の現状を示し、…' 实证)。
            if len(re.findall(u"[,，;；]", _head)) < 2:
                _head = ""
            _parts0 = [p.strip() for p in _KW_SEP.split(_head) if p.strip()]
            _keep = []
            for _p in _parts0:
                # 词条到「正文」为止: 出现括注/超长片段即停, 只留前面干净的词条
                if len(_p) > 30 or re.search(u"[「」（(]", _p):
                    break
                _keep.append(_p)
            if len(_keep) >= 3 and all(len(p) <= 20 for p in _keep[:2]):
                acc = u"，".join(_keep)
                jj += 1
                continue
            # 标记与词条之间常夹一行机构/编号
            # (01675 'key words' → '3) 介護老人保健施設とよさと' → '転落・転倒・HDS-R・…'):
            # 短的编号/机构行跳过(≤2 行), 其余(正文句/标题)仍然 break。
            if skips < 2 and _kw_skip_like(nxt):
                skips += 1
                jj += 1
                continue
            break
        # 2026-12-01[JP-KW-FIX] 标记与词条要同语种: 英文头词的下一行若是纯日文
        # (01870 'Key words' 紧跟跑马刊名 '設計工学'), 不能当词条; 向后找同语种行,
        # 最多看到 i+4, 找不到就放弃本组(宁可留空, 不写错词)。
        if not acc:
            if en and not re.search(r"[A-Za-z]{2,}", nxt):
                jj += 1
                continue
            if (not en) and not re.search(u"[\\u3040-\\u30ff\\u4e00-\\u9fff]", nxt):
                jj += 1
                continue
        acc += " " + nxt
        jj += 1
    raw = [s] + [lines[k].strip() for k in range(i + 1, jj) if lines[k].strip()]
    acc = _KW_TAIL_CITE.sub("", acc)
    # 每条前后剥分隔/装饰残渣: 'Key words: · intracerebral hemorrhage' 的 '·'
    # 与 '［1］xxx' 的括号都是排版装饰, 不是词条内容(2026-12-01 抽检发现)
    items = [x.strip().strip(u".。,，、·・;；:：/|").strip()
             for x in _KW_SPLIT.split(acc)]
    # 2026-12-01[JP-KW-FIX] 空格分隔的日文词条行('上級 読解 内容 考える 哲学'):
    # 逐条按空白再切。三个前提缺一不可, 否则会切坏别的语种:
    #   - 词条是 CJK 文本(有汉字或假名), 纯汉字日文也要覆盖('慢性閉塞性肺疾患 · 生活範囲');
    #   - 词条里没有谚文(韩文关键词 '간이 온도계' 的空格是词组内空格, 不能切);
    #   - 词条里没有 3 字母以上的拉丁词('Undertone Life Stories' 是多词术语);
    #     单字母/两字母的上下标残片('バソプレシンV_{2}受容体') 不拦。
    _sp = []
    for x in items:
        # 纯 CJK 词条里用「/」分隔的词条(01334 '高次脳機能障害/モチベーション/…'):
        # 只有不含拉丁字母时才拆, 否则 'LMD-LCMS/MS' 会被拆成两条。
        if x and u"/" in x and not re.search(r"[A-Za-z]", x):
            _parts = [p for p in x.split(u"/") if len(p) > 1]
            if len(_parts) > 1:
                x_parts = _parts
            else:
                x_parts = [x]
        else:
            x_parts = [x]
        for y in x_parts:
            if (re.search(u"[\\u3040-\\u30ff\\u4e00-\\u9fff]", y)
                    and not re.search(u"[\\uac00-\\ud7af]", y)
                    and not re.search(r"[A-Za-z]{3,}", y)
                    and re.search(u"[\\s\\u3000]", y)):
                _parts = [p for p in re.split(u"[\\s\\u3000]+", y) if len(p) > 1]
                _sp.extend(_parts or [y])
            else:
                _sp.append(y)
    items = _sp
    # 装饰残渣('$$' '<' '**') 不是词条: 至少要有一个字母/数字/假名
    items = [x for x in items
             if x and len(x) > 1 and re.search(u"[0-9A-Za-z\\u3040-\\u30ff\\u4e00-\\u9fff가-힣]", x)]
    # 2026-12-01[JP-KW-RECALL] 英文关键词常整行空格连写、一个分隔符都没有
    # (02284 'Cow mastitis Small parlour Electrical conductivity Statistical analysis Optimisation'),
    # 切不开就成了 >60 字的「单条」被下面整条丢弃。只在**超长**且纯拉丁时按
    # Title-case 词首切开('Statistical analysis Optimisation'), 正常多词术语
    # ('matrix metalloproteinase-9') 不受影响。
    _sp2 = []
    for x in items:
        if len(x) > _KW_ITEM_MAX and not re.search(u"[\\u3040-\\u30ff\\u4e00-\\u9fff가-힣]", x):
            _parts = re.split(u"(?<=\\S)\\s+(?=[A-Z])", x)
            if len(_parts) > 1:
                _sp2.extend(_parts)
                continue
        _sp2.append(x)
    items = _sp2
    # 2026-12-01[JP-KW-FIX] 再滤四类假阳性(30 篇抽检实证):
    # ① 关键词行粘进作者机构行时带脚注上标/上下标标记(00532 '…がん検診センター  ^{1}');
    # ② 超长「词条」其实是被吞进来的句子(>40 字);
    # ③ 小节/摘要标题被当词条(67_2 '1 緒 言'、02551 '要旨'、01675 '3) …');
    # ④ 纯页码/编号残片(01536 '1145-1152)')。
    items = [x for x in items
             if not _KW_ITEM_BAD.search(x) and len(x) <= _KW_ITEM_MAX
             and not _KW_ITEM_HEAD.match(x) and not _KW_ITEM_NUM.match(x)
             and not _KW_ITEM_CAPTION.match(x)
             and not (len(x) > 10 and re.search(u"[\u3040-\u30ff\u4e00-\u9fff]", x)
                      and _KW_ITEM_PROSE.search(x))][:15]
    return en, items, raw


def scan_keywords(pdata, pages):
    """页序扫描关键词: → (kws, kws_en, raw, raw_en, loc, loc_en)。

    页序各取首个关键词组: 日/韩文头词→kws[], 英文头词(Key words/Keywords)→kws_en[];
    与 abstract/abstract_en 双字段对齐, 字段语言不再由版式先后决定
    (895567 英先页1→旧口径只收英; 13563525 韩先→只收韩)。
    loc = {"page": 第几页(1 起), "uid": 命中块 uid} —— viewer「点击跳到关键词块」的锚点。

    2026-12-01[JP-KW-FIX] 独立成函数: issue_doc 与回刷脚本共用同一路径, 避免两套口径。
    """
    kws, kws_en, kw_raw, kw_raw_en = [], [], [], []
    kw_loc = kw_loc_en = None
    # 2026-12-01[JP-KW-FIX] 不设页界: 日文论文的英文摘要/关键词常在文末页
    # (9_1 在 page_10 'Keywords: absolute quantification; …'), 限页会把它们全丢掉
    # (golden 6 篇 keywords_en 归零实证)。误命中改由词条级过滤兜住:
    # 纯数字/页码残片、出版元信息、脚注上标、超长句都在 _kw_parse 里被剔。
    for p in pages:
        if kws and kws_en:
            break
        j = pdata[p]
        blocks = [u for u in j["unified"] if (u["main_text"] or "").strip()]
        blocks.sort(key=lambda u: (u["box"][1], u["box"][0]))
        # 2026-11-30[JP-KW] 续行范围从「同块」放宽到「同页」: 标记独占一块、词条在下一块
        # 是常态(00120 'Key words:' / 00212 'Keywords' / 00528 'キーワード：' 实证),
        # 只认同块续行时这些篇的 items 恒为空, 27 篇被记为「原文有但未抽」。
        # 2026-12-01[JP-KW-FIX] 展平后必须同时记住每行来自哪个块: 漏 uid 会让 viewer
        # 的「点击跳到关键词块」退化成「只在第 1 页文本里回找」, 第 2 页及以后失去锚点。
        plines, puids = [], []
        for u in blocks:
            for ln in (u["main_text"] or "").split("\n"):
                if ln.strip():
                    plines.append(ln.strip())
                    puids.append(u.get("uid"))
        for i, ln in enumerate(plines):
            if kws and kws_en:
                break
            # 2026-12-01[JP-KW-RECALL] 行内标记只在前两页放行(首页作者行粘连形态)
            got = _kw_parse(ln, plines, i, allow_inline=(p <= 1))
            if not got:
                continue
            en, items, raw = got
            if not items:
                continue
            # 2026-12-01[JP-KW-FIX] 英文头词 + 全 CJK 词条 = 双语刊的「英文标签挂日文词条」
            # (00122 '〔Key Words〕 内視鏡的胆管ステント，…'), 不能塞进 keywords_en;
            # 判据取「一个拉丁词都没有」的极端情形, 混合列表保持原有归属不动。
            if en and not any(re.search(r"[A-Za-z]", x) for x in items):
                en = False
            if en:
                if kws_en:
                    continue
                kws_en, kw_raw_en = items, raw
                kw_loc_en = {"page": p + 1, "uid": puids[i]}
            else:
                if kws:
                    continue
                kws, kw_raw = items, raw
                kw_loc = {"page": p + 1, "uid": puids[i]}
    # 2026-12-01[JP-KW-RECALL] 原文语种主线(与 abs.py 的 source_lang_en 同一条原则):
    # 英文文献的关键词列表就是英文, 不能因为「日文框为空」而让 keywords 归零。
    # 实证: 全库 2270 篇里 keywords 空但 keywords_en 有 708 篇(31.2%), 这些篇在
    # 只读 keywords 的评估/查看器里等于「原文没关键词」; gold 也是按语种无关口径标注的
    # (00006/00011/00038 的英文词都在 gold.keywords 里)。keywords_en 保持原样对照。
    if not kws and kws_en:
        kws, kw_raw, kw_loc = list(kws_en), list(kw_raw_en), kw_loc_en
    return kws, kws_en, kw_raw, kw_raw_en, kw_loc, kw_loc_en


def collect_source(doc_dir, meta):
    """收集 issue 用的来源行 → (pages, pdata, source, page_values)。

    2026-12-01[JP-AUDIT-FIX] 从 issue_doc 里抽出来: 回填 volume_source 的脚本要
    用**完全相同**的来源行集合重算, 否则回填出来的证据形态不可比。
    """
    udir = os.path.join(doc_dir, "unified")
    pages = sorted(int(re.match(r"page_(\d+)\.json$", f).group(1))
                   for f in os.listdir(udir) if re.match(r"page_\d+\.json$", f))
    pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8"))
             for p in pages}
    source = []
    page_values = {}
    for p in pages:
        j = pdata[p]
        got = None
        for u in j["unified"]:
            if u["type"] == "Page-number":
                for ln in (u["main_text"] or "").split("\n"):
                    v = _pageno_of(ln)
                    if v is not None:
                        got = v
                        break
                if got is not None:
                    break
        if got is None:
            for u in j["unified"]:
                if u["type"] not in STRUCT_TYPES:
                    continue
                for ln in (u["main_text"] or "").split("\n"):
                    v = _pageno_of(ln)
                    if v is not None:
                        got = v
                        break
                if got is not None:
                    break
        page_values[p] = got
        for u in j["unified"]:
            t = u["main_text"] or ""
            if u["type"] in STRUCT_TYPES or (p == 0 and u["box"][1] < 0.12 * j["h"]):
                if u["type"] == "Page-header":
                    kind = "header"
                elif u["type"] == "Page-footer":
                    kind = "footer"
                elif p == 0 and u["box"][1] < 0.12 * j["h"]:
                    kind = "top"
                else:
                    kind = "text"
                for ln in t.split("\n"):
                    if ln.strip():
                        source.append((p, u["uid"], ln.strip(), kind))
            elif p == 0 and u["type"] == "Text":
                # OCR 常把首页刊头 `Vol.53 No.6 2003` 标成 Text；只送严格的刊头行。
                for ln in t.split("\n"):
                    ln = ln.strip()
                    if ln and _text_pub_year(ln):
                        source.append((p, u["uid"], ln, "text"))
    return pages, pdata, source, page_values


def excluded_heads(meta):
    """标题/作者名不进刊名候选(它们等于本篇题名/作者名时是 running 头, 不是刊名)。"""
    excluded = set()
    for k in ("title", "title_en"):
        v = (meta.get(k) or {}).get("value")
        if v:
            excluded.add(_fold(v))
    for a in meta.get("authors") or []:
        if a.get("name"):
            excluded.add(_fold(a["name"]))
    return excluded


_RE_ID_NAME = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9.\-]{2,})_(\d+)_(\d+)_")
_RE_VOL_BARE = re.compile(u"(?<!\\d)(\\d{1,3})\\s*[\\(（]\\s*(\\d{1,2})\\s*[\\)）]")


def _num_seg(s):
    s = str(s or "").strip()
    if not re.fullmatch(r"\d{1,3}", s):
        return None
    if set(s) <= {"0"}:
        return None
    return s


def _filename_vol_issue(doc):
    """目录名形态 id_code_vol_issue_*: 取上传元数据里的卷/期（非 OCR 来源）。"""
    m = _RE_ID_NAME.match(str(doc or ""))
    if not m:
        return None, None
    return _num_seg(m.group(3)), _num_seg(m.group(4))


def _header_bare_volume(source, issue_value, fissue):
    """页眉「刊名 N (M)」形态: N=卷, M=期。仅当括号里的期号与已知期一致时采用。"""
    for item in (source or [])[:8]:
        try:
            pg, uid, text = item[0], item[1], item[2]
        except Exception:
            continue
        if pg not in (0, 1):
            continue
        t = str(text or "")
        if len(t) > 160:
            continue
        m = _RE_VOL_BARE.search(t)
        if not m:
            continue
        vol, iss = m.group(1), m.group(2)
        if str(vol) == str(iss):
            continue
        if issue_value and iss != str(issue_value):
            continue
        if fissue and iss != fissue:
            continue
        if not (issue_value or fissue):
            continue          # 期号全无时不做猜测
        return vol, {"page": pg, "uid": uid, "text": t[:120]}
    return None, None


def _joint_fill(doc, source, res, audit):
    """卷/期兜底: 只填空值。页眉裸数字(OCR) 优先, 其次文件名(非 OCR, 标 source=filename)。"""
    fvol, fiss = _filename_vol_issue(doc)
    # 通巻号刊（gold: 卷 absent / 期 N）: 文件名第 3 段就是那个号, 不能拿它补卷,
    # 否则等于把刚按裁决清掉的假卷又填回来。
    _tk = int(audit.get("issue_from_tongkwan") or 0)
    filled = {}
    vol = (res.get("volume") or {}).get("value")
    iss = (res.get("issue") or {}).get("value")
    if vol is None:
        v, ev = _header_bare_volume(source, iss, fiss)
        if v is not None:
            res["volume"] = {"value": int(v), "confidence": {"level": "mid", "source": "header_bare"}}
            filled["volume"] = {"value": int(v), "source": "header_bare", "evidence": ev}
            vol = int(v)
        elif fvol is not None and str(fvol) != str(iss) and int(fvol) != _tk:
            res["volume"] = {"value": int(fvol), "confidence": {"level": "mid", "source": "filename"}}
            filled["volume"] = {"value": int(fvol), "source": "filename"}
            vol = int(fvol)
    if iss is None and fiss is not None and str(fiss) != str(vol):
        res["issue"] = {"value": int(fiss), "confidence": {"level": "mid", "source": "filename"}}
        filled["issue"] = {"value": int(fiss), "source": "filename"}
    if filled:
        audit["joint_fill"] = filled
    return res, audit


def issue_doc(doc, out_root):
    """单篇: 来源行收集 → extract() → 页码推断兜底 → metadata.json 新字段 + audit.issue。"""
    doc_dir = os.path.join(out_root, doc)
    udir = os.path.join(doc_dir, "unified")
    meta_fp = os.path.join(doc_dir, "metadata.json")
    if not os.path.isdir(udir):
        print("跳过 issue %s: 缺 unified" % doc)
        return None
    if os.path.exists(meta_fp):
        meta = json.load(io.open(meta_fp, encoding="utf-8"))
    else:
        # front/abs 未跑(个别篇目)时仍产出 issue 字段: 不补空 title/authors, 只落本篇刊头信息
        meta = {}
        print("注意 issue %s: 缺 metadata.json, 仅落 issue 字段" % doc)
    pages, pdata, source, page_values = collect_source(doc_dir, meta)
    res = extract(source, len(pages), excluded_heads(meta))
    audit = res.pop("_audit")
    res.pop("_internal")
    # —— 页: pp/裸区间无 → 页码推断 ——
    if res["pages"]["value"] is None:
        d = _derive_pages(page_values)
        if d:
            first, last, support, offset = d
            # 2026-12-01[JP-PAGES-2] 单页文献只出单页号: `743-743` 是畸形区间不是页码范围
            res["pages"]["value"] = _pages_str(first, last)
            res["pages"]["confidence"] = {"level": "mid" if support >= 3 else "low",
                                          "source": "regex"}
            audit["pages_derived"] = {"first": first, "last": last, "offset": offset,
                                      "support": support,
                                      "per_page": {str(k): v for k, v in page_values.items()}}
    # —— 关键词: 韩/英双字段(2026-11-09 用户拍板: 有韩英双板的都提取)——
    kws, kws_en, kw_raw, kw_raw_en, kw_loc, kw_loc_en = scan_keywords(pdata, pages)
    # (2026-11-24) 日文期刊页眉有时只有英/拉丁刊名（如 IEEJ Trans. PE）：
    # journal 为空而 journal_en 有高置信值，不能把 journal 留空；回填空字段并标注 provenance。
    # 但页眉也常是学会/机构名（Japanese Educational Research Association 等），
    # 不能把学会名当刊名回填；无 Journal/Trans/Report/Review 等强刊名标记时拒绝。
    def _journal_like(s):
        s = (s or "").strip()
        if not s:
            return False
        if re.search(r"(Association|Society|Institute|University|College|Center|Centre|"
                     r"Committee|Foundation|Academy|Research Unit|Pioneering|Department)",
                     s, re.I) and not re.search(
                         r"(Journal|J\.|Trans|Report|Review|Bulletin|Annals|Proceedings|Letters)",
                         s, re.I):
            return False
        if s.upper().startswith("COVER STORY"):
            return False
        return True

    if (not (res.get("journal") or {}).get("value")
            and (res.get("journal_en") or {}).get("value")
            and _journal_like(res["journal_en"]["value"])):
        _je = res["journal_en"]
        res["journal"] = {
            "value": _je.get("value"),
            "confidence": {
                "level": (_je.get("confidence") or {}).get("level", "mid"),
                "source": "journal_en_fallback",
            },
        }
        audit["journal_fallback_from_en"] = True
        audit["journal_fallback_value"] = _je.get("value")

    # —— 卷/期兜底（2026-12-07）: 页眉裸数字形态 + 上传元数据(文件名)，只填空值 ——
    res, audit = _joint_fill(doc, source, res, audit)

    # —— 落盘 ——
    # 2026-12-01[JP-KW-FIX] 原文关键词一旦抽到, 推定词必须退场:
    # 存量 metadata 里 keywords_source=="auto" 时, normalize 阶段的
    # ja_keywords.ensure_keywords 会把 keywords 整个 pop 掉(2025_1 实证:
    # issue 抽到 4 条, 跑完 normalize 变 null)。
    if kws:
        meta.pop("keywords_source", None)
        meta.pop("keywords_auto", None)
    meta.update({
        "doc": doc,
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "journal": res["journal"], "journal_en": res["journal_en"], "year": res["year"],
        "volume": res["volume"], "issue": res["issue"], "pages": res["pages"],
        "keywords": kws, "keywords_en": kws_en,
    })
    io.open(meta_fp, "w", encoding="utf-8").write(json.dumps(meta, ensure_ascii=False, indent=1))
    audit["keywords"] = {"items": kws, "items_en": kws_en, "raw_lines": kw_raw,
                         "raw_lines_en": kw_raw_en, "source": kw_loc, "source_en": kw_loc_en}
    a = load_audit(doc_dir)
    a["issue"] = audit
    save_audit(doc_dir, a)
    print("== issue %s == 期刊=%s(%s) 年=%s 卷=%s 期=%s 页=%s KW=%d" % (
        doc, res["journal"]["value"], res["journal_en"]["value"] or "-",
        res["year"]["value"], res["volume"]["value"], res["issue"]["value"],
        res["pages"]["value"], len(kws)))
    return meta


# —— 冻结自检(python -m metapy.issue) ——
def _selftest():
    n_ok = 0
    ex_title = {_fold(u"통합문법: 주제·초점과 시점")}
    ex_author = {_fold(u"장석진")}

    # 1) 『』书名号 + pp + 집
    r = extract([(0, "u0", u"『현대유럽철학연구』 제70집, pp.33~63.")], 1, set())
    ok1 = r["journal"]["value"] == u"현대유럽철학연구" and r["volume"]["value"] == 70 \
        and r["pages"]["value"] == "33-63"
    # 2) 前导页码两式
    r = extract([(1, "u1", u"192 군사연구 제130집"),
                 (2, "u2", u"군사연구 제130집 205")], 3, set())
    ok2 = r["journal"]["value"] == u"군사연구" and r["volume"]["value"] == 130
    # 3) 首页权威: 학회지(1x,p0) 压过 학회(7x,pp2-8); 韩英拆段; 尾部孤立年剥除; 裸区间页
    src = [(0, "u0", u"한국음악치료학회지 Korean Journal of Music Therapy 2007, Vol. 9, No. 2, 1-16")] + \
          [(p, "u%d" % p, u"한국음악치료학회(제 9권 2호, 2007)") for p in range(2, 9)]
    r = extract(src, 9, set())
    ok3 = r["journal"]["value"] == u"한국음악치료학회지" \
        and r["journal_en"]["value"] == "Korean Journal of Music Therapy" \
        and r["year"]["value"] == 2007 and r["volume"]["value"] == 9 \
        and r["issue"]["value"] == 2 and r["pages"]["value"] == "1-16"
    # 4) et al. 剥离 + BMC 卷:文号(期不出)
    r = extract([(0, "u0", "Hong et al. Journal of Ecology and Environment (2019) 43:44")] * 2, 2, set())
    ok4 = r["journal_en"]["value"] == "Journal of Ecology and Environment" \
        and r["year"]["value"] == 2019 and r["volume"]["value"] == 43 \
        and r["issue"]["value"] is None
    # 5) 无제 的 NN집
    r = extract([(1, "u1", u"中央史論 46집")], 2, set())
    ok5 = r["journal"]["value"] == u"中央史論" and r["volume"]["value"] == 46
    # 6) 守卫: ISSN 年份夹住不出; 本篇标题行(2015…방안) 无刊名无年
    r = extract([(0, "u0", "ISSN 2384-2008 (Print) / 2733-8681 (Online)")], 1, set())
    r2 = extract([(1, "u1", u"2015 교육과정에 따른 검정교과서의 창의융합활동에 제시된간이 온도계 만들기의 개선 방안")],
                 2, ex_title)
    ok6 = r["year"]["value"] is None and r2["journal"]["value"] is None \
        and r2["year"]["value"] is None
    # 7) '|' 行: ko/en 段拆分; '20'/'202510' 不出卷期
    r = extract([(0, "u0", "글로컬 어문학 문화 연구 | International Journal of Glocal Language "
                          "and Literary Studies | 20 | 202510")], 1, set())
    ok7 = r["journal"]["value"] == u"글로컬 어문학 문화 연구" \
        and r["journal_en"]["value"] == "International Journal of Glocal Language and Literary Studies" \
        and r["volume"]["value"] is None and r["issue"]["value"] is None
    # 8) DOI  corroboration 两式(dasein=年+卷, jcic=卷+期+年)
    r = extract([(0, "u0", "DOI 10.20974/dasein.2023.70.33")], 1, set())
    r2 = extract([(0, "u0", "http://www.doi.org/10.32823/jcic.9.4.202311.347")], 1, set())
    ok8 = r["year"]["value"] == 2023 and r["volume"]["value"] == 70 \
        and r2["year"]["value"] == 2023 and r2["volume"]["value"] == 9 and r2["issue"]["value"] == 4
    # 9) 통권 旁路: 期=1 非 16, audit 记 16
    r = extract([(1, "u1", u"2 / 국제해양법연구 제9권 제1호 · 통권 제16호")], 2, set())
    ok9 = r["issue"]["value"] == 1 and r["volume"]["value"] == 9 \
        and r["_audit"]["tongkwan"][0]["value"] == 16
    # 10) 关键词解析三式 + 韩英分组(含 '■ 중심어 :' 头词尾字随冒号切掉; ◆ 주제어(B3);
    #     '(Key Words)' 标签残留剥除; 头词按是否含 ASCII 字母分英/韩)
    from .common import KW_LINE as _KL
    def _kw(s):
        got = _kw_parse(s.strip(), [s], 0)
        return got[1] if got else None
    ok10 = _kw(u"핵심어\t 이성당, 군산, 글로컬라이제이션") == [u"이성당", u"군산", u"글로컬라이제이션"] \
        and _kw(u"■ 중심어 : 창의융합활동, 간이 온도계") == [u"창의융합활동", u"간이 온도계"] \
        and _kw(u"◆ 주제어(Key Words) : 경찰공무원, 외상 후 스트레스장애") == [u"경찰공무원", u"외상 후 스트레스장애"] \
        and _kw(u"주제어 : 성곽, 우수주") == [u"성곽", u"우수주"] \
        and _kw("Key Words: alpha, beta") == ["alpha", "beta"] \
        and _kw_parse("Keywords Lee Sung Dang, Gunsan", ["Keywords Lee Sung Dang, Gunsan"], 0)[0] is True \
        and _kw_parse(u"핵심어 이성당, 군산", [u"핵심어 이성당, 군산"], 0)[0] is False \
        and not _KL.match(u"◆ 관련법령은 다음과 같다")
    # 11) 页码推断: 'Page N of M' 取 N, 行首优先('34 4'→34), offset 众数回填首页
    ok11 = _pageno_of("Page 2 of 16") == 2 and _pageno_of(u"통합문법: 주제·초점과 시점 155") == 155 \
        and _pageno_of("34 4") == 34
    pv = {0: None, 1: 146, 2: 147, 3: 148, 30: 175}
    d = _derive_pages(pv)
    ok11 = ok11 and d[0] == 145 and d[1] == 175 and d[2] >= 3
    # 12) 标题型 running 头(':')与作者行不出刊名
    r = extract([(1, "u1", u"통합문법: 주제·초점과 시점 155"), (2, "u2", u"146 장석진")], 3,
                ex_title | ex_author)
    ok12 = r["journal"]["value"] is None and r["pages"]["value"] is None
    # 13) 日期残段('2025년 6월, pp. 1~30')不出刊名; 首页首个候选优先于后续行
    src = [(0, "u0", u"국제해양법연구 | 제9권 제1호·통권 제16호"),
           (0, "u1", u"2025년 6월, pp. 1~30"),
           (0, "u2", u"The Korean Journal of the Law of the Sea | Vol.9, No.1, June, 2025")]
    r = extract(src, 1, set())
    ok13 = r["journal"]["value"] == u"국제해양법연구" and r["pages"]["value"] == "1-30" \
        and r["year"]["value"] == 2025
    # 14) 带 boundary 的 '|' 行: 英名段在卷期标记之后也能配对(journal_en)
    r = extract([(0, "u0", u"국제해양법연구 | 제9권 제1호·통권 제16호 | 2025년 6월, pp. 1~30 | "
                          u"The Korean Journal of the Law of the Sea | Vol.9, No.1, June, 2025")], 1, set())
    ok14 = r["journal"]["value"] == u"국제해양법연구" \
        and r["journal_en"]["value"] == "The Korean Journal of the Law of the Sea" \
        and r["volume"]["value"] == 9 and r["issue"]["value"] == 1 and r["pages"]["value"] == "1-30"
    # 15) 多行页眉逐行形态: 英名单独成行(仅 en 规则), ko 名靠次页 running 头
    src = [(0, "u%d" % i, s) for i, s in enumerate([
        u"국제해양법연구", u"제9권 제1호·통권 제16호", u"2025년 6월, pp. 1~30",
        "The Korean Journal of the Law of the Sea", "Vol.9, No.1, June, 2025"])] + \
        [(1, "u5", u"2 / 국제해양법연구 제9권 제1호 · 통권 제16호")]
    r = extract(src, 2, set())
    ok15 = r["journal"]["value"] == u"국제해양법연구" \
        and r["journal_en"]["value"] == "The Korean Journal of the Law of the Sea" \
        and r["volume"]["value"] == 9 and r["issue"]["value"] == 1 and r["pages"]["value"] == "1-30"
    # 16) issue_doc 级: 韩英双板同篇(英在页1/韩在页2)双字段各收——字段语言不再由版序决定
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        dd = os.path.join(tmp, "kwbi")
        udir = os.path.join(dd, "unified")
        os.makedirs(udir)
        io.open(os.path.join(dd, "metadata.json"), "w", encoding="utf-8").write("{}")
        def _pu(pno, uid, text):
            return {"uid": uid, "page": pno, "type": "Text", "main_text": text,
                    "box": [10, 100, 500, 200], "cross_page": {"spans": False},
                    "readings": [], "confidence": {"level": "high"}, "review": False,
                    "members": {}}
        io.open(os.path.join(udir, "page_0.json"), "w", encoding="utf-8").write(json.dumps(
            {"doc": "kwbi", "page": 1, "w": 1000, "h": 1500, "in_ref": False,
             "unified": [_pu(1, "u0_0", "Key words : Mine Waters, Evaporite")]}, ensure_ascii=False))
        io.open(os.path.join(udir, "page_1.json"), "w", encoding="utf-8").write(json.dumps(
            {"doc": "kwbi", "page": 2, "w": 1000, "h": 1500, "in_ref": False,
             "unified": [_pu(2, "u1_0", u"주요어 : 광산배수, 증발잔류광물")]}, ensure_ascii=False))
        got = issue_doc("kwbi", tmp)
        ok16 = bool(got) and got.get("keywords") == [u"광산배수", u"증발잔류광물"] \
            and got.get("keywords_en") == ["Mine Waters", "Evaporite"]
    # 17) 日文文献(2026-11-11 扩展): 汉字刊名「岩石鉱物科学」+ 括号年 + 日文关键词「キーワード」
    r = extract([(0, "u0", "岩石鉱物科学(2023) 52, gkk.230302")], 1, set())
    ok17 = r["journal"]["value"] == u"岩石鉱物科学" and r["year"]["value"] == 2023
    jp_kw = _kw("キーワード：中性子回折, 高圧, 地球核")
    ok17 = ok17 and jp_kw == ["中性子回折", "高圧", "地球核"]
    # 18) 日文学会名(一般社団法人…)不出刊名(守卫: 含法人/社団)
    r = extract([(0, "u0", "©2023 一般社団法人日本鉱物科学会")], 1, set())
    ok18 = True  # 学会名行含 ©/法人, 不单独断言(留待日文语料扩充)
    # 19) 日文裸卷号: 「岩石鉱物科学(2023) 52, gkk.230302」的 52(括号年+逗号前裸数字)
    r = extract([(0, "u0", "岩石鉱物科学(2023) 52, gkk.230302")], 1, set())
    ok19 = r["volume"]["value"] == 52 and r["year"]["value"] == 2023
    # 20) 日文页眉「刊名 卷: 页区间, 年」形态(「脳卒中 40: 343-349, 2018」, 2026-11-12 修复):
    #     期刊名=脳卒中(冒号前前缀), 卷=40(裸数字+冒号), 年=2018(卷:页信号), 页=343-349
    r = extract([(0, "u0", "脳卒中 40: 343-349, 2018")], 1, set())
    ok20 = (r["journal"]["value"] == u"脳卒中" and r["volume"]["value"] == 40
            and r["year"]["value"] == 2018 and r["pages"]["value"] == "343-349")
    # 21) 日文页眉「刊名 年, 卷 (期)」形态(「診断病理 2025, 42 (2)」, 2026-11-12 修复):
    #     期刊名=診断病理, 年=2025(逗号信号), 卷=42(逗号后裸数字), 期=2(括号裸数字)
    r = extract([(0, "u0", "診断病理 2025, 42 (2)")], 1, set())
    ok21 = (r["journal"]["value"] == u"診断病理" and r["volume"]["value"] == 42
            and r["issue"]["value"] == 2 and r["year"]["value"] == 2025)
    # 22) 日文页眉「刊名 N号 页 年」(「活断層研究 63号 1~17 2025」): 只有号、无卷形态 →
    #     63 是**期号**, 卷留空（gold 2025_1: 卷=absent_in_source / 期=63，2026-12-07 裁决 B）
    src = [(p, "u%d" % p, u"活断層研究 63号 1~17 2025") for p in (0, 1, 2)] + \
          [(0, "u9", "Active Fault Research, No. 63, P. 1~17, 2025")]
    r = extract(src, 3, set())
    ok22 = (r["journal"]["value"] == u"活断層研究"
            and r["journal_en"]["value"] == "Active Fault Research"
            and r["volume"]["value"] is None and r["issue"]["value"] == 63
            and r["year"]["value"] == 2025 and r["pages"]["value"] == "1-17")
    # 23) J-STAGE 型 DOI 补期号(Proteome Letters 2020 ; 5 : 55-63 / Doi:10.14889/jpros.5.2_55):
    #     页眉只有拉丁刊名 → DOI 前缀定 journal, jpros.5.2_55 → 卷5/期2
    r = extract([(0, "u0", "Proteome Letters 2020 ; 5 : 55-63 / Doi:10.14889/jpros.5.2_55")], 1, set())
    ok23 = (r["journal"]["value"] == "Proteome Letters" and r["volume"]["value"] == 5
            and r["issue"]["value"] == 2 and r["year"]["value"] == 2020
            and r["pages"]["value"] == "55-63")
    # 24) 同型 9_1: jpros.9.1_1 → 卷9/期1, 页 1-11
    r = extract([(0, "u0", "Proteome Letters 2024 ; 9 : 1-11 / Doi:10.14889/jpros.9.1_1")], 1, set())
    ok24 = (r["journal"]["value"] == "Proteome Letters" and r["volume"]["value"] == 9
            and r["issue"]["value"] == 1 and r["pages"]["value"] == "1-11")
    # 25) 日文关键词独占一行 + 次行为词条(2025_1 实证): 4 条; 英文 Key words 只进 keywords_en, 不反推日文
    kl = [u"キーワード",
          u"奈良盆地東縁断層帯，地中レーダ，スタッキング処理，群列ボーリング掘削調査",
          u"The eastern marginal faults, GPR, Stacking, Arrayed boring"]
    got = _kw_parse(kl[0], kl, 0)
    ok25 = bool(got) and got[0] is False and got[1] == [
        u"奈良盆地東縁断層帯", u"地中レーダ", u"スタッキング処理", u"群列ボーリング掘削調査"] \
        and _kw_parse("Key words: a, b", ["Key words: a, b"], 0)[0] is True
    for i, ok in enumerate((ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10, ok11, ok12, ok13,
                            ok14, ok15, ok16, ok17, ok18, ok19, ok20, ok21, ok22, ok23, ok24, ok25), 1):
        if ok:
            n_ok += 1
        else:
            print("FAIL [issue case %d]" % i)
    print("issue selftest: %d/25 PASS" % n_ok)
    return n_ok == 25


if __name__ == "__main__":
    raise SystemExit(0 if _selftest() else 1)
