# 日文文献 DOI→CSL 回填可行性探针 (Phase 0)

只读探针: 未写任何 `out/` 产物; 数据源 doi.org CSL content negotiation。

## 汇总

| 指标 | 值 |
|---|---:|
| targets | 123 |
| http_ok | 119 |
| http_fail | 4 |
| can_fill_missing | 99 |
| safe_fill_estimate | 71 |
| vol_checked | 57 |
| vol_match | 44 |
| vol_conflict | 13 |
| page_checked | 106 |
| page_match | 82 |
| page_conflict | 24 |
| year_checked | 109 |
| year_match | 92 |
| year_conflict | 17 |
| verified_any_known | 95 |
| unverifiable | 24 |
| suspect_wrong_doi | 32 |
| title_gate_strict_pass | 30 |
| title_gate_strict_reject | 55 |
| title_gate_loose_pass | 53 |
| title_gate_loose_reject | 66 |
| value_conflict | 14 |
| doi_p0_vs_any_differ | 23 |
| queried_from_page0 | 100 |
| queried_any_only | 23 |
| suspect_from_page0 | 18 |
| suspect_any_only | 14 |

## 明细(前 60)

| doc | DOI | HTTP | CSL 卷/期/页 | 本地卷/期 | 卷一致 | 刊名闸 | 冲突 |
|---|---|---|---|---|---|---|---|
| 00066_internalmedicine_56_21_56_8968-17 | 10.2169/internalmedicine.8968-17 | ok | 56/21/2925-2927 | 56/- | True | True | False |
| 00138_jjsai_23_3_23_404 | 10.1371/journal.pbio.0020424 | ok | 2/12/e424 | 3/- | False | False | True |
| 00150_circj_82_2_82_CJ-66-0148 | 10.1253/circj.CJ-66-0148 | ok | 82/2/299-301 | 82/- | True | False | False |
| 00185_circj_79_9_79_CJ-15-0811 | 10.1253/circj.CJ-15-0811 | ok | 79/9/1891-1892 | 79/- | True | False | False |
| 00211_jstroke_44_5_44_10993 | 10.3995/jstroke.10993 | ok | 44/5/518-523 | 44/- | True | False | False |
| 00212_jarc_5_1_5_2020-066 | 10.23922/jarc.2020-066 | ok | 5/1/46-51 | -/- | None | False | False |
| 00218_jjgs_54_5_54_2020.0020 | 10.5833/jjgs.2020.0020 | ok | 54/5/303-312 | -/- | None | True | False |
| 00464_geosocabst_2007_0_2007_0_18 | 10.1029/2005JB004075 | ok | 111/B11/- | -/- | None | None | False |
| 00473_transcom_E105.B_12_E105.B_2021EBP3193 | 10.1587/transcom.2021EBP3193 | ok | E105.B/12/1548-1558 | -/12 | None | False | False |
| 00495_ihj_62_5_62_21-106 | 10.1536/ihj.21-106 | ok | 62/5/980-987 | -/- | None | None | False |
| 00504_joh_59_5_59_17-0051-OA | 10.1539/joh.17-0051-OA | ok | 59/5/428-432 | 59/- | True | False | False |
| 00535_irdr_12_4_12_2023.01086 | 10.5582/irdr.2023.01086 | ok | 12/4/251-256 | -/- | None | False | False |
| 00536_let_57_0_57_1 | 10.1037/emo0000263 | ok | 17/4/628-639 | -/- | None | False | False |
| 00559_mycosci_58_4_58_MYC58297 | 10.1016/j.myc.2017.04.003 | ok | 58/4/297-301 | -/- | None | True | False |
| 00623_ihj_59_6_59_17-563 | 10.1536/ihj.17-563 | ok | 59/6/1480-1484 | -/- | None | None | False |
| 00794_jos_71_6_71_ess21435 | 10.5650/jos.ess21435 | ok | 71/6/915-925 | -/6 | None | True | False |
| 00841_bmfm_48_0_48_77 | 10.50897/bmfm48.0_77 | HTTP 404 | -/-/- | -/48 | None | None | None |
| 00874_ajbe_3_0_3_18 | 10.57443/ajbe.3.0_11 | ok | 3/-/- | 3/- | True | False | False |
| 01187_internalmedicine_49_10_49_10_941 | 10.2169/internalmedicine.49.3053 | ok | 49/10/941-943 | 49/- | True | False | False |
| 01205_asazoo_44_0_44_19 | 10.2305/IUCN.UK.2015-2.RLTS.T12419A21935287.en | ok | -/-/- | 44/- | None | False | False |
| 01271_jcersj2_124_5_124_15282 | 10.2109/jcersj2.15282 | ok | 124/5/515-522 | -/- | None | None | False |
| 01531_kona_38_0_38_2021010 | 10.14356/kona.2021010 | ok | 38/0/235-250 | -/38 | None | True | True |
| 01536_ihj_62_5_62_21-054 | 10.1536/ihj.21-054 | ok | 62/5/1145-1152 | -/- | None | None | False |
| 01556_transinf_E97.D_9_E97.D_2013LOP0013 | 10.1587/transinf.2013LOP0013 | ok | E97.D/9/2253-2261 | -/9 | None | False | False |
| 01558_jjsps_59_5_59_899 | 10.11164/jjsps.59.5_899 | ok | 59/-/899-904 | 5/- | False | False | True |
| 01565_geosocabst_2018_0_2018_357 | 10.1016/j.chemgeo.2018.05.045 | ok | 493/-/224-233 | -/- | None | None | False |
| 01574_ddt_18_1_18_2023.01102 | 10.5582/ddt.2023.01102 | ok | 18/1/10-15 | -/- | None | False | False |
| 01583_jssep_41_0_41_1 | 10.1787/9789264255425-en | ok | -/-/- | -/- | None | None | False |
| 01593_biophys_54_6_54_321 | 10.2142/biophys.54.321 | ok | 54/6/321-322 | -/6 | None | False | False |
| 01620_joh_61_1_61_121 | 10.1002/1348-9585.12033 | ok | 61/1/121-127 | 61/- | True | False | False |
| 01640_jpsa_54_1_54_0160012 | 10.2141/jpsa.0160012 | ok | 54/1/66-72 | -/1 | None | None | False |
| 01667_ipsjtcva_7_0_7_89 | 10.2197/ipsjtcva.7.89 | ok | 7/0/89-93 | 7/- | True | True | False |
| 01672_internalmedicine_64_18_64_5125-24 | 10.2169/internalmedicine.5125-24 | ok | 64/18/2815-2815 | 64/- | True | None | False |
| 01674_geosocabst_2011_0_2011_0_113 | 10.1029/2004TC001635 | ok | 24/5/- | -/- | None | None | False |
| 01677_citylife_21_0_21_100 | 10.1080/14767724.2018.1456322 | ok | 16/4/435-452 | -/- | None | None | False |
| 01721_ast_32_5_32_5_194 | 10.1250/ast.32.194 | ok | 32/5/194-200 | -/- | None | False | False |
| 01766_jat_31_1_31_ED248 | 10.5551/jat.ED248 | ok | 31/1/19-20 | 31/- | True | False | False |
| 01787_sst_6_2_6_97 | 10.3319/TAO.2016.09.14.01(EOF5 | HTTP 404 | -/-/- | 2/- | None | None | None |
| 01806_sjms_37_2_37_57 | 10.4103/0971-9784.197820 | ok | 20/1/14-21 | 37/- | False | False | True |
| 01813_rdj_2_0_2_102 | 10.50908/rdj.2.0_102 | ok | 2/-/102-112 | 2/- | True | True | False |
| 01823_jyio_53_1_53_3 | 10.3312/jyio.53.3 | ok | 53/1/3-23 | 53/- | True | False | False |
| 01827_jschn_33_0_33_33_106 | 10.20625/jschn.33_106 | ok | 33/-/106-113 | 33/- | True | True | False |
| 01855_transinf_E104.D_6_E104.D_2020EDL8129 | 10.1587/transinf.2020EDL8129 | ok | E104.D/6/897-900 | -/6 | None | False | False |
| 02097_yam_62_2_62_2019.06.002 | 10.33160/yam.2019.06.002 | ok | 62/2/182-190 | 6/- | False | True | True |
| 02118_bbb_74_7_74_100078 | 10.1271/bbb.100078 | ok | 74/7/1415-1420 | -/7 | None | None | False |
| 02133_nmc_54_1_54_oa2013-0201 | 10.2176/nmc.oa2013-0201 | ok | 54/1/72-78 | -/- | None | None | False |
| 02135_roee_3_0_3_1 | 10.50946/roee.3.0_1 | ok | 3/-/1-13 | 3/- | True | True | False |
| 02154_sola_8_0_8_2012-012 | 10.2151/sola.2012-012 | ok | 8/0/45-48 | 8/- | True | True | False |
| 02169_jshsme_23_0_23_1 | 10.14935/jsser.34.10_41 | ok | 34/-/41-44 | -/- | None | False | False |
| 02175_cpe_30_2_30_Er30119 | 10.1297/cpe.29.49 | ok | 29/2/49-53 | -/- | None | None | False |
| 02234_jjsps_57_7_57_1049 | 10.11164/jjsps.57.7_1049 | ok | 57/-/1049-1056 | 7/- | False | False | True |
| 02236_dmj_44_5_44_2025-028 | 10.4012/dmj.2025-028 | ok | 44/5/564-571 | -/- | None | True | False |
| 02240_jstroke_41_2_41_10626 | 10.3995/jstroke.10626 | ok | 41/2/79-84 | 41/- | True | False | False |
| 02242_jbr_28_1_28_29 | 10.17106/jbr.28.29 | ok | 28/1/29-37 | 28/- | True | False | False |
| 02243_bbb_71_7_71_70139 | 10.1271/bbb.70139 | ok | 71/7/1731-1734 | -/7 | None | None | False |
| 12_2_12_34 | 10.3151/jact.12.34 | ok | 12/2/34-45 | 12/- | True | True | False |
| 19_2_19_19-2_03 | 10.3390/su6041761 | ok | 6/4/1761-1775 | -/- | None | None | False |
| 2025_1 | 10.1109/AGERS.2018.8554095 | ok | -/-/1-4 | 63/- | None | False | False |
| 2_9_2_CR-20-0036 | 10.1253/circrep.CR-20-0036 | ok | 2/9/457-465 | 2/- | True | True | False |
| 40_10569 | 10.3995/jstroke.10569 | ok | 40/5/343-349 | 40/- | True | False | False |
