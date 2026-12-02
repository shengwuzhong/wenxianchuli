# 机构字段失败台账

- 生成：2026-12-02T10:40:44.637603
- 数据源：`D:\处理工具\2\multidoc-ocr-compare-main\out`
- 有信号的文档：**965**；信号总数：**1195**

| 信号 | 文档数 | 建议修法 |
| --- | --- | --- |
| `empty_with_authors` 有作者但机构为空 | 199 | 补机构区候选源（作者行括号、脚注） |
| `latin_duplicate` 纯拉丁条目（英文重复） | 270 | 与日文条目归一后去重，仅保留原文语种 |
| `author_leak` 条目含作者行/人名 | 74 | 剥离「人名（机构」前缀，只留机构 |
| `citation_leak` 条目像参考文献/邮箱 | 21 | 排除引用特征与 email |
| `address_noise` 含地址/邮编 | 44 | 截断到机构名为止 |
| `member_marker` 含会员标记/星标 | 53 | 剥离开头标记 |
| `unbalanced_paren` 括号不闭合（截断） | 141 | 补全或按「（」前截断 |
| `too_long` 条目过长（>90 字） | 45 | 按分号/顿号拆分 |
| `title_noise` 含职称/学位残片 | 53 | 剥离职称后缀 |
| `latin_only` 整篇只有拉丁机构 | 295 | 多为英文论文；确认后不处理 |

## 有作者但机构为空（empty_with_authors）

修法：补机构区候选源（作者行括号、脚注）

| 文档 | 证据 |
| --- | --- |
| `00002_networkpolymer1996_26_Supplement_26_229` |  |
| `00006_jasvet_33_1_33_17` |  |
| `00053_jjsai_17_5_17_553` |  |
| `00057_jjca1963_43_2_43_2_AP3` |  |
| `00067_shogakushodoshi_2024_34_2024_1` |  |
| `00074_jslis_71_1_71_18` |  |
| `00082_ktpps_2018_65_2018_26` |  |
| `00084_jsis_2010_611_2010_611_157` |  |
| `00094_shogakushodoshi_2010_20_2010_20_81` |  |
| `00101_kyotoms1969_40_1_40_1_221` |  |
| `00108_jie_97_7_97_171` |  |
| `00129_jshuppan_52_0_52_1` |  |
| `00184_jalps_49_1_49_59` |  |
| `00185_circj_79_9_79_CJ-15-0811` |  |
| `00199_jpsgaiyo_64.2.2_0_64.2.2_144_2` |  |

## 纯拉丁条目（英文重复）（latin_duplicate）

修法：与日文条目归一后去重，仅保留原文语种

| 文档 | 证据 |
| --- | --- |
| `00004_itetr_32.22_0_32.22_117` | : School of Systems Information Science, Future University-Hakodate / : Faculty of Enginee |
| `00011_jacc_51_0_51_0_133` | Kisarazu National College of Technology / Kyoto University |
| `00021_brte_24_1_24_7` | Department of Human Nutrition, Seitoku University Graduate School / Department of Human Nu |
| `00022_jietaikaiyoushi_33_0_33_38` | OMotoi OSHIMA / Satoshi TAKEYA, Yusuke JIN, Kiyofumi SUZUKI (National Institute of Advance |
| `00023_nisshoshi_113_2_113_235` | Department of Gastroenterology and Hepatology, Uonuma Institute of Community Medicine, Nii |
| `00046_nisshoshi_105_4_105_4_494` | Center for Health, Safety and Environmental Management, Shinshu University |
| `00048_jpsgaiyo_62.2.4_0_62.2.4_743_2` | Okayama University, Yūsuke Nanba, Kozo Okada / Grad. Sch. of Eng. Sci., Osaka Univ.; SPrin |
| `00087_jjske_15_4_15_TJSKE-D-16-00015` | Kyoto Institute of Technology, Matsugasaki, Sakyo-ku, Kyoto-shi / Lenovo (Japan) Ltd., Min |
| `00092_jsmemecjo_2007.4_0_2007.4_223` | Koichi KITAJIMA, Kansai University / Takaaki TOTTORI and Tsuneo YASUDA, Nihon Ref-lite ind |
| `00096_pacjpa_87_0_87_2A-089-PO` | Katariba Approved Specified Non-Profit Organization |
| `00099_japannctam_66_0_66_157` | Ren KADOWAKI, National Institute of Technology (KOSEN), Nagano College Yichao WANG, Kyushu |
| `00103_jslsm_42_1_42_jslsm-42_0005` | Kobe Century Memorial Hospital Dermatology and Cosmetic Dermtology |
| `00110_sicejl_56_4_56_243` | Tokyo Institute of Technology |
| `00125_jpsgaiyo_62.2.2_0_62.2.2_176_1` | Michikazu Kobayashi / Hideki Ishihara |
| `00134_jiep_21_2_21_130` | Department of Systems Innovation Engineering, Faculty of Science and Engineering, Iwate Un |

## 条目含作者行/人名（author_leak）

修法：剥离「人名（机构」前缀，只留机构

| 文档 | 证据 |
| --- | --- |
| `00124_jsmermd_2016_0_2016_2A2-03a5` | 正 堀 琢磨 (滋賀県立大) ○正 西岡 靖貴 (滋賀県立大 / 正 安田 寿彦 (滋賀県立大) 正 山野 光裕 (滋賀県立大 |
| `00166_jtsjs_130_0_130_247` | 住田勝（大阪教育大学 |
| `00191_jasj_57_7_57_KJ00001457723` | 栗栖清浩 (TOA (株 |
| `00470_isvsjapan_11_0_11_85` | 松 原 崇\n(大阪大学) / 佐 藤 貴 宣\n(大阪大学) |
| `00477_grass_64_3_64_201` | 酪農学園大学（069-8501 北海道江別市文京台緑町 582-1 |
| `00518_jjace_34_0_34_34-03` | 横浜国立大学 (Yokohama National University) |
| `00526_jjrs_9_2_9_09020093` | 山形大学医学部内科学第一（循環・呼吸・腎臟内科学） |
| `00539_cookeryscience1995_38_3_38_221` | 畿央大学 (Kio University) |
| `00560_jspehss_70_0_70_178_2` | ★ 井村 祥子 (首都大学東京大学院) 飯野 要一 (東京大学大学院) 小池 関也 (筑波大学大学院体育系 / ★ 山田 浩貴 (広島大学大学院総合科学研究科) 進矢 正宏 (広島 |
| `00568_taiikushi_30_0_30_1` | 埼玉県体育協会（兼東洋大学大学院） Saitama Sports Association (& Graduate School of Literary, Toyo Universi |
| `00569_pjsai_JSAI03_0_JSAI03_0_115` | 株）日立製作所（*1）中央研究所 *2 ビジネスソリューション事業部 *3 流通システム事業部）Hitachi, Ltd. (Central Research Labs. / Bu |
| `00578_biophys_50_supplement2_50_KJ00006866711` | 代表: 梅原 千慶 (科学技術振興機構), 長神 風二 (東北大学 |
| `00589_jsyap_13_0_13_KJ00001994344` | 聖德大学人文学部（Faculty of Humanities, Seitoku University） |
| `00826_jsaeronbun_45_6_45_20144785` | 鳥取大学(680-8552 鳥取市湖山町南 4-101) / によるモデル計算（以下，簡易計算と記載）で簡便に予測していることに起因している。 |
| `00842_jerassb_49_0_49_KJ00009987105` | 開会の言葉（全体司会：広島大学・木村博一 / 趣旨説明・プログラム紹介（兵庫教育大学・原田智仁 |

## 条目像参考文献/邮箱（citation_leak）

修法：排除引用特征与 email

| 文档 | 证据 |
| --- | --- |
| `00092_jsmemecjo_2007.4_0_2007.4_223` | 〔No.07-1〕 日本機械学会 2007年度年次大会講演論文集 (4) 〔2007-9.9~12,吹田市〕 Electro-abrasive Polishing by utili |
| `00149_jsmemecjo_V.01.1_0_V.01.1_79` | 〔No.01-1〕 日本機械学会 2001 年度年次大会講演論文集 (V) 〔2001-8.27~30,福井市〕 600℃ (1h)、1800℃ (1h) という条件下のもとで樹脂 |
| `00162_epstemindsci_3_1_3_5` | 鹿児島大学教授 Email: siba@leh.kagoshima-u.ac.jp |
| `00479_kobunshi1952_50_9_50_9_643` | 京都大学名誉教授，(株)関西新技術研究所（600-8813 京都市下京区京都リサーチパーク）・副社長，工学博士. 1957 年京都大学大学院修士課程修了．専門分野は分子工学を基盤に |
| `00567_jsmemecjo_2009.5_0_2009.5_159` | 〔No.09-1〕 日本機械学会 2009年度年次大会講演論文集 (5) 〔2009-9.13~16,盛岡市〕 ○ 佐藤 正和 (日大), 佐藤弘輝 (日大), 田村啓輔 (日大) |
| `00817_shigentosozai_118_3-4_118_3-4_191` | 東ソー(株) 南陽技術センタープロセス開発室山口大学　理工学研究科博士後期課程　物質工学専攻2. 東ソー(株) 南陽技術センター プロセス開発室3. 山口大学教授　工学部機能材料工 |
| `00891_johokanri_54_12_54_12_788` | 東北大学附属図書館総務課 (〒980-8576 宮城県仙台市青葉区川内27-1) Tel: 022-795-5907 E-mail: myone@bureau.tohoku.ac. |
| `01171_butsuri_68_5_68_KJ00008685941` | 応募締切 2013年10月～3月開催の国際学会：2013年7月15日(月)，2014年4月～9月開催の国際学会：2014年1月15日(水 |
| `01192_jsmemecjo_2009.4_0_2009.4_147` | 〔No.09-1〕 日本機械学会 2009 年度年次大会講演論文集 (4) 〔2009-9.13~16,盛岡市〕 ン試験片，ディスク試験片ともに約0.02μmとした。 |
| `01201_sabo_76_4_76_3` | エイト日本技術開発 Member, Eight-Japan Engineering Consultants Inc. (tanehira-ka@ej-hds.co.jp) *2 国 |
| `01252_tjsai_36_5_36_36-5_AG21-F` | 冨永 善視 株式会社エルブズ, 大阪大学Yoshimi Tominaga Elvez, Inc., Osaka Universityyoshimi.tominaga@elvez.c |
| `01744_yuseijin_26_1_26_25` | 名古屋大学理学研究科sugiura.keisuke@a.mbox.nagoya-u.ac.jp |
| `01779_jssdr_17_1_17_33` | 。そのため、CFDは補助犬ではないものの、補助犬の育成基盤があるからこそ被害を受けた子どもの支援が可能になっているといえる。日本の児童虐待の相談対応件数は過去32年にわたり増加の一 |
| `01820_jsswc_11_2_11_53` | 国立病院機構北海道がんセンター形成外科　**国立病院機構北海道がんセンター乳腺外科　***北海道大学医学部形成外科2019 年 6 月 19 日受領 |
| `02123_keidaironshu_66_2_66_247` | 本書を私が知ったのは, 中村秀明 ｢企業を目覚めさせる｣ (毎日新聞2014年10月8日｢水説｣) がこの本を好意的に紹介していたことからであった｡ もっとも, 私がここで好意的と |

## 含地址/邮编（address_noise）

修法：截断到机构名为止

| 文档 | 证据 |
| --- | --- |
| `00026_ieejpes_132_4_132_4_309` | 早稲田大学 大学院 先進理工学研究科 電気・情報生命専攻〒 169-8555 東京都新宿区大久保 3-4-1 63-6-6BGraduate School of Advanced  |
| `00028_itetr_35.10_0_35.10_43` | NHK 放送技術研究所 ㊞157-8510 東京都世田谷区砧1-10-11 |
| `00460_itetr_34.11_0_34.11_39` | 近畿大学生物理工学部 〒649-6493 和歌山県紀の川市西三谷 930 |
| `00477_grass_64_3_64_201` | 酪農学園大学（069-8501 北海道江別市文京台緑町 582-1 |
| `00584_kikaic1979_71_712_71_712_3486` | 岡山県立大学大学院情報系工学研究科(719-1197 総社市窪木 111). |
| `00826_jsaeronbun_45_6_45_20144785` | 鳥取大学(680-8552 鳥取市湖山町南 4-101) |
| `00844_grass_48_2_48_KJ00001917649` | 3) 平成14年度から農学会の事務を日本学会事務センターに委託すること，それに伴い事務所を東大農学部から日本学会事務センター（東京都文京区本駒込5-16-9, tel. 03-58 |
| `00861_jcombsj_44_129_44_44.129_171` | 豊橋技術科学大学工学部 〒441-8580 豊橋市天伯町雲雀ヶ丘1-1 / 豊橋技術科学大学大学院 〒441-8580 豊橋市天伯町雲雀ヶ丘1-1 Toyohashi Univer |
| `00875_jjars_46_11_46_46110940` | 元879-5593 大分県由布市挾間町医大ヶ丘1—1大分大学医学部附属病院呼吸器内科（総合内科学第 ）（受付日平成20年3月17日） |
| `01274_jsaeronbun_56_5_56_20254606` | 神奈川大学大学院(221-8686 神奈川県横浜市神奈川区六角橋 3-27-1) / 神奈川大学(221-8686 神奈川県横浜市神奈川区六角橋 3-27-1) |
| `01307_jsaeronbun_42_6_42_6_1275` | 2) (株)豊田中央研究所 (480-1192 愛知県長久手町長湫) / (独)理化学研究所 (463-0003 名古屋市守山区下志段味) |
| `01316_koron_70_12_70_2013-0057` | 福岡大学工学部 (〠 814–0180 福岡市城南区七隈 8–19–1) / (株) 東ソー分析センター (〠 510–8540 四日市市霞 1–8) |
| `01320_jsaeronbun_52_2_52_20214207` | 芝浦工業大学(337-8570 埼玉県さいたま市見沼区深作307) |
| `01513_rika_22_4_22_4_433` | 大分県立病院 リハビリテーション科：大分県大分市ぶにょう476 TEL 097-546-7227 |
| `01526_jar_24_3_24_3_201` | 独立行政法人産業技術総合研究所環境管理技術研究部門 (〒 305-8569 つくば市小野川 16-1) / 北海道大学大学院工学研究科 (〒 060-8628 札幌市北区北 13  |

## 含会员标记/星标（member_marker）

修法：剥离开头标记

| 文档 | 证据 |
| --- | --- |
| `00014_jsswc_3_1_3_1_24` | 黒部市民病院形成外科　** 金沢医科大学形成外科2011 年 9 月 8 日受領2011 年 10 月 28 日掲載決定 |
| `00034_pscjspe_2007S_0_2007S_0_187` | オークマ株式会社 ○松下哲也 |
| `00043_geosocabst_2005_0_2005_222_2` | 立命館高校 **京都地学教育研究会 |
| `00087_jjske_15_4_15_TJSKE-D-16-00015` | 京都工芸繊維大学, ** レノボジャパン, *** 京都女子大学 |
| `00141_jsmemecj_2017_0_2017_S1110204` | ○学 齊藤 正利 |
| `00161_itetr_41.40_0_41.40_39` | † 九州大学大学院システム情報科学府 / ‡ 九州大学大学院システム情報科学研究院 |
| `00464_geosocabst_2007_0_2007_0_18` | 産総研・**静岡大・***海洋研究開発機構 |
| `00498_jasmin_2010s_0_2010s_0_49` | † 株式会社フルハウス |
| `00545_lsj1973_29_Supplement_29_Supplement_141` | 中尾佑介 ○津田紀生 山田 諒 (愛知工業大学 |
| `00569_pjsai_JSAI03_0_JSAI03_0_115` | 株）日立製作所（*1）中央研究所 *2 ビジネスソリューション事業部 *3 流通システム事業部）Hitachi, Ltd. (Central Research Labs. / Bu |
| `00581_itetr_27.8_0_27.8_35` | † 東京大学大学院 新領域創成科学研究科 |
| `00624_jjasas1989_2008_20_2008_20_190` | おおいしたかし●神戸市外国語大学 南アジア近現代史 |
| `01220_pscjspe_2022S_0_2022S_276` | 大阪大学 ○片岡将磨, 水谷康弘, 上野原努, 高谷裕浩 |
| `01226_pscjspe_2025S_0_2025S_255` | 千葉大学大学院 ○畑佐和香, 比田井洋史, 伊東翔 |
| `01228_jcskanto_19_0_19_64` | 石王 俊成*・今井 勝 (明治大学・農学部 |

## 括号不闭合（截断）（unbalanced_paren）

修法：补全或按「（」前截断

| 文档 | 证据 |
| --- | --- |
| `00005_jjsrt_46_4_46_400` | 1）国土防災技術株式会社 |
| `00023_nisshoshi_113_2_113_235` | 新潟大学地域医療教育センター・魚沼基幹病院消化器内科 2) 新潟大学大学院医歯学総合研究科消化器内科学 |
| `00069_jvs1990_26_Supplement1_26_Supplement1_359` | 東京工業大学)，木倉 宏成，有富 正憲 |
| `00106_ajhs_6_0_6_59` | 1）琉球大学大学院教育学研究科 |
| `00124_jsmermd_2016_0_2016_2A2-03a5` | 正 堀 琢磨 (滋賀県立大) ○正 西岡 靖貴 (滋賀県立大 / 正 安田 寿彦 (滋賀県立大) 正 山野 光裕 (滋賀県立大 |
| `00134_jiep_21_2_21_130` | 岩手大学理工学部システム創成工学科（ / KOA 株式会社技術イニシアティブ技創りセンター（ |
| `00166_jtsjs_130_0_130_247` | 住田勝（大阪教育大学 |
| `00173_jjscc_58_2_58_87` | 社会医療法人中央会尼崎中央病院検査部1), 同 病理診断科2 |
| `00183_pscjspe_2025S_0_2025S_15` | 地独) 東京都立産業技術研究センター ○鈴木悠矢 西川康博 |
| `00191_jasj_57_7_57_KJ00001457723` | 栗栖清浩 (TOA (株 |
| `00234_hirosakiigaku_62_1_62_72` | 1） 弘前大学大学院医学研究科社会医学講座2） 弘前大学大学院保健学研究科別刷請求先：西野加代子平成22年12月21日受付平成23年1 月5日受理弘前医学 62:72-79 |
| `00237_tigg_33_193_33_2107.2J` | 名古屋大学糖鎖生命コア研究所（iGCORE |
| `00469_jsceja_65_3_65_3_718` | 財団法人首都高速道路技術センター 企画部（ / 株式会社オリエンタルコンサルタンツ 国土基盤事業部（ |
| `00474_gsj_44_0_44_11` | 北脇裕士・江森健太郎・久永美生・山本正博・岡野誠(中央宝石研究所 |
| `00477_grass_64_3_64_201` | 酪農学園大学（069-8501 北海道江別市文京台緑町 582-1 |

## 条目过长（>90 字）（too_long）

修法：按分号/顿号拆分

| 文档 | 证据 |
| --- | --- |
| `00026_ieejpes_132_4_132_4_309` | 早稲田大学 大学院 先進理工学研究科 電気・情報生命専攻〒 169-8555 東京都新宿区大久保 3-4-1 63-6-6BGraduate School of Advanced  |
| `00048_jpsgaiyo_62.2.4_0_62.2.4_743_2` | 今回の発表では図1のようなサテライトピークと肩構造ができる機構について考え、多様な物性を示すウランの 5f 電子状態について図2の価電子帯スペクトルと実験データとの比較によって議論 |
| `00151_jpsgaiyo_57.1.4_0_57.1.4_887_3` | それで、非常に弱いと考えられる自発分極の測定(本当に強誘電体か) 及び、まだ測定していないフォノン伝播方向b—軸のブリルアン散乱の結果とも合わせて、この結晶の構造相転移の機構を考察 |
| `00223_aija_70_596_70_KJ00004390318` | Graduate Student, Dept. of Architecture and Architectural Engineering, Graduate School of  |
| `00461_jssst_35_4_35_44` | Akito Monden, 岡山大学大学院自然科学研究科, Grad-uate School of Natural Science and Technology,Okayama U |
| `00568_taiikushi_30_0_30_1` | 埼玉県体育協会（兼東洋大学大学院） Saitama Sports Association (& Graduate School of Literary, Toyo Universi |
| `00569_pjsai_JSAI03_0_JSAI03_0_115` | 株）日立製作所（*1）中央研究所 *2 ビジネスソリューション事業部 *3 流通システム事業部）Hitachi, Ltd. (Central Research Labs. / Bu |
| `00844_grass_48_2_48_KJ00001917649` | 3) 平成14年度から農学会の事務を日本学会事務センターに委託すること，それに伴い事務所を東大農学部から日本学会事務センター（東京都文京区本駒込5-16-9, tel. 03-58 |
| `00861_jcombsj_44_129_44_44.129_171` | 豊橋技術科学大学大学院 〒441-8580 豊橋市天伯町雲雀ヶ丘1-1 Toyohashi University of Technology, 1-1 Hibarigaoka, T |
| `00885_jsmebio_2002.14_0_2002.14_237` | 血管新生によって成長した腫瘍に対する治療法の一つとして化学療法が挙げられる。しかし、化学療法における抗癌剤は薬効量と副作用量とが近接しているため、満足いく治療法としては一般的に認知 |
| `01240_jjrmc_51_8-9_51_555` | 広島大学大学院医歯薬保健学研究院／ 734.8553 広島県広島市南区霞1 丁目2 番 3号Hiroshima University Institute of Biomedical |
| `01261_lifology_43_0_43_1` | (1) 慶應義塾大学大学院社会学研究科 後期博士課程 Graduate School of Human Relations, Keio University, Ph.D. Cand |
| `01634_pacjpa_71_0_71_3EV029` | 1中央大学理工学研究所・2駒澤大学文学部・3University of Wollongong・4東京女子医科大学・5日本学術振興会・6淑徳大学社会福祉学部・7中央大学文学部・8科学 |
| `01665_jsms_58_1_58_1_76` | 神戸大学大学院自然科学研究科博士後期課程　〒657-8501 神戸市灘区六甲台町，Graduate School of Sci. and Tech., Kobe Univ., Na |
| `01715_jspehssconf_71_0_71_278` | 研究方法は、某県内20校875名の高校野球部員を対象とし質問紙調査を実施した。分析方法は、監督のコンピテンシー尺度の因子得点を群分けし、自己調整学習能力の因子ごとにその変容を一元配 |

## 含职称/学位残片（title_noise）

修法：剥离职称后缀

| 文档 | 证据 |
| --- | --- |
| `00032_kakyoshi_49_10_49_KJ00003522507` | 大阪府教育センター科学教育部 主任研究員工学修士。 / 美原町立さつき野小学校 教頭 農学修士。 |
| `00088_kazekosymp_19_0_19_0_247` | 神奈川大学工学部建築学科 教授 |
| `00174_jjps1957_46_2_46_2_185` | 岩手医科大学大学院歯学研究科歯科補綴学専攻（指導：田中久敏教授） |
| `00209_marketing_36_2_36_2016.041` | 流通科学大学 商学部 教授 |
| `00223_aija_70_596_70_KJ00004390318` | Graduate Student, Dept. of Architecture and Architectural Engineering, Graduate School of  |
| `00469_jsceja_65_3_65_3_718` | 東京都立大学名誉教授，財団法人国土技術研究センター（ / 東京都立大学名誉教授，財団法人国土技術研究センター |
| `00578_biophys_50_supplement2_50_KJ00006866711` | クリエイティブ・コモンズ・ジャパン 理事/国際大学 GLOCOM 主任研究員・講師 |
| `00582_ieiej_43_8_43_503` | 和歌山工業高等専門学校電気情報工学科教授 |
| `00607_amjspp_20_0_20_132` | 日本学術振興会特別研究員・岡山大学 |
| `00612_aijjse_68B_0_68B_207` | 武葳野大学大学院工学研究科 准教授 / 岐阜工業高等專門学校 建築学科 教授 |
| `00809_materia1994_41_10_41_10_668` | 京都大学助教授; 大学院工学研究科機械工学専攻 |
| `00856_jscejhe_71_4_71_164` | 九州大学大学院助教 農学研究院付属水産研究所 / 東京理科大学助教 理工学部土木工学科 |
| `01202_aija_75_657_75_657_2537` | 金沢大学理工研究域環境デザイン学系 助教 |
| `01206_jjabcs_18_3_18_3_238` | 放射線医学総合研究所名誉研究員 |
| `01233_worksrev_4_3_4_1` | 德永 英子 リクルートワークス研究所・研究員 |

## 整篇只有拉丁机构（latin_only）

修法：多为英文论文；确认后不处理

| 文档 | 证据 |
| --- | --- |
| `00009_use_25_0_25_KJ00005807509` | © Hiroto Yamazaki, Osamu Matsuda and Oliver B. Wright (Graduate School of Engineering, Hok |
| `00025_jaee2001_8_4_8_4_16` | Master student, Dept. of Urban Management, Kyoto University, Kyoto, Japan / student, Dept. |
| `00038_tjem_208_3_208_3_261` | Department of Gastroenterology, Affiliated Ruijin Hospital of Shanghai Second Medical Univ |
| `00052_jsmeiip_2001_0_2001_169` | Yusuke TAKAHASHI, Takashi NAKAZAWA, (Graduate Course of Tokyo Institute of Technology / Hi |
| `00054_analsci_20_3_20_3_575` | Department of Chemistry, Faculty of Integrated Arts and Sciences, The University of Tokush |
| `00066_internalmedicine_56_21_56_8968-17` | Department of Neurology, Nara City Hospital, Japan / Department of Infectious Disease, Nar |
| `00068_bpb_43_10_43_b20-00050` | China-Japan Union Hospital of Jilin University; 126 Sendai Street, Changchun, Jilin 130033 |
| `00075_jpsgaiyo_69.2.1_0_69.2.1_24_3` | Niigata University |
| `00083_jjshs1_81_1_81_1_67` | Faculty of Agriculture, Kyushu University, Fukuoka 812-8581, Japan |
| `00091_cpb_68_11_68_c20-00540` | Faculty of Pharmacy, Kindai University; 3–4–1 Kowakae, Higashi-Osaka, Osaka 577–8502, Japa |
| `00093_analsci_31_10_31_1027` | School of Chemistry and Chemical Engineering, Southeast University, Nanjing 211189, P. R.  |
| `00102_jes_13_3_13_3_93` | Equine Research Institute, Japan Racing Association |
| `00107_jiebiomassronbun_3_0_3_68` | ○Hiroto SASAKI, Yusuke EDASHIGE (Ehime Univ.) Toshiaki HANAOKA, Kinya SAKANISHI (BTRC, AIS |
| `00120_scs_38_5_38_5_323` | Department of Neurosurgery, National Hospital Organization, Himeji Medical Center, Himeji, |
| `00128_jsmermd_2017_0_2017_1P1-C07` | Takatoshi KINJO and Takeshi AOKI (Chiba institute of technology |
