# -*- coding: utf-8 -*-
"""单渠道/1:3 对照查看器、轻量 Markdown/TeX 渲染与 metadata 面板。

不读取或改写 OCR 数据；pipeline.py 保留同名 re-export。
"""
import os, re, io, json, html, hashlib
import qc   # 公共判据(正文/机构三源)唯一实现处, 2026-11-17 收敛; 实体清单直接复用
from pipeline_io import _cin, _fold_sym, _gdice, _iou
def _looks_like_author_line(s):
    """旧产物的展示兜底: title_en 是否其实是英文作者行。

    判据与抽取层共用 metapy.common.looks_like_author_line(不另造一份, 否则两处标准会漂移)。
    延迟导入: metapy 包在 import 期会拉 pipeline/unify, 与 viewer 存在循环, 运行时再导即可。
    """
    try:
        from metapy.common import looks_like_author_line as _f
        return bool(_f(s))
    except Exception:
        return False

NS = {"Section-header":"sec","Text":"txt","Footnote":"ftn","Picture":"pic","Caption":"cap",
      "Page-header":"hd","Page-footer":"ft","Page-number":"pn","Table":"tbl","Formula":"fm"}


_TEX_SYM = {"cdot":"·","times":"×","div":"÷","Sigma":"Σ","sigma":"σ","lambda":"λ","Lambda":"Λ",
 "alpha":"α","beta":"β","gamma":"γ","delta":"δ","Delta":"Δ","theta":"θ","Theta":"Θ","rho":"ρ",
 "mu":"μ","pi":"π","omega":"ω","Omega":"Ω","phi":"φ","Phi":"Φ","chi":"χ","eta":"η","epsilon":"ε",
 "leq":"≤","geq":"≥","neq":"≠","approx":"≈","sim":"~","simeq":"≃","infty":"∞","partial":"∂","nabla":"∇",
 "subseteq":"⊆","subset":"⊂","supset":"⊃","supseteq":"⊇","in":"∈","ni":"∋","cup":"∪","cap":"∩",
 "pm":"±","mp":"∓","rightarrow":"→","leftarrow":"←","Rightarrow":"⇒","to":"→","mapsto":"↦",
 "circ":"∘","bullet":"•","ldots":"…","cdots":"⋯","quad":" ","qquad":" ","propto":"∝",
 "sum":"∑","prod":"∏","int":"∫","oint":"∮","sqrt":"√","sqsubseteq":"⊑","%":"%","#":"#"}
_TEX_ONE = re.compile(r"\\(mathrm|mathbf|mathit|mathsf|boldsymbol|operatorname|mathop|mathcal|mathfrak|hat|widehat|rm|bf|it|text)\s*(\{(?:[^{}]|\{[^{}]*\})*\})")
_TEX_FRAC = re.compile(r"\\[dt]?frac\s*(\{(?:[^{}]|\{[^{}]*\})*\})\s*(\{(?:[^{}]|\{[^{}]*\})*\})")
_TEX_BIG = re.compile(r"\\(?:left|right|big|Big|bigg|Bigg)\b\s*([()\[\]|.,])?")

def _tex_conv(x, _depth=0):
    r"""常见行内 LaTeX -> HTML: \mathrm{}等取内容(支持一层嵌套如 \mathrm{H_{2}O})、\frac→上下排、
    _{}/^_ → sub/sup、希腊字母/关系符。不追求完整 TeX 语法; 无法识别的命令保留原样。"""
    if _depth > 6:
        return x
    x = _TEX_BIG.sub(lambda m: m.group(1) or "", x)
    x = _TEX_ONE.sub(lambda m: _tex_conv(m.group(2)[1:-1], _depth + 1), x)
    x = _TEX_FRAC.sub(lambda m: '<i class="fr"><sup>%s</sup>&frasl;<sub>%s</sub></i>'
                      % (_tex_conv(m.group(1)[1:-1], _depth + 1), _tex_conv(m.group(2)[1:-1], _depth + 1)), x)
    # "M g S O _ { 4 }" 式逐字母空格压缩(连续 3+ 个单字母/数字才收, 降低误伤英文概率)
    x = re.sub(r"\b(?:[A-Za-z0-9] ){2,}[A-Za-z0-9]\b", lambda m: m.group(0).replace(" ", ""), x)
    x = re.sub(r"(?<=[\w\)\}\]])[ \t]*_[ \t]*\{[ \t]*([^{}]*?)[ \t]*\}", r"<sub>\1</sub>", x)
    x = re.sub(r"(?<=[A-Za-z])[ \t]*_[ \t]*([0-9])(?![0-9])", r"<sub>\1</sub>", x)
    x = re.sub(r"(?<=[\w\)\}\]])[ \t]*\^\s*\{[ \t]*([^{}]*?)[ \t]*\}", r"<sup>\1</sup>", x)
    x = re.sub(r"(?<=[\w\)\}\]])\^\s*([A-Za-z0-9+-])(?![A-Za-z0-9])", r"<sup>\1</sup>", x)
    x = re.sub(r"\\([A-Za-z]+|%|#)", lambda m: _TEX_SYM.get(m.group(1), m.group(0)), x)
    return re.sub(r"\\[,;! ]", " ", x)

def texlite(s):
    r"""查看器展示层的轻量公式渲染: $...$/\(...\) 定界式先取出转换, 再对全文残留命令
    (如 MinerU 无 $$ 定界、直接混排的 \mathrm{...})转换。data/merged 中的原始文本不变。
    无公式特征时原样返回。"""
    if not s or not any(ch in s for ch in "$\\_^"):
        return s
    s = re.sub(r"\\\((.+?)\\\)", lambda m: _tex_conv(m.group(1)), s)
    s = re.sub(r"\$([^$\n]+?)\$", lambda m: _tex_conv(m.group(1)), s)
    return _tex_conv(s)


_TEX_TAG = re.compile(r"&lt;(/?)(i|sup|sub)( class=\"fr\")?&gt;")
_TEX_FRASL = re.compile(r"&amp;frasl;")


def _texesc(s):
    """metadata 带展示层消毒: texlite 轻量公式 → HTML 转义 → 放行 texlite 生成的白名单标签
    (i.fr/sup/sub/&frasl;)。与 md2html 正文块同一转换口径(cspan 句/文献题名/摘要此前只转义
    不渲染, 公式残留 LaTeX 源码); 未识别命令保留原样, 无公式特征时等价纯转义。"""
    if not s:
        return ""
    h = html.escape(texlite(s), quote=False)
    h = _TEX_TAG.sub(lambda m: "<%s%s%s>" % (m.group(1), m.group(2), m.group(3) or ""), h)
    return _TEX_FRASL.sub("&frasl;", h)


def md2html(md):
    def esc(s): return html.escape(s, quote=False)
    out, in_code, tbl = [], False, []
    def flush():
        nonlocal tbl
        if tbl:
            rows = [r for r in tbl if not re.match(r"^\s*\|?[\s:-]+\|", r)]
            if rows:
                t = ["<table>"]
                for i, r in enumerate(rows):
                    cells = [c.strip() for c in r.strip().strip("|").split("|")]
                    tag = "th" if i == 0 else "td"
                    t.append("<tr>" + "".join("<%s>%s</%s>" % (tag, esc(c), tag) for c in cells) + "</tr>")
                t.append("</table>"); out.append("".join(t))
            tbl = []
    for ln in md.splitlines():
        if ln.strip().startswith("```"):
            in_code = not in_code; out.append("<pre>" if in_code else "</pre>"); continue
        if in_code: out.append(esc(ln) + "\n"); continue
        if ln.strip().startswith("|") and "|" in ln.strip()[1:]: tbl.append(ln); continue
        flush()
        s = ln.rstrip()
        if not s.strip(): continue
        m = re.match(r"^(#{1,6})\s+(.*)", s)
        if m: out.append("<h%d>%s</h%d>" % (len(m.group(1)), esc(m.group(2)), len(m.group(1)))); continue
        if re.match(r"^---+\s*$", s): out.append("<hr/>"); continue
        m = re.match(r"^!\[(.*?)\]\((.*?)\)", s.strip())
        if m: out.append('<div class="fig">[图: %s]</div>' % esc(m.group(1))); continue
        s2 = re.sub(r"^\s*[-*]\s+", "", esc(s))
        s2 = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s2)
        out.append("<p>" + texlite(s2) + "</p>")
    flush()
    return "\n".join(out).replace("\ufffd", '<span class="bad">�</span>')

VIEWER_TMPL = u"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>@@TITLE@@</title>
<style>
body{font-family:"Microsoft YaHei",sans-serif;margin:0;background:#f4f5f7;color:#222}
header{position:sticky;top:0;background:#1f2937;color:#fff;padding:10px 18px;z-index:9}
header b{font-size:15px}nav{display:inline-block;margin-left:16px}
nav a{color:#9ca3af;margin:0 4px;text-decoration:none;font-size:14px}nav a:hover{color:#fff}
.back{color:#fbbf24;margin-right:12px;text-decoration:none}
.wrap{max-width:1560px;margin:0 auto;padding:14px}
section{margin:20px 0}h2{font-size:15px;color:#374151;border-left:4px solid #2563eb;padding-left:8px}
.stat{color:#6b7280;font-weight:normal;font-size:12px;margin-left:10px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.pane{background:#fff;border:1px solid #e5e7eb;border-radius:8px;overflow:hidden}
.ptitle{background:#eef2ff;color:#3730a3;font-size:12px;padding:5px 10px;border-bottom:1px solid #e5e7eb}
.imgw{position:relative}
.imgw img{width:100%;display:block}
.imgw svg{position:absolute;left:0;top:0;width:100%;height:100%}
.r{fill-opacity:.14;stroke-width:2.4;stroke-opacity:.9;cursor:pointer;vector-effect:non-scaling-stroke}
.r.txt{fill:#6b7280;stroke:#6b7280}.r.sec{fill:#2563eb;stroke:#2563eb}
.r.ftn{fill:#d97706;stroke:#d97706}.r.pic{fill:#7c3aed;stroke:#7c3aed}
.r.cap{fill:#0891b2;stroke:#0891b2}.r.hd,.r.ft,.r.pn{fill:none;stroke:#dc2626;stroke-dasharray:5 3}
.r.tbl{fill:#059669;stroke:#059669}.r.fm{fill:#db2777;stroke:#db2777}
.r.on{fill-opacity:.38;stroke-opacity:1;stroke-width:3.2}
.txt{padding:8px 10px;max-height:980px;overflow:auto;font-size:14px;line-height:1.8}
.blk table{border-collapse:collapse;margin:4px 0;font-size:12px}.blk td,.blk th{border:1px solid #d1d5db;padding:2px 6px}
.blk{border-left:4px solid #e5e7eb;padding:4px 8px;margin:4px 0;border-radius:0 6px 6px 0;cursor:pointer;background:#fafafa}
.blk .tag{display:inline-block;font-size:10px;color:#9ca3af;border:1px solid #e5e7eb;border-radius:4px;padding:0 5px;margin-right:6px;background:#fff}
.blk.on{background:#fef9c3;box-shadow:0 0 0 2px #f59e0b inset}
.blk.emp{background:#fef2f2;border-left-color:#dc2626}
.bad{background:#fee2e2;color:#dc2626;padding:0 3px;border-radius:3px;font-weight:bold}
a.bad,a.empf{cursor:pointer;text-decoration:none}
.empf{background:#f3e8ff;color:#7c3aed;padding:0 5px;border-radius:3px;font-weight:bold;font-size:12px}
i.fr{font-style:normal;white-space:nowrap}
.tcap{font-size:12px;color:#374151;padding:3px 0 5px;font-weight:bold}
.pfig img{max-width:100%;border:1px solid #e5e7eb;border-radius:4px;display:block}
svg.picr{width:100%;height:auto;display:block;border:1px solid #e5e7eb;border-radius:4px;background:#fff}
.r.emp{stroke:#dc2626;stroke-dasharray:4 3}
.lg{display:inline-block;margin-left:14px;font-size:12px}.lg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 3px;vertical-align:-1px}
.fullmd{padding:14px 18px;font-size:14px;line-height:1.9;max-width:1100px;margin:0 auto;background:#fff;min-height:600px}
</style></head><body>
<header><a class="back" href="index.html">‹ 对照总览</a><b>@@TITLE@@</b><nav>跳页：@@NAV@@</nav>
<span class="lg"><i style="background:#2563eb"></i>标题 <i style="background:#6b7280"></i>正文 <i style="background:#d97706"></i>脚注 <i style="background:#7c3aed"></i>图片 <i style="background:#0891b2"></i>图注 <i style="background:#059669"></i>表格 <i style="background:#fff;border:1px dashed #dc2626"></i>页眉页脚页码 <i style="background:#fee2e2;border:1px solid #dc2626"></i>空块</span>
</header>
@@BODY@@
<script>
var META=@@DATA@@, pinned=null;
function act(id,on){var e=document.querySelectorAll('[data-b="'+id+'"]');for(var k=0;k<e.length;k++){if(on)e[k].classList.add('on');else e[k].classList.remove('on');}}
function stat(id){var p=id.split('_')[0];var el=document.getElementById('st_p'+p);if(el&&META[id])el.textContent=' 块 '+id.split('_')[1]+' · '+META[id].cat+' · '+META[id].txt.replace(/\\s+/g,' ').slice(0,40);}
document.addEventListener('mouseover',function(e){var t=e.target.closest?e.target.closest('[data-b]'):null;if(!t||t.dataset.b===pinned)return;act(t.dataset.b,true);stat(t.dataset.b);});
document.addEventListener('mouseout',function(e){var t=e.target.closest?e.target.closest('[data-b]'):null;if(!t||t.dataset.b===pinned)return;act(t.dataset.b,false);});
document.addEventListener('click',function(e){var t=e.target.closest?e.target.closest('[data-b]'):null;if(pinned){act(pinned,false);if(!t){pinned=null;return;}}if(t){pinned=t.dataset.b;act(pinned,true);stat(pinned);}});
document.addEventListener('click',function(e){var j=e.target.closest?e.target.closest('.jump'):null;if(!j)return;e.preventDefault();
 var el=document.getElementById(j.dataset.t);if(!el)return;el.scrollIntoView({block:'center'});
 var id=el.dataset.b;act(id,true);setTimeout(function(){if(pinned!==id)act(id,false);},1600);});
</script>
</body></html>"""

_TAB_BAD = re.compile(r"</?(script|style|iframe|object|embed|form|button|a|link|meta)\b[^>]*>", re.I)
_TAB_ON = re.compile(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)

_BLK_TAG_OK = re.compile(r"&lt;(/?(?:sub|sup|b|i)(?:\s+class=\"fr\")?\s*/?)&gt;")

def _blk_html(t):
    """正文块展示层: texlite 转行内公式 -> 全转义消毒 -> 白名单标签(sub/sup/b/i/br)放行 -> md 强调/换行。
    源文本自带的 <sub>/<sup>(MinerU/Paddle 已有 HTML)借此按原意渲染, 其余标签一律转义显示。"""
    e = html.escape(texlite(t), quote=False)
    e = _BLK_TAG_OK.sub(r"<\1>", e)
    e = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e)
    e = re.sub(r"\*(.+?)\*", r"<i>\1</i>", e)
    return e.replace("\n", "<br/>").replace("\ufffd", '<span class="bad">\ufffd</span>')


_CMP_DOT = {"mineru": "m", "dots": "d", "paddle": "p", "pdf_text": "t"}
_CMP_CN = {"mineru": "MinerU", "dots": "dots.ocr", "paddle": "PaddleOCR",
           "pdf_text": "PDF 文本层"}

def _cmp_preview(t, limit=240):
    """遮罩内的块文本预览: 表格块渲染清洗后的真表格(深色遮罩样式), 纯文本走 _blk_html(公式/sub/sup)。"""
    t = (t or "").strip()
    if "<table" in t:
        h = _TAB_BAD.sub("", t)
        h = _TAB_ON.sub("", h)
        if "$" in h or "\\" in h:
            h = re.sub(r"\$([^$\n]+?)\$", lambda m: _tex_conv(m.group(1)), h)
        return '<div class="pv pvt">%s</div>' % h
    return '<div class="pv">%s</div>' % _blk_html(re.sub(r"\s+", " ", t)[:limit])

def _cmp_group_masks(g, chs):
    """小眼睛遮罩内容: 返回 (panes[4], 是否值得标眼, 锚框)。
    panes[0]=原图栏(三渠道总览表), panes[1:]=各渠道栏(该渠道视角的差异分析)。g=[(ch,i,blk),...]"""
    texts = {c: (b.get("text") or "") for c, i, b in g}
    boxes = {c: b.get("box") or [0, 0, 0, 0] for c, i, b in g}
    blks = {c: b for c, i, b in g}
    filled = {c: t for c, t in texts.items() if t.strip()}
    main_c = next((c for c in chs if c in filled), None)
    main_t = texts.get(main_c, "")
    flags = []
    have = [c for c, i, b in g]
    if len(have) < 3:
        flags.append("渠道缺失:" + "/".join(c for c in chs if c not in have))
    vs = list(filled.values())
    n_diff = sum(1 for x in range(len(vs)) for y in range(x+1, len(vs)) if _gdice(vs[x], vs[y]) < 0.9)
    if n_diff: flags.append("文本分歧")
    if any("\ufffd" in t for t in filled.values()): flags.append("FFFD")
    if any(b.get("xmerge") for c, i, b in g):
        flags.append("跨页并入(" + {"strong": "文本证据", "layout": "排版推断"}.get(
            next((b.get("xev") for c, i, b in g if b.get("xmerge")), ""), "") + ")")
    if any(not (b.get("text") or "").strip() and b.get("cat") != "Picture" for c, i, b in g): flags.append("空块")
    anchor = boxes.get(main_c) or boxes[have[0]]
    rows = []
    for c in chs:
        if c in filled:
            b = blks[c]
            mark = []
            if "\ufffd" in texts[c]: mark.append("FFFD")
            if b.get("xmerge"): mark.append("跨页并入(" + {"strong": "文本证据", "layout": "排版推断"}.get(b.get("xev"), "") + ")")
            if not (b.get("text") or "").strip() and b.get("cat") != "Picture": mark.append("空块")
            rows.append("<tr><td><i class='dot %s'></i>%s</td><td>✓ %s</td><td>%d</td><td>%d</td><td>%.2f</td><td>%s</td></tr>" % (
                _CMP_DOT[c], _CMP_CN[c], b.get("cat", "Text"), len(texts[c]),
                len(re.findall(r"[가-힣]", texts[c])),
                _iou(boxes[c], anchor), " ".join(mark) or "-"))
        else:
            rows.append("<tr class='miss'><td><i class='dot %s'></i>%s</td><td colspan=5>✗ 未识别此区域</td></tr>"
                        % (_CMP_DOT[c], _CMP_CN[c]))
    pane0 = ("<h5>三渠道总览（本区域）</h5><table><tr><th>渠道</th><th>检出</th><th>字符</th><th>韩文</th>"
             "<th>框IoU</th><th>标记</th></tr>%s</table><p class='fl'>%s</p>"
             % ("".join(rows), " · ".join(flags) or "三家一致"))
    panes = [pane0]
    for c in chs:
        head = "<h5>%s 视角</h5>" % _CMP_CN[c]
        if c not in blks:
            panes.append(head + "<p class='miss'>✗ 本渠道未识别到此区域（另两家有）</p>"); continue
        b, t = blks[c], texts[c]
        if not t.strip():
            body = "<p class='miss'>本渠道此区域识别为空</p>"
            if b.get("xmerge"):
                body += "<p>段首已被引擎并入上一页末块（跨页并入，页码混入风险）</p>"
            panes.append(head + body); continue
        if c == main_c:
            st = "主读法来源" + ("（三家文本一致）" if not n_diff else "")
        else:
            d = _gdice(t, main_t)
            st = "与主读法 dice=%.2f → %s" % (d, "实质一致" if d >= 0.9 else "存在分歧")
        body = "<p>%s</p>%s" % (st, _cmp_preview(t))
        if c != main_c and n_diff:
            body += "<p class='pm'>主读法(%s) 对照:</p>%s" % (_CMP_CN[main_c], _cmp_preview(main_t))
        if b.get("cap"):
            body += "<p class='pm'>题注: %s</p>" % html.escape(b["cap"][:120])
        panes.append(head + body)
    return panes, bool(flags), anchor

def _tag(b):
    """块标签: 类型 + 跨页合并标记(MinerU 把下页段首并入上页末块的缺陷)"""
    t = b["cat"]
    if b.get("xmerge"):
        t += " · 跨页并入"
    elif b.get("xmerge_src"):
        t += " · 含下页段首"
    return t

def _blk_text(b, img_prefix=None, page_img=None):
    """块文本渲染: Table 块嵌入清洗后的 HTML 表格(白名单去危险标签/事件属性);
    Picture 块渲染真实图片(引擎抽取图优先, 否则从原页图按 bbox 裁区), 题注随文本附在后面;
    其余空文本块给占位说明(识别为空)。img_prefix: raw/<渠道>/ 归档目录前缀; page_img: (原页图URL, (W,H))"""
    t = (b.get("text") or "").strip()
    if b.get("cat") == "Table" and t.startswith("<") and "<table" in t:
        html_ = _TAB_BAD.sub("", t)
        html_ = _TAB_ON.sub("", html_)
        if "$" in html_ or "\\" in html_:  # 表格单元格内的行内公式
            html_ = re.sub(r"\$([^$\n]+?)\$", lambda m: _tex_conv(m.group(1)), html_)
        if b.get("cap"):
            html_ = '<div class="tcap">%s</div>' % _blk_html(b["cap"]) + html_
        return html_  # 本地单文件查看器, 去危险标签与 on* 属性后原样嵌入
    fig = ""
    if b.get("cat") == "Picture":
        # img 已有全前缀(adapt_mineru/merged.json 口径: raw/<dir>/images/...)则不再拼——
        # 新鲜 per_ch 与 rebuild_viewer 剥回的引擎相对路径两种形态都要能渲染
        if b.get("img") and b["img"].startswith("raw/"):
            fig = '<div class="pfig"><img src="%s" loading="lazy"/></div>' % b["img"]
        elif b.get("img") and img_prefix:
            fig = '<div class="pfig"><img src="%s%s" loading="lazy"/></div>' % (img_prefix, b["img"])
        elif page_img:
            url, (PW, PH) = page_img
            x0, y0, x1, y1 = b.get("box") or [0, 0, 0, 0]
            fig = ('<svg class="picr" viewBox="%s %s %s %s" preserveAspectRatio="none">'
                   '<image width="%s" height="%s" href="%s"/></svg>'
                   % (round(x0, 1), round(y0, 1), round(max(2.0, x1 - x0), 1), round(max(2.0, y1 - y0), 1), PW, PH, url))
    if t:
        body = _blk_html(t)
        return fig + body if fig else body
    if fig:
        return fig
    if b.get("xmerge"):
        return '<span style="color:#b45309;font-style:italic">（识别为空——段首已被引擎并入上一页末块，悬停上一页末块可见原文）</span>'
    ph = "（图片区域）" if b.get("cat") == "Picture" else "（识别为空）"
    return '<span style="color:#9ca3af;font-style:italic">%s</span>' % ph


def build_viewer(out_fp, title, sizes, per_page=None, md_text=None, calib_note=None, img_prefix=None):
    n = len(sizes)
    nav = "".join('<a href="#p%d">%d</a>' % (i, i+1) for i in range(n))
    secs, data = [], {}
    if md_text is None:
        for p in range(n):
            W, H = sizes[p]
            blocks = (per_page or {}).get(p) or []
            if blocks:
                rb, rects = [], []
                nemp, first_emp, first_ffd = 0, None, None
                for i, b in enumerate(blocks):
                    bid = "%d_%d" % (p, i)
                    raw = b.get("text") or ""
                    data[bid] = {"cat": b["cat"], "txt": raw[:60]}
                    is_emp = not raw.strip() and b.get("cat") != "Picture"
                    if is_emp:
                        nemp += 1; first_emp = first_emp or bid
                    if "\ufffd" in raw:
                        first_ffd = first_ffd or bid
                    anchor = ""
                    if bid == first_emp: anchor = ' id="emp_%s"' % bid
                    elif bid == first_ffd: anchor = ' id="ffd_%s"' % bid
                    cls = "blk emp" if is_emp else "blk"
                    rb.append('<div class="%s" data-b="%s"%s><span class="tag">%s</span>%s</div>' % (cls, bid, anchor, _tag(b), _blk_text(b, img_prefix, ("pages/page_%d.jpg" % p, (W, H)))))
                    box = b["box"]
                    rcls = NS.get(b["cat"], "txt") + (" emp" if is_emp else "")
                    rects.append('<rect data-b="%s" class="r %s" x="%s" y="%s" width="%s" height="%s"/>' % (
                        bid, rcls, box[0], box[1], max(2, box[2]-box[0]), max(2, box[3]-box[1])))
                fffd = sum((b.get("text") or "").count("\ufffd") for b in blocks)
                flag = ""
                if fffd:
                    flag += ' <a class="bad jump" data-t="ffd_%s" title="跳到本页首个含错误字符的块">FFFD×%d</a>' % (first_ffd, fffd)
                if nemp:
                    flag += ' <a class="empf jump" data-t="emp_%s" title="跳到本页首个空块">空块×%d</a>' % (first_emp, nemp)
                body = '''<div class="grid">
  <div class="pane"><div class="ptitle">原文件（悬停/点击区块联动）</div>
   <div class="imgw"><img src="pages/page_%d.jpg"/><svg viewBox="0 0 %d %d" preserveAspectRatio="none">%s</svg></div></div>
  <div class="pane"><div class="ptitle">解析输出（块级）</div><div class="txt">%s</div></div>
 </div>''' % (p, W, H, "".join(rects), "\n".join(rb))
            else:
                flag = ""
                body = '''<div class="grid">
  <div class="pane"><div class="ptitle">原文件</div><img src="pages/page_%d.jpg"/></div>
  <div class="pane"><div class="ptitle">解析输出</div><div class="txt" style="color:#9ca3af">该渠道此页无结构化输出</div></div>
 </div>''' % p
            secs.append('<section id="p%d"><h2>第 %d 页%s <span class="stat" id="st_p%d"></span></h2>%s</section>' % (p, p+1, flag, p, body))
        body_html = '<div class="wrap">%s</div>' % "\n".join(secs)
    else:
        body_html = '<div class="fullmd">%s</div>' % md2html(md_text)
    v = VIEWER_TMPL.replace("@@TITLE@@", title).replace("@@NAV@@", nav)
    v = v.replace("@@BODY@@", body_html).replace("@@DATA@@", json.dumps(data, ensure_ascii=False))
    if calib_note:
        v = v.replace("<head>", "<head>\n<!-- calib: %s -->" % calib_note, 1)
    with io.open(out_fp, "w", encoding="utf-8") as fh:
        fh.write(v)
    return len(data)

COMPARE_TMPL = u"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>@@TITLE@@</title>
<style>
body{font-family:"Microsoft YaHei",sans-serif;margin:0;background:#f4f5f7;color:#222}
header{position:sticky;top:0;background:#1f2937;color:#fff;padding:10px 18px;z-index:9}
header b{font-size:15px}nav{display:inline-block;margin-left:16px}
nav a{color:#9ca3af;margin:0 4px;text-decoration:none;font-size:14px}nav a:hover{color:#fff}
.back{color:#fbbf24;margin-right:12px;text-decoration:none}
.wrap{max-width:1960px;margin:0 auto;padding:14px}
section{margin:20px 0}h2{font-size:15px;color:#374151;border-left:4px solid #2563eb;padding-left:8px}
.stat{color:#6b7280;font-weight:normal;font-size:12px;margin-left:10px}
.grid{display:grid;grid-template-columns:1.15fr 1fr 1fr 1fr;gap:10px}.grid.onech{grid-template-columns:1.15fr 2.2fr}
.pane.meta{grid-column:1/-1}   /* 元数据横带: 原第5格(窄列折行+右侧死白)改整行贯穿 */
.pane.meta.ov .ptitle{background:#7c3aed}   /* 第1页总览横带: 紫头与普通横带(灰头)区分 */
.mfw{font-size:12px;padding:6px 8px}
.mfh{font-size:11px;color:#6b7280;font-weight:bold;margin:6px 0 3px;border-top:1px solid #e5e7eb;padding-top:5px}
.mfg:first-child .mfh{border-top:none;margin-top:0;padding-top:0}
.mf{padding:3px 6px;margin:2px 0;border-radius:5px;cursor:pointer;background:#fafafa;border-left:3px solid #e5e7eb}
.mf .esl{color:#6b7280;font-size:11px}
.ck{display:inline-block;border-radius:5px;padding:1px 7px;margin:2px 3px 2px 0;font-size:11px;font-weight:600}
.ck.ok{background:#e4f6ef;color:#087b5c}.ck.no{background:#fdebec;color:#bd353d}
.ck.abs{background:#fef3c7;color:#92400e}.ck.unk{background:#f1f5f9;color:#64748b}
.ckl{font-size:10px;color:#9aa6b8;margin-left:8px}
.mf.supp{background:#fbfbfd;border-left:3px dashed #d8dbe6;font-size:11.5px;color:#4b5563}
.msup,.mauto{display:inline-block;font-size:10px;border-radius:4px;padding:0 5px;margin-right:4px}
.msup{background:#eef2ff;color:#4338ca}.mauto{background:#fef3c7;color:#92400e}
.ckg{font-size:10px;color:#9aa6b8;margin:0 2px 0 10px;font-weight:700}
.mfdrawer{background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:6px 8px;font-size:11px;line-height:1.55;max-height:300px;overflow:auto}
.mfdrawer .mfpane{border-bottom:1px dashed #e2e8f0;padding:3px 0}
.mfdrawer .mfpane:last-child{border-bottom:0}
.mfdrawer h5{margin:2px 0;font-size:11px;color:#334155}
.mfdrawer table{width:100%;font-size:11px}
.mfdrawer p{margin:2px 0}
.mf:hover{background:#fef9c3}
.mf .md{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px;vertical-align:1px}
.mf.high{border-left-color:#16a34a}.mf.mid{border-left-color:#d97706}.mf.low{border-left-color:#dc2626}
.mf.high .md{background:#16a34a}.mf.mid .md{background:#d97706}.mf.low .md{background:#dc2626}
.mf .lk{color:#2563eb;font-size:11px;margin-left:6px}
.mft{font-size:12px;line-height:1.6;color:#374151;word-break:break-word}
.mf table{border-collapse:collapse;width:100%;font-size:11px;table-layout:fixed}
.mf td{padding:1px 4px;border-bottom:1px solid #f3f4f6;vertical-align:top;white-space:normal;word-break:break-word}
.mf td.cnum{white-space:nowrap;width:26px}
.mfg table{border-collapse:collapse;width:100%;font-size:11px;table-layout:fixed}
.mfg table.refs td{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;word-break:normal}
.refexp{float:right;margin:-2px 0 2px 8px}
.refexp button{cursor:pointer;border:1px solid #cbd5e1;background:#f8fafc;border-radius:4px;padding:0 7px;font-size:11px;margin-left:5px;color:#1e3a8a}
.refexp button:hover{background:#dbeafe;border-color:#2563eb}
.refexp button:disabled{opacity:.45;cursor:not-allowed;background:#f1f5f9}
.mfx{float:right;margin:-1px 0 2px 8px}
.mfx button{cursor:pointer;border:1px solid #cbd5e1;background:#f8fafc;border-radius:4px;padding:0 7px;font-size:11px;color:#1e3a8a}
.mfx button:hover{background:#dbeafe;border-color:#2563eb}
.mfx button:disabled{opacity:.45;cursor:not-allowed;background:#f1f5f9}
/* 全局搜索(2026-11-13 T-20261113-TRAE-GLOBAL-SEARCH): 顶栏输入即搜, 结果浮层, 命中高亮 */
#qwrap{position:relative;display:inline-block;margin-left:8px}
#q{width:190px;font-size:11px;padding:2px 6px;border:1px solid #cbd5e1;border-radius:4px}
#qres{position:absolute;right:0;top:24px;width:430px;max-height:60vh;overflow-y:auto;background:#fff;border:1px solid #cbd5e1;border-radius:6px;box-shadow:0 8px 24px rgba(15,23,42,.2);z-index:80;font-size:12px}
#qres.hide{display:none}
#qhead{padding:4px 8px;border-bottom:1px solid #e2e8f0;color:#64748b}
.qrow{padding:5px 8px;border-bottom:1px dashed #e2e8f0;cursor:pointer}
.qrow:hover{background:#eff6ff}
.qh{color:#1d4ed8;font-weight:600;font-size:11px}
.qs{color:#334155;margin-top:2px;word-break:break-all}
#qres mark{background:#fde68a;color:#7c2d12}
.mfg table.cspt td{white-space:normal;word-break:break-word}   /* 引文句句子换行, 引文高亮不再被裁掉 */
.mftag{display:inline-block;font-size:9px;color:#6b7280;border:1px solid #e5e7eb;border-radius:3px;padding:0 3px;margin-right:4px;vertical-align:1px}
.mfwarn{display:inline-block;font-size:9px;color:#b91c1c;background:#fee2e2;border:1px solid #fca5a5;border-radius:3px;padding:0 4px;margin:0 4px 0 2px;vertical-align:1px}
.mfsrc{display:inline-block;font-size:9px;border-radius:3px;padding:0 4px;margin-left:4px;vertical-align:1px;border:1px solid;cursor:help}
.mfsrc.ocr{color:#065f46;background:#d1fae5;border-color:#6ee7b7}
.mfsrc.file{color:#92400e;background:#fef3c7;border-color:#fcd34d}
.mfsrc.tk{color:#3730a3;background:#e0e7ff;border-color:#a5b4fc}
.mfsrc.ledger{color:#5b21b6;background:#ede9fe;border-color:#c4b5fd}
.mfsrc.regex{color:#374151;background:#f3f4f6;border-color:#d1d5db}
.mfsrc.none{color:#9ca3af;background:#f9fafb;border-color:#e5e7eb;border-style:dashed}
.mfconf{display:inline-block;font-size:9px;color:#991b1b;background:#fee2e2;border:1px solid #fca5a5;border-radius:3px;padding:0 4px;margin-left:4px;vertical-align:1px;font-weight:600;cursor:help}
.mfwnote{font-size:10px;color:#b45309;margin-right:4px}
.mf.warn{border-left-color:#dc2626;background:#fff7ed}
.mf.warn .md{background:#dc2626}
/* layout_ja 叠加(2026-11-12 T-20261112-TRAE-LAYOUT): 页顶条带 + 原图阅读序序号/栏分界 */
.laybar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 8px}
.laytag{font-size:11px;color:#374151;background:#f1f5f9;border:1px solid #e2e8f0;border-radius:4px;padding:1px 6px}
.laytag.dbl{background:#dbeafe;border-color:#93c5fd;color:#1d4ed8}
.laytag.sgl{background:#f3f4f6;color:#4b5563}
.laychip{font-size:11px;border-radius:4px;padding:1px 7px;cursor:pointer;border:1px solid #cbd5e1;background:#f8fafc;color:#334155}
.laychip.front{background:#f3e8ff;border-color:#c4b5fd;color:#6d28d9}
.laychip.c0{background:#dbeafe;border-color:#93c5fd;color:#1d4ed8}
.laychip.c1{background:#fef3c7;border-color:#fbbf24;color:#b45309}
.laychip:hover{box-shadow:0 0 0 2px rgba(37,99,235,.2)}
/* 逐页缩略图导航(2026-11-13 T-20261113-TRAE-THUMBNAIL-NAV): 固定左侧栏, 点击定位/滚动高亮/可折叠/lazy */
#thumbrail{position:fixed;left:0;top:0;bottom:0;width:118px;z-index:60;background:#0b1220;overflow-y:auto;overflow-x:hidden;padding:6px 6px 42px;box-sizing:border-box;scrollbar-width:thin}
#thumbrail.hide{display:none}
#thumbrail a{display:block;position:relative;margin:0 0 6px;border:2px solid transparent;border-radius:5px;background:#1e293b;line-height:0}
#thumbrail a img{width:100%;display:block;border-radius:3px;background:#111827;min-height:18px}
#thumbrail a .tn{position:absolute;right:2px;bottom:2px;font-size:9px;color:#e5e7eb;background:rgba(15,23,42,.85);padding:0 3px;border-radius:3px;line-height:13px}
#thumbrail a.on{border-color:#3b82f6;box-shadow:0 0 0 2px rgba(59,130,246,.35)}
#thumbrail a.on .tn{background:#2563eb}
#thumbtoggle{position:fixed;top:8px;left:10px;z-index:61;font-size:11px;padding:2px 7px;border:1px solid #cbd5e1;background:#fff;border-radius:4px;cursor:pointer;white-space:nowrap}
/* 文档级引文索引(2026-11-13 T-20261113-TRAE-CITATION-INDEX): 纯前端, 点击定位+高亮, 可过滤未回链 */
#citetoggle{position:fixed;top:8px;right:10px;z-index:61;font-size:11px;padding:2px 8px;border:1px solid #cbd5e1;background:#fff;border-radius:4px;cursor:pointer}
#reviewtoggle{position:fixed;top:8px;right:86px;z-index:61;font-size:11px;padding:2px 8px;border:1px solid #cbd5e1;background:#fff;border-radius:4px;cursor:pointer}
#reviewpanel{position:fixed;top:34px;left:10px;bottom:10px;width:360px;z-index:61;background:#fff;border:1px solid #cbd5e1;border-radius:6px;box-shadow:0 8px 24px rgba(15,23,42,.18);display:flex;flex-direction:column;font-size:12px}
#reviewpanel.hide{display:none}
#reviewbar{padding:6px 8px;border-bottom:1px solid #e2e8f0;display:flex;gap:8px;align-items:center}
#reviewbar button{cursor:pointer;border:1px solid #cbd5e1;background:#f8fafc;border-radius:4px;padding:0 7px;font-size:11px}
#reviewcnt{color:#64748b;margin-right:auto}
#reviewlist{overflow-y:auto;padding:4px 6px}
.rvrow{padding:5px 6px;border-bottom:1px dashed #e2e8f0;cursor:pointer}
.rvrow:hover{background:#eff6ff}
.rvrow.high{border-left:3px solid #dc2626}
.rvrow.mid{border-left:3px solid #d97706}
.rvrow.done{opacity:.45;background:#f8fafc}
.rvh{font-weight:600;color:#1e3a8a}
.rvs{color:#334155;margin-top:2px}
.rva{margin-top:3px}
.rva button{margin-right:4px;border:1px solid #cbd5e1;background:#fff;border-radius:3px;font-size:10px;padding:0 5px;cursor:pointer}
#citepanel{position:fixed;top:34px;right:10px;bottom:10px;width:360px;z-index:61;background:#fff;border:1px solid #cbd5e1;border-radius:6px;box-shadow:0 8px 24px rgba(15,23,42,.18);display:flex;flex-direction:column;font-size:12px}
#citepanel.hide{display:none}
#citebar{padding:6px 8px;border-bottom:1px solid #e2e8f0;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#citebar label{cursor:pointer;color:#334155}
#citebar button{cursor:pointer;border:1px solid #cbd5e1;background:#f8fafc;border-radius:4px;padding:0 7px;font-size:11px;color:#1e3a8a}
#citebar button:hover{background:#dbeafe;border-color:#2563eb}
#citebar button:disabled{opacity:.45;cursor:not-allowed;background:#f1f5f9}
/* 中文译文视图(2026-11-13 T-20261113-TRAE-TRANSLATION-VIEWER): 顶栏中文/原文切换, 不覆盖 raw 字段 */
#langtoggle{position:absolute;top:8px;right:212px;font-size:11px;padding:2px 8px;border:1px solid #cbd5e1;background:#fff;border-radius:4px;cursor:pointer;z-index:62}
#transbox{background:#f0f9ff;border:1px solid #bae6fd;border-radius:4px;padding:6px 8px;margin:0 0 6px;font-size:12px;color:#0f172a}
#transbox.hide{display:none}
/* 兜底浮层: 页面由 pipeline 构建(meta=None)时无 metadata 总览面板, #transbox 不存在 →
   切换按钮运行期自建该浮层, 保证「中文」始终有反馈(2026-11-13 修复: 之前整段监听器直接 return) */
#transbox.floatpane{position:fixed;top:34px;right:10px;width:360px;max-height:52vh;overflow:auto;z-index:63;box-shadow:0 8px 24px rgba(15,23,42,.18)}
#transbox .tzh{font-weight:600;color:#0369a1;margin-bottom:2px}
#transbox .tr{margin-top:3px;line-height:1.45}
#transbox .tna{color:#b45309}
#citecnt{color:#64748b;margin-left:auto}
#citelist{overflow-y:auto;padding:4px 6px}
.cirow{padding:5px 6px;border-bottom:1px dashed #e2e8f0;cursor:pointer}
.cirow:hover{background:#eff6ff}
.cirow.unlinked{background:#fff7ed}
.cih{color:#1d4ed8;font-weight:600}
.cis{color:#334155;margin-top:2px}
.cil{color:#0f766e;margin-top:2px;font-size:11px}
.cirow.unlinked .cil{color:#b45309}
body.thumbs .wrap{padding-left:132px}
body.thumbs #thumbtoggle{left:124px}
@media(max-width:900px){#thumbrail{width:96px}#thumbtoggle{left:10px}body.thumbs .wrap{padding-left:0}body.thumbs #thumbtoggle{left:104px}}
.layg circle{fill:#fff;fill-opacity:.9;stroke-width:3}
.layg text{font-size:30px;font-weight:bold;text-anchor:middle;dominant-baseline:central;pointer-events:none}
.layg .front circle{stroke:#7c3aed}.layg .front text{fill:#6d28d9}
.layg .c0 circle{stroke:#2563eb}.layg .c0 text{fill:#1d4ed8}
.layg .c1 circle{stroke:#d97706}.layg .c1 text{fill:#b45309}
.layg .sgl circle{stroke:#0f766e}.layg .sgl text{fill:#0f766e}
.layg .fix circle{stroke:#9ca3af}.layg .fix text{fill:#6b7280}
.layb{stroke:#dc2626;stroke-width:3;stroke-dasharray:12 8;opacity:.6;pointer-events:none}
body.layoff .layg,body.layoff .layb{display:none}
.mf tr:hover{background:#fef9c3}
details.mfd summary{cursor:pointer;color:#6b7280;font-size:11px}
.mbadge{font-size:10px;border-radius:3px;padding:0 4px;margin-left:6px}
.mbadge.ok{background:#dcfce7;color:#16a34a}
.mbadge.bad{background:#fee2e2;color:#dc2626}
.pane{background:#fff;border:1px solid #e5e7eb;border-radius:8px;overflow:hidden}
.ptitle{font-size:12px;padding:5px 10px;border-bottom:1px solid #e5e7eb;color:#fff;font-weight:bold;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ptitle.src{background:#374151}.ptitle.mineru{background:#2563eb}.ptitle.dots{background:#d97706}.ptitle.paddle{background:#059669}.ptitle.pdf_text{background:#475569}
.imgw{position:relative}
.imgw img{width:100%;display:block}
.imgw svg{position:absolute;left:0;top:0;width:100%;height:100%}
.r{fill-opacity:.14;stroke-width:2.4;stroke-opacity:.9;cursor:pointer;vector-effect:non-scaling-stroke;opacity:0;transition:opacity .12s}
.r.txt{fill:#6b7280;stroke:#6b7280}.r.sec{fill:#2563eb;stroke:#2563eb}
.r.ftn{fill:#d97706;stroke:#d97706}.r.pic{fill:#7c3aed;stroke:#7c3aed}
.r.cap{fill:#0891b2;stroke:#0891b2}.r.hd,.r.ft,.r.pn{fill:none;stroke:#dc2626;stroke-dasharray:5 3}
.r.tbl{fill:#059669;stroke:#059669}.r.fm{fill:#db2777;stroke:#db2777}
.r.on{opacity:1;fill-opacity:.38;stroke-opacity:1;stroke-width:3.2}
.txt{padding:8px 10px;max-height:640px;overflow:auto;font-size:13px;line-height:1.75}
.blk table{border-collapse:collapse;margin:4px 0;font-size:12px}.blk td,.blk th{border:1px solid #d1d5db;padding:2px 6px}
.blk{border-left:4px solid #e5e7eb;padding:4px 8px;margin:4px 0;border-radius:0 6px 6px 0;cursor:pointer;background:#fafafa}
.blk .tag{display:inline-block;font-size:10px;color:#9ca3af;border:1px solid #e5e7eb;border-radius:4px;padding:0 5px;margin-right:6px;background:#fff}
.blk.on{background:#fef9c3;box-shadow:0 0 0 2px #f59e0b inset}
.blk.mineru.on{background:#dbeafe;box-shadow:0 0 0 2px #2563eb inset}
.blk.dots.on{background:#fef3c7;box-shadow:0 0 0 2px #d97706 inset}
.blk.paddle.on{background:#d1fae5;box-shadow:0 0 0 2px #059669 inset}
.blk.emp{background:#fef2f2;border-left-color:#dc2626}
a.bad,a.empf{cursor:pointer;text-decoration:none}
.empf{background:#f3e8ff;color:#7c3aed;padding:0 5px;border-radius:3px;font-weight:bold;font-size:12px}
i.fr{font-style:normal;white-space:nowrap}
.tcap{font-size:12px;color:#374151;padding:3px 0 5px;font-weight:bold}
.pfig img{max-width:100%;border:1px solid #e5e7eb;border-radius:4px;display:block}
svg.picr{width:100%;height:auto;display:block;border:1px solid #e5e7eb;border-radius:4px;background:#fff}
.r.emp{stroke:#dc2626;stroke-dasharray:4 3}
.none{color:#9ca3af;font-size:13px;padding:14px 10px}
.bad{background:#fee2e2;color:#dc2626;padding:0 3px;border-radius:3px;font-weight:bold}
.pane{position:relative}
.eye{position:absolute;z-index:5;width:20px;height:20px;line-height:19px;text-align:center;background:rgba(31,41,55,.88);border:1.5px solid #fbbf24;border-radius:50%;cursor:pointer;font-size:11px;transform:translate(-50%,-50%);user-select:none}
.eye:hover,.eye.pin{background:#fbbf24}
.eye.lm{background:rgba(245,158,11,.92);border-color:#fef3c7}.eye.lm:hover,.eye.lm.pin{background:#f59e0b}
.eye.ll{background:rgba(220,38,38,.92);border-color:#fecaca}.eye.ll:hover,.eye.ll.pin{background:#ef4444}
.eye.lc{background:rgba(124,58,237,.92);border-color:#ddd6fe}.eye.lc:hover,.eye.lc.pin{background:#8b5cf6}
.eye.lo{background:rgba(37,99,235,.92);border-color:#bfdbfe}.eye.lo:hover,.eye.lo.pin{background:#3b82f6}
/* 共识框默认隐藏; .on/.cite-on/.flash 例外: 点 metadata 行跳转时的单框高亮仍需可见。 */
.r.um{fill:none;stroke:#111827;stroke-width:3;stroke-dasharray:10 5;opacity:0;pointer-events:none;transition:opacity .12s}
.r.umb{fill:none;stroke:#fff;stroke-width:6;opacity:0;pointer-events:none;transition:opacity .12s}
.r.umb.on,.r.umb.cite-on,.r.um.on,.r.um.cite-on,.r.flash{opacity:1!important}
.r.cite-target{fill:#fbbf24;fill-opacity:0;stroke:#f59e0b;stroke-width:4;stroke-opacity:0;opacity:0;pointer-events:none}
.r.cite-target.cite-on{opacity:1;fill-opacity:.16;stroke-opacity:1}
.r.flash{stroke:#f59e0b!important;stroke-width:6;fill:#fbbf24;fill-opacity:.25}   /* 点击跳转后原图块橙框闪烁 */
#citepop{display:none;position:fixed;right:16px;bottom:16px;width:360px;max-width:80vw;background:#fff;border:2px solid #f59e0b;border-radius:8px;z-index:30;box-shadow:0 10px 30px rgba(0,0,0,.25);padding:8px;pointer-events:none}
#citepoptitle{font-size:12px;font-weight:bold;color:#92400e;margin-bottom:5px}
#citesvg{display:block;width:100%;height:auto;max-height:60vh;background:#fff}
#citesvg .cpbox{fill:#fbbf24;fill-opacity:.18;stroke:#f59e0b;stroke-width:8;vector-effect:non-scaling-stroke}
.pmask{position:absolute;left:0;right:0;top:27px;bottom:0;background:#111827;color:#e5e7eb;display:none;z-index:6;padding:10px 12px;font-size:12px;line-height:1.6;overflow:auto;text-align:left;pointer-events:none}
.pmask h5{margin:0 0 6px;font-size:12px;color:#fff;border-bottom:1px solid #4b5563;padding-bottom:4px}
.pmask table{border-collapse:collapse;width:100%;margin:4px 0}
.pmask th,.pmask td{border:1px solid #4b5563;padding:2px 6px;text-align:left;font-weight:normal;font-size:11px;white-space:nowrap}
.pmask th{background:rgba(255,255,255,.08);color:#9ca3af}
.pmask .pv{background:rgba(255,255,255,.06);border-radius:6px;padding:6px 8px;margin:4px 0;color:#d1d5db;word-break:break-word;font-size:12px}
.pmask .pv.pvt{padding:4px 2px}
.pmask .pv table{border-collapse:collapse;margin:2px 0;width:100%}
.pmask .pv td,.pmask .pv th{border:1px solid #6b7280;padding:2px 5px;font-size:11px;color:#e5e7eb;font-weight:normal;text-align:left;white-space:normal}
.pmask .pm{color:#fbbf24;margin:6px 0 2px}
.pmask table.umt{margin:2px 0 6px}
.pmask table.umt td{border:1px solid #374151;font-size:11px;white-space:normal;word-break:break-word}
.pmask table.umt td:first-child{white-space:nowrap;color:#9ca3af;width:1%}
.pv.dfx{font-family:Consolas,monospace;font-size:12px;line-height:1.7}
.df.del{color:#f87171;text-decoration:line-through}
.df.add{color:#34d399;font-weight:bold}
.pmask .fl{color:#fbbf24;font-weight:bold;margin:6px 0 0}
.pmask .miss{color:#f87171}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px;vertical-align:1px}
.dot.m{background:#60a5fa}.dot.d{background:#fbbf24}.dot.p{background:#34d399}.dot.n{background:#a78bfa}
.lg{display:inline-block;margin-left:14px;font-size:12px}.lg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 3px;vertical-align:-1px}
</style></head><body>
<header><a class="back" href="index.html">‹ 对照总览</a><b>@@TITLE@@</b><nav>跳页：@@NAV@@</nav>
<span class="lg"><i style="background:#2563eb"></i>标题 <i style="background:#6b7280"></i>正文 <i style="background:#d97706"></i>脚注 <i style="background:#7c3aed"></i>图片 <i style="background:#0891b2"></i>图注 <i style="background:#059669"></i>表格 <i style="background:#fff;border:1px dashed #dc2626"></i>页眉页脚页码 <i style="background:#fee2e2;border:1px solid #dc2626"></i>空块</span>
</header>
<button id="citetoggle" type="button" title="打开/关闭全文档引文索引">引文索引</button>
<aside id="citepanel" class="hide" aria-label="引文索引">
<div id="citebar"><label><input type="checkbox" id="cionly"> 仅未回链</label><span id="citecnt"></span></div>
<div id="citelist"></div>
</aside>
<button id="reviewtoggle" type="button" title="打开/关闭实体复核队列">复核</button>
<aside id="reviewpanel" class="hide" aria-label="实体复核队列">
<div id="reviewbar"><span id="reviewcnt"></span><button id="reviewnext" type="button">下一条</button></div>
<div id="reviewlist"></div>
</aside>
<script type="application/json" id="citedata">@@CITEDATA@@</script>
<script type="application/json" id="reviewdata">@@REVIEWDATA@@</script>
@@BODY@@
<script>
var META=@@DATA@@, pinned=null;
var GROUPS=@@GROUPS@@, gpin=null, ghide=null;
var UBOX=@@UBOX@@;
function act(id,on){var e=document.querySelectorAll('[data-b="'+id+'"]');for(var k=0;k<e.length;k++){if(on)e[k].classList.add('on');else e[k].classList.remove('on');}}
function stat(id){var p=id.split('_');var el=document.getElementById('st_p'+p[1]);if(el&&META[id])el.textContent=' '+p[0]+' · 块 '+p[2]+' · '+META[id].cat+' · '+META[id].txt.replace(/\\s+/g,' ').slice(0,40);}
function fillMasks(gid,sec){var g=GROUPS[gid];if(!g)return;var ms=sec.querySelectorAll('.pane:not(.meta) > .pmask');
 for(var k=0;k<ms.length&&k<g.panes.length;k++){ms[k].innerHTML=g.panes[k];ms[k].style.display='block';}}
function hideAllMasks(){var ms=document.querySelectorAll('.pmask');for(var k=0;k<ms.length;k++)ms[k].style.display='none';
 document.querySelectorAll('.eye.pin').forEach(function(x){x.classList.remove('pin');});}
function showPinned(){if(!gpin)return;hideAllMasks();var eye=document.querySelector('.eye[data-g="'+gpin+'"]');
 if(eye){fillMasks(gpin,eye.closest('section'));eye.classList.add('pin');}}
function scheduleHide(){if(ghide)clearTimeout(ghide);
 ghide=setTimeout(function(){if(gpin)showPinned();else hideAllMasks();},250);}
function imgwSvg(sec){var w=sec&&sec.querySelector('.imgw');return w?w.querySelector('svg'):null;}
function citePop(img,vb,x0,y0,x1,y1,x,y,w,h,label){
 var cs=document.getElementById('citesvg');
 cs.setAttribute('viewBox',[x0,y0,x1-x0,y1-y0].join(' '));
 cs.innerHTML='<image href="'+img.getAttribute('src')+'" x="0" y="0" width="'+vb.width+'" height="'+vb.height+'"/>'
   +'<rect class="cpbox" x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'"/>';
 document.getElementById('citepoptitle').textContent='原图块定位 · '+(label||'');
 document.getElementById('citepop').style.display='block';
}
function citeHover(mf,on){
 var sec=mf.closest('section');
 var pop=document.getElementById('citepop');
 var fb=mf.dataset.bx?mf.dataset.bx.split(',').map(Number):null;
 var fieldBox=(fb&&fb.length===5&&fb.every(function(v){return isFinite(v);}))?fb:null;
 if(fieldBox){
  /* 字段级: box 自带页号, 可能不在当前页, 直接去那一页取 */
  var fsec=document.getElementById('p'+fieldBox[0]);
  if(!fsec){if(pop)pop.style.display='none';return;}
  var fsvg=imgwSvg(fsec);if(!fsvg){if(pop)pop.style.display='none';return;}
  var fvb=fsvg.viewBox.baseVal;
  var bx=fieldBox[1],by=fieldBox[2];
  var bw=Math.max(2,fieldBox[3]-fieldBox[1]),bh=Math.max(2,fieldBox[4]-fieldBox[2]);
  var rr=fsec.querySelector('rect.cite-target[data-bx="'+mf.dataset.bx+'"]');
  if(!rr){rr=document.createElementNS('http://www.w3.org/2000/svg','rect');
   rr.setAttribute('class','r cite-target');rr.setAttribute('data-u',mf.dataset.u||'');
   rr.setAttribute('data-bx',mf.dataset.bx);
   rr.setAttribute('x',bx);rr.setAttribute('y',by);rr.setAttribute('width',bw);rr.setAttribute('height',bh);
   fsvg.appendChild(rr);}
  rr.classList.toggle('cite-on',on);
  if(!on){if(pop)pop.style.display='none';return;}
  var fimg=fsec.querySelector('.imgw img');if(!fimg||!pop)return;
  var fp=60;
  citePop(fimg,fvb,Math.max(0,bx-fp),Math.max(0,by-fp),
   Math.min(fvb.width,bx+bw+fp),Math.min(fvb.height,by+bh+fp),bx,by,bw,bh,mf.dataset.u);
  return;
 }
 var target=mf.dataset.e ? 'rect.cite-target[data-e="'+mf.dataset.e+'"]' : 'rect.cite-target[data-u="'+mf.dataset.u+'"]';
 sec.querySelectorAll(target).forEach(function(r){r.classList.toggle('cite-on',on);});
 if(!on){if(pop)pop.style.display='none';return;}
 var r=sec.querySelector(target);
 if(!r||!pop)return;
 var svg=r.ownerSVGElement,vb=svg.viewBox.baseVal;
 var x=parseFloat(r.getAttribute('x')),y=parseFloat(r.getAttribute('y'));
 var w=parseFloat(r.getAttribute('width')),h=parseFloat(r.getAttribute('height')),pad=60;
 var x0=Math.max(0,x-pad),y0=Math.max(0,y-pad);
 var x1=Math.min(vb.width,x+w+pad),y1=Math.min(vb.height,y+h+pad);
 var img=sec.querySelector('.imgw img');
 if(!img)return;
 citePop(img,vb,x0,y0,x1,y1,x,y,w,h,mf.dataset.u);
}
var citeKey=null;   /* 同一行内移动不重复重建原图弹层 */
document.addEventListener('mouseover',function(e){
 var mf=e.target.closest?e.target.closest('.mf[data-u],.mf[data-bx]'):null;
 if(!mf)return;
 var k=(mf.dataset.e||mf.dataset.u||'')+'|'+(mf.dataset.bx||'');
 if(k!==citeKey){citeKey=k;citeHover(mf,true);}
});
document.addEventListener('mouseout',function(e){
 var mf=e.target.closest?e.target.closest('.mf[data-u],.mf[data-bx]'):null;
 if(mf&&(!e.relatedTarget||!mf.contains(e.relatedTarget))){citeKey=null;citeHover(mf,false);}
});
/* refs 导出(2026-11-13 T-20261113-TRAE-REFS-EXPORT): 纯前端，CSV/BibTeX，无后端接口 */
/* 模板是普通 Python 字符串(非 raw)，反斜杠/换行会被吃掉，故统一用 fromCharCode 常量 */
var _RXBS=String.fromCharCode(92), _RXNL=String.fromCharCode(10), _RXEOL=String.fromCharCode(13,10);
function _rxVal(v){return (v===null||v===undefined)?'':String(v);}
function _rxEsc(s){
 return _rxVal(s).split(_RXBS).join(_RXBS+'textbackslash{}').replace(/([{}%&_#$])/g,_RXBS+'$1');
}
function _rxCsv(v){return '"'+_rxVal(v).replace(/"/g,'""')+'"';}
function _rxKey(doc,num,idx){
 var s=(doc||'doc')+'_'+((num===null||num===undefined||num==='')?idx:num);
 return s.replace(/[^0-9A-Za-z_\u4e00-\u9fff]+/g,'_').replace(/^_+|_+$/g,'')||('ref_'+idx);
}
function _rxSave(name,text,mime){
 var blob=new Blob([text],{type:mime+';charset=utf-8'});
 var a=document.createElement('a');
 a.href=URL.createObjectURL(blob); a.download=name;
 document.body.appendChild(a); a.click();
 setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},1200);
}
function refsExport(btn,fmt){
 var refs=[];
 try{refs=JSON.parse(btn.getAttribute('data-refs')||'[]');}catch(err){refs=[];}
 if(!refs.length){return;}
 var doc=btn.getAttribute('data-doc')||'doc';
 var i,r,lines=[];
 if(fmt==='csv'){
  lines.push(['num','authors','title','year','journal','volume','issue','pages','doi'].map(_rxCsv).join(','));
  for(i=0;i<refs.length;i++){
   r=refs[i];
   lines.push([_rxVal(r.num), (r.authors||[]).join('; '), _rxVal(r.title), _rxVal(r.year),
    _rxVal(r.container_title||r.source), _rxVal(r.volume), _rxVal(r.issue), _rxVal(r.pages),
    _rxVal(r.doi)].map(_rxCsv).join(','));
  }
  _rxSave(doc+'_references.csv',lines.join(_RXEOL)+_RXEOL,'text/csv');
 }else{
  for(i=0;i<refs.length;i++){
   r=refs[i];
   var book=!(r.source||r.container_title);
   var body=[];
   if((r.authors||[]).length){body.push('  author = {'+_rxEsc(r.authors.join(' and '))+'},');}
   if(r.title){body.push('  title = {'+_rxEsc(r.title)+'},');}
   if(r.year){body.push('  year = {'+_rxEsc(r.year)+'},');}
   if(r.container_title){body.push('  journal = {'+_rxEsc(r.container_title)+'},');}
   else if(r.source&&!book){body.push('  journal = {'+_rxEsc(r.source)+'},');}
   if(r.volume){body.push('  volume = {'+_rxEsc(r.volume)+'},');}
   if(r.issue){body.push('  number = {'+_rxEsc(r.issue)+'},');}
   if(r.pages){body.push('  pages = {'+_rxEsc(r.pages)+'},');}
   if(r.doi){body.push('  doi = {'+_rxEsc(r.doi)+'},');}
   if(book&&r.publisher){body.push('  publisher = {'+_rxEsc(r.publisher)+'},');}
   lines.push('@'+(book?'book':'article')+'{'+_rxKey(doc,r.num,i+1)+','+_RXNL+body.join(_RXNL)+_RXNL+'}');
  }
  _rxSave(doc+'_references.bib',lines.join(_RXNL+_RXNL)+_RXNL,'application/x-bibtex');
 }
}
document.addEventListener('mouseover',function(e){
 var eye=e.target.closest?e.target.closest('.eye'):null;
 if(eye){clearTimeout(ghide);fillMasks(eye.dataset.g,eye.closest('section'));return;}
 scheduleHide();
 var t=e.target.closest?e.target.closest('[data-b]'):null;if(!t||t.dataset.b===pinned)return;act(t.dataset.b,true);stat(t.dataset.b);});
document.addEventListener('mouseout',function(e){
 var t=e.target.closest?e.target.closest('[data-b]'):null;if(!t||t.dataset.b===pinned)return;act(t.dataset.b,false);});
document.addEventListener('click',function(e){
 var eye=e.target.closest?e.target.closest('.eye'):null;
 if(eye){gpin=(gpin===eye.dataset.g)?null:eye.dataset.g;
  if(gpin)showPinned();else hideAllMasks();return;}
 if(gpin){gpin=null;hideAllMasks();}
 var t=e.target.closest?e.target.closest('[data-b]'):null;if(pinned){act(pinned,false);if(!t){pinned=null;return;}}if(t){pinned=t.dataset.b;act(pinned,true);stat(pinned);}});
document.addEventListener('click',function(e){var j=e.target.closest?e.target.closest('.jump'):null;if(!j)return;e.preventDefault();
 var el=document.getElementById(j.dataset.t);if(!el)return;el.scrollIntoView({block:'center'});
 var id=el.dataset.b;act(id,true);setTimeout(function(){if(pinned!==id)act(id,false);},1600);});
function flashAt(r){
 var sec=r.closest('section');if(!sec)return;
 sec.scrollIntoView({block:'center'});
 var imgw=sec.querySelector('.imgw');
 if(imgw){var y=parseFloat(r.getAttribute('y'))||0,h=parseFloat(r.getAttribute('height'))||0;
  imgw.scrollTop=Math.max(0,y+h/2-imgw.clientHeight/2);}
 r.classList.add('flash');
 setTimeout(function(){r.classList.remove('flash');},1600);
}
function jumpToUid(uid){
 var b=UBOX[uid];if(!b)return false;
 var sec=document.getElementById('p'+b[0]);if(!sec)return false;
 sec.scrollIntoView({block:'center'});
 var imgw=sec.querySelector('.imgw');
 if(imgw){
  imgw.scrollTop=Math.max(0,(b[2]+b[4])/2-imgw.clientHeight/2);
  var svg=imgw.querySelector('svg');
  if(svg){
   var rc=document.createElementNS('http://www.w3.org/2000/svg','rect');
   rc.setAttribute('class','r umb flash');
   rc.setAttribute('x',b[1]);rc.setAttribute('y',b[2]);
   rc.setAttribute('width',Math.max(2,b[3]-b[1]));rc.setAttribute('height',Math.max(2,b[4]-b[2]));
   svg.appendChild(rc);
   setTimeout(function(){if(rc.parentNode)rc.parentNode.removeChild(rc);},1600);
  }
 }
 return true;
}
document.addEventListener('click',function(e){
 var mf=e.target.closest?e.target.closest('.mf'):null;if(!mf)return;
 document.querySelectorAll('.mfdrawer').forEach(function(d){d.remove();});
 if(mf.dataset.bx){/* 字段级定位优先于整块: 合并块里的单条作者/单个机构只框自己那一行 */
  var fb=mf.dataset.bx.split(',').map(Number);
  if(fb.length===5&&fb.every(function(v){return isFinite(v);})){
   var fsec=document.getElementById('p'+fb[0]),fsvg=imgwSvg(fsec);
   if(fsvg){
    var fr=document.createElementNS('http://www.w3.org/2000/svg','rect');
    fr.setAttribute('class','r umb flash');fr.setAttribute('data-bx',mf.dataset.bx);
    fr.setAttribute('x',fb[1]);fr.setAttribute('y',fb[2]);
    fr.setAttribute('width',Math.max(2,fb[3]-fb[1]));fr.setAttribute('height',Math.max(2,fb[4]-fb[2]));
    fsvg.appendChild(fr);
    fsec.scrollIntoView({block:'center'});
    var _iw=fsec.querySelector('.imgw');
    if(_iw)_iw.scrollTop=Math.max(0,(fb[2]+fb[4])/2-_iw.clientHeight/2);
    setTimeout(function(){if(fr.parentNode)fr.parentNode.removeChild(fr);},1600);
    return;}}}
 if(mf.dataset.u){var sec=mf.closest('section');
  var eye=sec.querySelector('.eye[data-g="'+mf.dataset.u+'"]');
  if(eye){gpin=(gpin===mf.dataset.u)?null:mf.dataset.u;if(gpin)showPinned();else hideAllMasks();
   if(gpin){var g=GROUPS[mf.dataset.u],d=document.createElement('div');d.className='mfdrawer';
    d.innerHTML=(g&&g.panes)?g.panes.map(function(p){return '<div class="mfpane">'+p+'</div>';}).join('')
                            :'无遮罩数据(该 unified 对象未出眼); 行色条/悬浮 tooltip 仍有效';
    if(mf.tagName==='TR'){var tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=5;td.appendChild(d);tr.appendChild(td);mf.parentNode.insertBefore(tr,mf.nextSibling);}
    else{mf.parentNode.insertBefore(d,mf.nextSibling);}}
   return;}
  if(mf.dataset.e){var r1=document.querySelector('section rect.cite-target[data-e="'+mf.dataset.e+'"]');if(r1){flashAt(r1);return;}}
  if(jumpToUid(mf.dataset.u))return;
  var rs=sec.querySelectorAll('rect[data-u="'+mf.dataset.u+'"]');
  rs.forEach(function(r){r.classList.add('on');r.classList.add('cite-on');
   setTimeout(function(){r.classList.remove('on');r.classList.remove('cite-on');},1600);});}});
document.addEventListener('click',function(e){
 var t=e.target.closest?e.target.closest('[data-layu]'):null;if(!t)return;
 var uid=t.getAttribute('data-layu');if(!uid)return;
 if(jumpToUid(uid))return;
 var sec=t.closest('section');if(!sec)return;
 sec.querySelectorAll('rect[data-u="'+uid+'"]').forEach(function(r){r.classList.add('on');r.classList.add('cite-on');
  setTimeout(function(){r.classList.remove('on');r.classList.remove('cite-on');},1600);});});
/* metadata JSON 导出(2026-11-13 T-20261113-TRAE-META-EXPORT): 纯前端 Blob, pretty JSON */
function metaExport(btn){
 var d={};
 try{d=JSON.parse(btn.getAttribute('data-meta')||'{}');}catch(e){d={};}
 var doc=d.doc||btn.getAttribute('data-doc')||'metadata';
 var txt=JSON.stringify(d,null,2);
 var blob=new Blob([txt],{type:'application/json;charset=utf-8'});
 var a=document.createElement('a');
 a.href=URL.createObjectURL(blob);a.download=doc+'_metadata.json';
 document.body.appendChild(a);a.click();
 setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},1200);
}
/* 逐页缩略图导航(2026-11-13 T-20261113-TRAE-THUMBNAIL-NAV): 点击定位 + scroll spy + 折叠 + lazy */
(function(){
 var rail=document.getElementById('thumbrail'),tog=document.getElementById('thumbtoggle');
 if(!rail){return;}
 var links=[].slice.call(rail.querySelectorAll('a[data-p]'));
 function setRail(on){
  if(on){document.body.classList.add('thumbs');rail.classList.remove('hide');}
  else{document.body.classList.remove('thumbs');rail.classList.add('hide');}
  if(tog){tog.textContent=on?'‹ 缩略图':'› 缩略图';}
  try{localStorage.setItem('viewer_thumbs',on?'1':'0');}catch(e){}
 }
 if(tog){
  var saved='1';try{saved=localStorage.getItem('viewer_thumbs')||'1';}catch(e){}
  if(window.innerWidth<=700){
   document.body.classList.remove('thumbs');rail.classList.add('hide');tog.textContent='› 缩略图';
  }else{setRail(saved!=='0');}
  tog.addEventListener('click',function(){setRail(!document.body.classList.contains('thumbs'));});
 }else{setRail(false);}
 for(var i=0;i<links.length;i++){
  links[i].addEventListener('click',function(ev){
   ev.preventDefault();
   var s=document.getElementById('p'+this.getAttribute('data-p'));
   if(s){s.scrollIntoView({behavior:'smooth',block:'start'});setCur(this.getAttribute('data-p'));}
  });
 }
 var secs=[].slice.call(document.querySelectorAll('section[id^="p"]'));
 function setCur(pid){
  for(var k=0;k<links.length;k++){
   if(links[k].getAttribute('data-p')===pid){links[k].classList.add('on');}
   else{links[k].classList.remove('on');}
  }
 }
 var tick=false;
 function spy(){
  tick=false;
  if(!secs.length){return;}
  var cur=secs[0];
  for(var k=0;k<secs.length;k++){
   if(secs[k].getBoundingClientRect().top<=150){cur=secs[k];}
  }
  var de=document.documentElement;
  if(window.innerHeight+window.scrollY>=de.scrollHeight-6){cur=secs[secs.length-1];}
  setCur(String(cur.id).replace(/^p/,''));
 }
 window.addEventListener('scroll',function(){if(!tick){tick=true;setTimeout(spy,60);}},{passive:true});
 document.addEventListener('scroll',function(){if(!tick){tick=true;setTimeout(spy,60);}},true);
 window.addEventListener('resize',spy);
 window.addEventListener('load',spy);
 spy();
})();
/* 文档级引文索引(2026-11-13 T-20261113-TRAE-CITATION-INDEX): 纯前端, 行点击定位+高亮, 可过滤未回链 */
(function(){
 var dataEl=document.getElementById('citedata'),panel=document.getElementById('citepanel');
 var btn=document.getElementById('citetoggle'),only=document.getElementById('cionly');
 var list=document.getElementById('citelist'),cnt=document.getElementById('citecnt');
 if(!dataEl||!panel||!btn||!list){return;}
 var rows=[];
 try{rows=JSON.parse(dataEl.textContent||'[]')||[];}catch(e){rows=[];}
 function hl(uid){
  var t=document.querySelectorAll('[data-u="'+uid+'"]');
  for(var i=0;i<t.length;i++){
   t[i].classList.add('on');t[i].classList.add('cite-on');
   (function(el){setTimeout(function(){el.classList.remove('on');el.classList.remove('cite-on');},2400);})(t[i]);
  }
 }
 function go(r){
  var sec=document.getElementById('p'+(r[0]-1));
  if(sec){sec.scrollIntoView({behavior:'smooth',block:'start'});}
  setTimeout(function(){hl(r[1]);},260);
 }
 function render(){
  var show=[],i;
  for(i=0;i<rows.length;i++){if(only&&only.checked&&!rows[i][6]){continue;}show.push(rows[i]);}
  list.textContent='';
  for(i=0;i<show.length;i++){
   (function(r){
    var d=document.createElement('div');
    d.className='cirow'+(r[6]?' unlinked':'');
    var h=document.createElement('div');h.className='cih';
    h.textContent='p'+r[0]+' · '+(r[4]||'(无引文串)')+' · '+(r[5]||'?');
    var s=document.createElement('div');s.className='cis';s.textContent=r[3]||'';
    var l=document.createElement('div');l.className='cil';l.textContent=r[2]?'→ '+r[2]:'未回链';
    d.appendChild(h);d.appendChild(s);d.appendChild(l);
    d.addEventListener('click',function(){go(r);});
    list.appendChild(d);
   })(show[i]);
  }
  if(!rows.length){list.textContent='本篇无引文(cspan 为空)';}
  if(cnt){cnt.textContent=show.length+' / '+rows.length+' 条';}
 }
 if(only){only.addEventListener('change',render);}
 btn.addEventListener('click',function(){
  panel.classList.toggle('hide');
  btn.textContent=panel.classList.contains('hide')?'引文索引':'关闭索引';
 });
 render();
})();
/* 实体复核队列(2026-11-13): 只列必需实体的缺失/低置信/未回链, 点击原文定位 */
(function(){
 var el=document.getElementById('reviewdata'),panel=document.getElementById('reviewpanel');
 var btn=document.getElementById('reviewtoggle'),list=document.getElementById('reviewlist');
 var cnt=document.getElementById('reviewcnt'),next=document.getElementById('reviewnext');
 if(!el||!panel||!btn||!list){return;}
 var rows=[];
 try{rows=JSON.parse(el.textContent||'[]')||[];}catch(e){rows=[];}
 var doc=(location.pathname.split('/').slice(-2,-1)[0]||'doc');
 var key='viewer_review:'+doc, state={};
 try{state=JSON.parse(localStorage.getItem(key)||'{}')||{};}catch(e){state={};}
 function rid(r){return r[2]+'|'+r[0]+'|'+r[1]+'|'+r[3];}
 function save(){try{localStorage.setItem(key,JSON.stringify(state));}catch(e){}}
 function hl(uid){
  var t=document.querySelectorAll('[data-u="'+uid+'"]');
  for(var i=0;i<t.length;i++){
   t[i].classList.add('on');t[i].classList.add('cite-on');
   (function(x){setTimeout(function(){x.classList.remove('on');x.classList.remove('cite-on');},2400);})(t[i]);
  }
 }
 function go(r){
  var sec=document.getElementById('p'+((r[0]||1)-1));
  if(sec){sec.scrollIntoView({behavior:'smooth',block:'start'});}
  if(r[1]){setTimeout(function(){hl(r[1]);},260);}
 }
 function render(){
  list.textContent='';
  var done=0;
  for(var i=0;i<rows.length;i++){
   (function(r){
    var id=rid(r), st=state[id];
    if(st){done++;}
    var d=document.createElement('div');
    d.className='rvrow '+(r[5]==='high'?'high':'mid')+(st?' done':'');
    var h=document.createElement('div');h.className='rvh';
    h.textContent='p'+r[0]+' · '+r[2]+' · '+r[4];
    var s=document.createElement('div');s.className='rvs';
    s.textContent=(r[3]||'(空)').slice(0,110);
    var a=document.createElement('div');a.className='rva';
    var ok=document.createElement('button');ok.type='button';ok.textContent='接受';
    var no=document.createElement('button');no.type='button';no.textContent='驳回';
    ok.onclick=function(ev){ev.stopPropagation();state[id]='accepted';save();render();};
    no.onclick=function(ev){ev.stopPropagation();state[id]='rejected';save();render();};
    a.appendChild(ok);a.appendChild(no);
    d.appendChild(h);d.appendChild(s);d.appendChild(a);
    d.onclick=function(){go(r);};
    list.appendChild(d);
   })(rows[i]);
  }
  if(!rows.length){list.textContent='没有待复核实体';}
  if(cnt){cnt.textContent=done+' / '+rows.length+' 已处理';}
 }
 if(next){next.onclick=function(){
  for(var i=0;i<rows.length;i++){if(!state[rid(rows[i])]){go(rows[i]);return;}}
 };}
 btn.onclick=function(){
  panel.classList.toggle('hide');
  btn.textContent=panel.classList.contains('hide')?'复核':'关闭复核';
 };
 render();
})();
/* 全局搜索(2026-11-13 T-20261113-TRAE-GLOBAL-SEARCH): 跨 metadata/refs/cspan, 输入即搜, 命中高亮+定位 */
(function(){
 var el=document.getElementById('searchdata'),q=document.getElementById('q'),box=document.getElementById('qres');
 if(!el||!q||!box){return;}
 var rows=[];
 try{rows=JSON.parse(el.textContent||'[]')||[];}catch(e){rows=[];}
 var head=document.createElement('div');head.id='qhead';box.appendChild(head);
 function clip(t,p,n){
  var a=Math.max(0,p-28),b=Math.min(t.length,p+n+56);
  return (a>0?'…':'')+t.slice(a,b)+(b<t.length?'…':'');
 }
 function hilite(frag,term){
  var f=frag.toLowerCase(),i=0,pos,out=document.createDocumentFragment();
  while((pos=f.indexOf(term,i))>=0){
   if(pos>i){out.appendChild(document.createTextNode(frag.slice(i,pos)));}
   var m=document.createElement('mark');m.textContent=frag.slice(pos,pos+term.length);out.appendChild(m);
   i=pos+term.length;
  }
  if(i<frag.length){out.appendChild(document.createTextNode(frag.slice(i)));}
  return out;
 }
 function go(r){
  box.classList.add('hide');
  var sec=document.getElementById('p'+(r[1]-1));
  if(sec){sec.scrollIntoView({behavior:'smooth',block:'start'});}
  setTimeout(function(){
   var t=document.querySelectorAll('[data-u="'+r[2]+'"]');
   for(var k=0;k<t.length;k++){
    t[k].classList.add('on');t[k].classList.add('cite-on');
    (function(e){setTimeout(function(){e.classList.remove('on');e.classList.remove('cite-on');},2400);})(t[k]);
   }
  },260);
 }
 function clearRes(){
  while(box.childNodes.length>1){box.removeChild(box.lastChild);}
 }
 function run(){
  var term=(q.value||'').trim().toLowerCase();
  clearRes();
  if(!term){box.classList.add('hide');return;}
  box.classList.remove('hide');
  var hit=0,i;
  for(i=0;i<rows.length&&hit<60;i++){
   var r=rows[i],text=r[3]||'',p=text.toLowerCase().indexOf(term);
   if(p<0){continue;}
   hit++;
   (function(row,pos){
    var d=document.createElement('div');d.className='qrow';
    var h=document.createElement('div');h.className='qh';
    h.textContent=row[0]+' · p'+row[1];
    var s=document.createElement('div');s.className='qs';
    s.appendChild(hilite(clip(row[3],pos,term.length),term));
    d.appendChild(h);d.appendChild(s);
    d.addEventListener('click',function(){go(row);});
    box.appendChild(d);
   })(r,p);
  }
  head.textContent=hit?(hit+' 条命中'):'无命中';
  if(!hit){
   var e=document.createElement('div');e.className='qrow';
   e.textContent='无命中（可试标题/作者/文献题名/引文串）';
   box.appendChild(e);
  }
 }
 q.addEventListener('input',run);
 q.addEventListener('keydown',function(ev){if(ev.key==='Escape'){box.classList.add('hide');}});
 document.addEventListener('click',function(ev){
  if(!q.contains(ev.target)&&!box.contains(ev.target)){box.classList.add('hide');}
 });
})();
/* 引文索引 CSV 导出(2026-11-13 T-20261113-TRAE-CITE-EXPORT): 全量导出, 不受"仅未回链"过滤影响 */
window.citeExport=function(btn){
 var rows=[];
 try{rows=JSON.parse(btn.getAttribute('data-cite')||'[]');}catch(e){rows=[];}
 if(!rows.length){return;}
 function q(v){return '"'+String(v===null||v===undefined?'':v).replace(/"/g,'""')+'"';}
 var head=['page','uid','confidence','citation_text','sentence','linked_nums','linked_titles','unlinked'];
 var lines=[head.map(q).join(',')],i;
 for(i=0;i<rows.length;i++){lines.push(rows[i].map(q).join(','));}
 var eol=String.fromCharCode(13,10);
 var doc=btn.getAttribute('data-doc')||'doc';
 var blob=new Blob([lines.join(eol)+eol],{type:'text/csv;charset=utf-8'});
 var a=document.createElement('a');
 a.href=URL.createObjectURL(blob);a.download=doc+'_citation_spans.csv';
 document.body.appendChild(a);a.click();
 setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},1200);
};
/* 中文译文视图(2026-11-13 T-20261113-TRAE-TRANSLATION-VIEWER): 只读 metadata_translated.json, 不改 raw */
(function(){
 var el=document.getElementById('transdata'),btn=document.getElementById('langtoggle');
 if(!el||!btn){return;}
 /* #transbox 由 metadata 总览面板提供; pipeline 构建(meta=None)的页面没有该面板,
    此时运行期自建浮层, 否则按钮点了没反应(监听器被静默跳过)。 */
 var box=document.getElementById('transbox');
 if(!box){
  box=document.createElement('div');
  box.id='transbox';box.className='hide floatpane';
  (document.body||document.documentElement).appendChild(box);
 }
 var t={};
 try{t=JSON.parse(el.textContent||'{}')||{};}catch(e){t={};}
 var ok=(t.status==='ok');
 var kws=t.keywords_zh||[];
 var has=!!(t.title_zh||t.abstract_zh||kws.length);
 var zh=false;
 function render(){
  box.textContent='';
  if(!zh){box.classList.add('hide');return;}
  box.classList.remove('hide');
  if(!ok||!has){
   var n=document.createElement('div');n.className='tna';
   n.textContent='暂无译文'+(t.status?'（status='+t.status+'）':'（无 metadata_translated.json）');
   box.appendChild(n);return;
  }
  var h=document.createElement('div');h.className='tzh';
  h.textContent='中文译文';
  box.appendChild(h);
  function row(k,v){
   if(!v){return;}
   var d=document.createElement('div');d.className='tr';
   var b=document.createElement('b');b.textContent=k+'：';
   var s=document.createElement('span');s.textContent=v;
   d.appendChild(b);d.appendChild(s);box.appendChild(d);
  }
  row('标题',t.title_zh);row('摘要',t.abstract_zh);
  if(kws.length){row('关键词',kws.join(' / '));}
 }
 btn.addEventListener('click',function(){
  zh=!zh;btn.textContent=zh?'原文':'中文';render();
 });
})();
</script>
<div id="citepop"><div id="citepoptitle">原图块定位</div><svg id="citesvg" preserveAspectRatio="xMidYMid meet"></svg></div>
</body></html>"""

def _dice_verdict(d):
    """dice 值配色结论(深色遮罩底色上的可读色)。"""
    if d >= 0.95:
        return "<span style='color:#34d399'>%.2f 一致</span>" % d
    if d >= 0.8:
        return "<span style='color:#fbbf24'>%.2f 小分歧</span>" % d
    return "<span style='color:#f87171'>%.2f 离群</span>" % d


def _token_diff(main, ch):
    """数字/西文词对比(语言无关裁决, 不懂韩文也能判读): 返回差异描述或 None。
    剥离 HTML 标签(sub/sup 等)后取数字/西文词, 集合差集去重(计数差一般不影裁决)。"""
    tok = lambda s: set(re.findall(r"[0-9]+(?:[.,][0-9]+)*|[A-Za-z]+",
                                   _fold_sym(re.sub(r"<[^>]+>", " ", s or ""))))
    a, b = tok(main), tok(ch)
    if a == b:
        return None
    parts = []
    if a - b:
        parts.append("仅主读法有: " + " ".join(sorted(a - b)[:12]))
    if b - a:
        parts.append("仅本渠道有: " + " ".join(sorted(b - a)[:12]))
    return " ｜ ".join(parts)


def _char_diff(main, ch):
    """主读法 vs 本渠道读法的逐字 diff(比较口径: 符号折叠+剥空白, 故剩余差异=真字符差异)。
    返回 HTML: 一致部分原样, 主有本无标红删除线(漏), 本渠道多出/不同标绿(多/异)。
    完全一致返回 None。"""
    import difflib
    a = re.sub(r"\s+", "", _fold_sym(main))
    b = re.sub(r"\s+", "", _fold_sym(ch))
    if not b or a == b:
        return None
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(html.escape(a[i1:i2]))
        elif op == "replace":
            out.append('<span class="df del">%s</span><span class="df add">%s</span>'
                       % (html.escape(a[i1:i2]), html.escape(b[j1:j2])))
        elif op == "delete":
            out.append('<span class="df del">%s</span>' % html.escape(a[i1:i2]))
        else:
            out.append('<span class="df add">%s</span>' % html.escape(b[j1:j2]))
    s = "".join(out)
    return s if len(s) <= 6000 else None  # 过长(表格html等)不回溯, 退回预览


_UNI_CN = {"none": "一致", "read": "读法分歧", "split": "拆分分歧", "merge": "合并分歧",
           "coverage": "覆盖缺失", "type": "类型分歧", "xpage": "跨页涉入"}

def _unified_group_panes(u, chs):
    """unified 对象的差异遮罩: ([原图栏总览, 各渠道栏...], 眼色级别)。
    与 _cmp_group_masks 同构(4 pane 对齐 .pmask), 前端显隐/钉住逻辑零改动。"""
    conf, div = u["confidence"], u["divergence"]
    lvl = "lc" if div["kind"] == "coverage" else {"mid": "lm", "low": "ll"}.get(conf["level"], "lm")
    rd = {r["ch"]: r for r in u["readings"]}
    rows = []
    for c in chs:
        if c in u["members"]:
            us = u["members"][c]
            nch = sum(len(re.sub(r"\s+", "", m.get("text") or "")) for m in us)  # 非空白字符数(空格风格不干扰漏字判断)
            # members 有该渠道但 readings 缺记录(如 u5_9: 三家成员齐全, readings 只有 dots), 退化为无标记
            mark = " ".join((rd.get(c) or {}).get("flags") or []) or "-"
            rows.append("<tr><td><i class='dot %s'></i>%s</td><td>✓ %s×%d</td><td>%d</td><td>%s</td></tr>"
                        % (_CMP_DOT[c], _CMP_CN[c], us[0]["cat"], len(us), nch, mark))
        else:
            rows.append("<tr class='miss'><td><i class='dot %s'></i>%s</td><td colspan=3>✗ 未识别此区域</td></tr>"
                        % (_CMP_DOT[c], _CMP_CN[c]))
    pane0 = ("<h5>统一对象 %s ｜ %s · %s · %s</h5><table><tr><th>渠道</th><th>在场</th><th>字符</th><th>标记</th></tr>%s</table>"
             "<p class='fl'>分歧 <b>%s</b>: %s</p><p class='fl'>置信依据: %s</p>%s"
             % (u["uid"], u["type"], conf["level"], _UNI_CN.get(div["kind"], div["kind"]), "".join(rows),
                div["kind"], html.escape(div.get("detail", "")), html.escape(conf.get("basis", "")),
                ('<p class="pm">主读法:</p>%s' % _cmp_preview(u.get("main_text") or "")) if u.get("main_text") else ""))
    panes = [pane0]
    for c in chs:
        head = "<h5>%s 视角</h5>" % _CMP_CN[c]
        if c not in u["members"]:
            panes.append(head + "<p class='miss'>✗ 本渠道未识别到此区域（另两家有）→ coverage 分歧，"
                                "待人工确认是漏检还是别家误检</p>")
            continue
        r = rd.get(c) or {}
        filled = (r.get("text") or "").strip()
        show_pv = (not filled) or (r.get("dice", 1.0) < 0.95) or bool(r.get("flags"))
        if not filled:
            verdict = "空文本块"
        else:
            verdict = "dice " + _dice_verdict(r.get("dice", 0.0))
        # 成员块列表(split/merge 时尤其关键: 各家切成几块、每块什么是人工要看的证据)
        mrows = []
        for m in u["members"][c]:
            mt = (m.get("text") or "").strip()
            mrows.append("<tr><td>%s</td><td class=t>%s</td></tr>" % (
                m.get("cat", "?"),
                html.escape((re.sub(r"\s+", " ", mt)[:60]) if mt else ("（空）" if m.get("cat") != "Picture" else "（图区）"))))
        body = "<p>%s ｜ %s</p><table class=umt>%s</table>" % (
            verdict,
            ("flags: " + " ".join(r.get("flags") or [])) if r.get("flags") else "无标记",
            "".join(mrows))
        # 自动修复读法(渠道内缺陷已机械修复: 溢出裁剪/组内去重; 原文留档成员表)
        if r.get("text_fixed"):
            body += ("<p class='pm'>✅ 自动修复读法（溢出裁剪/组内去重，确认后可代替原文使用；原样见成员表）:</p>%s"
                     % _cmp_preview(r["text_fixed"]))
        # 数字/西文词对比(语言无关): 不懂韩文也能裁决的差异
        td = _token_diff(u.get("main_text") or "", r.get("text") or "") if filled else None
        if td:
            body += "<p class='pm'>数字/西文词对比（不懂韩文也能裁决）: %s</p>" % html.escape(td)
        # 逐字 diff(用户核心诉求: 渠道间字符差异/错漏的直接视图)优先于文本预览
        dfx = _char_diff(u.get("main_text") or "", r.get("text") or "") if filled else None
        if dfx:
            body += ("<p class='pm'>与主读法逐字 diff（口径: 符号折叠+去空白；"
                     "<span class='df del'>红删=主有本无(漏)</span>／<span class='df add'>绿增=本渠道多/异</span>）:</p>"
                     "<div class='pv dfx'>%s</div>") % dfx
        elif show_pv:
            body += _cmp_preview(r.get("text") or "")
        caps = [m.get("cap") for m in u["members"][c] if m.get("cap")]
        if caps:
            body += "<p class='pm'>题注: %s</p>" % html.escape("\n".join(caps)[:120])
        panes.append(head + body)
    return panes, lvl



def _meta_evidence_finder(unified_pages):
    """题录字段 -> 原文块 uid 的回找器(2026-11-26 移植上游 11-18)。

    抽取器给的 uid 只覆盖"字段由某块直接抽出"的情形; 合并块/竖排重排/规范化之后
    常有字段有值却没 uid(查看器里点了没反应的死行)。这里按文本在 unified 里反查:
    全角半角与标点先 fold 掉再比, 长值用 12 字滑窗按 85% 命中率判同。
    返回 find(value, page=None) -> uid; find.span 处理页码这类 "400-404" 的区间值。
    """
    import unicodedata
    blocks = []

    def fold(value):
        value = unicodedata.normalize("NFKD", str(value or "").lower())
        value = "".join(c for c in value if not unicodedata.combining(c))
        return re.sub(r"[\W_]+", "", value, flags=re.UNICODE)

    for pno, units in (unified_pages or {}).items():
        for u in units or []:
            text = (u.get("main_text") or "").strip()
            if u.get("uid") and text:
                blocks.append({"uid": u["uid"], "page": pno + 1, "text": fold(text),
                               "raw": text, "type": u.get("type")})
    if not blocks:
        return None

    def find(value, page=None):
        needle = fold(value)
        if len(needle) < 4:
            return None
        ordered = sorted(blocks, key=lambda b: 0 if page and b["page"] == page else 1)
        needles = [needle]
        if ":" in str(value or ""):
            tail = fold(str(value).split(":", 1)[1])
            if len(tail) >= 4 and tail != needle:
                needles.append(tail)
        for b in ordered:
            if any(n in b["text"] for n in needles):
                return b["uid"]
        if len(needle) <= 16:
            prefix = needle[:12]
            for b in ordered:
                if prefix in b["text"]:
                    return b["uid"]
            return None
        width = 12
        windows = [needle[i:i + width] for i in range(len(needle) - width + 1)]
        for b in ordered:
            hits = sum(1 for w in windows if w in b["text"])
            if hits / float(len(windows)) >= 0.85:
                return b["uid"]
        return None

    def span(value):
        direct = find(value)
        if direct:
            return direct
        m = re.fullmatch(r"\s*(\d+)\s*[-–—]\s*(\d+)\s*", str(value or ""))
        if not m:
            return None
        start = m.group(1)
        for b in blocks:
            if b["page"] == 1 and b["text"] == start:
                return b["uid"]
        for b in blocks:
            if b["page"] == 1 and len(b["raw"]) <= 100 \
                    and re.search(r"(?<!\d)%s(?!\d)" % re.escape(start), b["raw"]):
                return b["uid"]
        return None

    find.span = span
    return find


def _evidence_key(kind, item):
    text = item.get("raw") or item.get("sentence") or item.get("title") or ""
    return hashlib.sha256((kind + "\0" + text).encode("utf-8")).hexdigest()[:16]


def _evidence_member_box(u, item):
    target = item.get("raw") or item.get("title") or ""
    target_fold = re.sub(r"\s+", "", _fold_sym(target)).casefold()
    exact = []
    for members in (u.get("members") or {}).values():
        for member in members:
            text_fold = re.sub(r"\s+", "", _fold_sym(member.get("text") or "")).casefold()
            if target_fold and target_fold in text_fold and member.get("box"):
                exact.append(member["box"])
    if exact:
        return min(exact, key=lambda b: max(0, b[2] - b[0]) * max(0, b[3] - b[1]))
    best, score = None, 0.0
    for members in (u.get("members") or {}).values():
        for member in members:
            if not member.get("box"):
                continue
            value = _gdice(target, member.get("text") or "")
            if value > score:
                best, score = member["box"], value
    return best if best is not None and score >= 0.5 else u["box"]


def _cspan_sentence_groups(cspans):
    """按(页, 块, 句)把引文 span 归组, 供每页引文句展示。"""
    groups = {}
    for span in cspans:
        key = (span.get("page"), span.get("uid"), span.get("sentence") or "")
        groups.setdefault(key, []).append(span)
    return list(groups.values())


def _cite_row(group, refs):
    """一组同(页,块,句)的 citation_spans -> 一行索引/CSV 数据。

    同一句里 `^1`、`1`、`^2` 等会被 cspan 拆成多个 span；这里按句聚合，
    引文串/回链目标取并集去重，避免同一句在索引里重复出现。
    """
    first = group[0]
    cites, links = [], []
    seen_cite, seen_link = set(), set()
    for s in group:
        ct = (s.get("citation_text") or "").strip()
        if ct and ct not in seen_cite:
            seen_cite.add(ct)
            cites.append(ct)
        for l in (s.get("linked_refs") or []):
            r = refs.get(l.get("uid")) or {}
            num = l.get("num") if l.get("num") is not None else (r.get("num") if r.get("num") is not None else l.get("index"))
            key = (l.get("uid"), num)
            if key in seen_link:
                continue
            seen_link.add(key)
            links.append({"num": "" if num is None else str(num),
                          "title": (r.get("title") or "").strip()})
    linked_confs = [s.get("confidence") for s in group if s.get("linked_refs")]
    if not links:
        conf = "unlinked"
    elif "exact" in linked_confs:
        conf = "exact"
    elif "partial" in linked_confs:
        conf = "partial"
    else:
        conf = "exact"
    return {
        "page": first.get("page") or 0,
        "uid": first.get("uid") or "",
        "sentence": " ".join((first.get("sentence") or "").split()),
        "cites": "; ".join(cites),
        "links": links,
        "confidence": conf,
        "unlinked": 0 if links else 1,
    }


def _cite_index_json(meta):
    """全文档引文索引载荷: [page, uid, 回链目标, 句片段, 引文串, confidence, 未回链?]。

    只读 meta["citation_spans"] 与 meta["references"], 供 viewer_compare 纯前端渲染。
    """
    if not meta:
        return "[]"
    refs = {r.get("uid"): r for r in (meta.get("references") or []) if r.get("uid")}
    rows = []
    for group in _cspan_sentence_groups(meta.get("citation_spans") or []):
        r = _cite_row(group, refs)
        names = ["%s %s" % (l["num"], l["title"][:36]) for l in r["links"]]
        rows.append([r["page"], r["uid"], "; ".join(names), r["sentence"][:90],
                     r["cites"], r["confidence"], r["unlinked"]])
    rows.sort(key=lambda x: (x[0], x[1]))
    return json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")


def _load_translated(path):
    """读 metadata_translated.json(WorkBuddy 契约); 缺失/损坏返回 None, 不抛错。"""
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _trans_data_json(tr):
    """译文载荷: 只取契约字段, 供前端切换; 无译文返回 {}。"""
    if not isinstance(tr, dict):
        return "{}"
    out = {"status": tr.get("status") or "unavailable",
           "title_zh": tr.get("title_zh") or "",
           "abstract_zh": tr.get("abstract_zh") or "",
           "keywords_zh": tr.get("keywords_zh") or []}
    return json.dumps(out, ensure_ascii=False).replace("</", "<\\/")


def _review_index_json(meta):
    """复核队列: 只列必需实体的缺失/低置信/未回链，供快速定位。

    row = [page, uid, field_label, value, issue, severity]
    """
    if not meta:
        return "[]"
    rows = []

    def add(page, uid, field, value, issue, sev):
        rows.append([page or 0, uid or "", field, (value or "")[:80], issue, sev])

    required = [("title", "标题"), ("keywords", "关键词"), ("abstract", "摘要"),
                ("authors", "作者"), ("affiliations", "机构"), ("journal", "期刊"),
                ("year", "出版年"), ("volume", "卷"), ("issue", "期"),
                ("pages", "页码")]
    for key, label in required:
        obj = meta.get(key)
        if key == "keywords":
            if not (obj or []) and not (meta.get("keywords_en") or []):
                add(1, "", label, "", "缺失", "high")
            continue
        if key in ("authors",):
            val = obj or []
            if not val:
                add(1, "", label, "", "缺失", "high")
            continue
        if key == "affiliations":
            val = obj or []
            if not val:
                add(1, "", label, "", "缺失", "high")
            continue
        if not isinstance(obj, dict) or not obj.get("value"):
            add(1, "", label, "", "缺失", "high")
            continue
        if obj.get("confidence") == "low":
            add(obj.get("page"), obj.get("uid"), label, str(obj.get("value")), "低置信", "mid")

    refs = meta.get("references") or []
    if not refs:
        add(1, "", "参考文献", "", "缺失", "high")
    else:
        for r in refs:
            if not r.get("title") or not (r.get("authors_raw") or r.get("authors")):
                add(r.get("page"), r.get("uid"), "参考文献",
                    str(r.get("title") or ""), "题名/作者缺失", "mid")

    for group in _cspan_sentence_groups(meta.get("citation_spans") or []):
        if not any(s.get("linked_refs") for s in group):
            s = group[0]
            add(s.get("page"), s.get("uid"), "引文句",
                (s.get("citation_text") or s.get("sentence") or ""), "未回链", "mid")

    rows.sort(key=lambda x: (x[5] != "high", x[0], x[1]))
    return json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")


def _cite_export_btn(meta):
    """引文索引「导出 CSV」按钮: 全量 cspan, 空 cspan 时 disabled。

    列: page,uid,confidence,citation_text,sentence,linked_nums,linked_titles,unlinked
    """
    refs = {r.get("uid"): r for r in ((meta or {}).get("references") or []) if r.get("uid")}
    rows = []
    for group in _cspan_sentence_groups((meta or {}).get("citation_spans") or []):
        r = _cite_row(group, refs)
        rows.append([r["page"], r["uid"], r["confidence"], r["cites"], r["sentence"],
                     ";".join(l["num"] for l in r["links"]),
                     ";".join(l["title"] for l in r["links"]),
                     r["unlinked"]])
    dis = "" if rows else " disabled"
    doc = html.escape(str((meta or {}).get("doc") or ""), quote=True)
    data = html.escape(json.dumps(rows, ensure_ascii=False), quote=True)
    return ('<button type="button" id="citecsv" data-doc="%s" data-cite="%s"%s'
            ' onclick="citeExport(this)" title="导出本篇全部引文(csv)">导出 CSV</button>'
            % (doc, data, dis))


# ============ 日文元数据面板(2026-11-12, T-20261112-TRAE-VIEWER) ============
# 只做展示层: 字段标签双语化 + 字段级“待复核”提示。不改 metadata.json schema、不写后端数据;
# 韩文/中文文献(_meta_is_ja 为 False)的文案与行序保持原样。
_META_LABELS = {
    "title": (u"标题", u"日文标题 · 標題"),
    "title_en": (u"标题(英)", u"英文标题 · Title"),
    "authors": (u"作者", u"作者 · 著者"),
    "affiliations": (u"机构", u"机构 · 機関"),
    "abstract": (u"摘要(韩)", u"日文摘要 · 要旨"),
    "abstract_en": (u"摘要(英)", u"英文摘要 · Abstract"),
    "journal": (u"期刊", u"期刊 · 誌名"),
    "journal_en": (u"期刊(英)", u"期刊(英) · Journal"),
    "year": (u"年", u"年 · 発行年"),
    "volume": (u"卷", u"卷 · 巻"),
    "issue": (u"期", u"期 · 号"),
    "pages": (u"页", u"页码 · 頁"),
    "keywords": (u"关键词", u"关键词 · キーワード"),
    "keywords_en": (u"关键词(英)", u"关键词(英) · Keywords"),
    "references": (u"参考文献", u"参考文献 · 文献"),
    "footnote": (u"脚注", u"脚注"),
}
_KW_LINE = re.compile(u"^\\s*key\\s*words?\\b", re.I)   # 关键词行被误抽成英文标题
_EN_AFFIL = re.compile(u"\\b(?:University|College|Institute|Laborator(?:y|ies)|Department|Dept\\.?|"
                       u"School|Hospital|Center|Centre|Faculty|Clinic|Foundation)\\b", re.I)
_JP_SECTION_WORDS = (u"はじめに", u"おわりに", u"対象と方法", u"対象および方法", u"まとめ")


# 2026-12-07[T-20261207-GUI-FIELD-SOURCE] 卷/期来源标签：把 confidence.source / audit.volume_source
# 翻成中文并上色；文件名来源额外标注「非 OCR」（那是从 doc id 反推的，不是从页面上读到的）。
_SRC_ZH = {"header_bare": ("页眉(OCR)", "ocr"), "filename": ("文件名·非OCR", "file"),
           "tongkwan_issue": ("通巻号", "tk"), "ledger": ("同刊账本", "ledger"),
           "regex": ("正则", "regex"), "none": ("未取到", "none")}


def _src_badge(k, f, iss):
    """字段来源徽标 + 卷/期冲突角标。只在 卷/期 上挂（其它字段来源已由 confidence.level 表达）。"""
    def esc(x):
        return html.escape(str(x if x is not None else ""), quote=True)
    if k not in ("volume", "issue"):
        return ""
    src = (((f.get("confidence") or {}).get("source")) or "").strip()
    if not src:
        src = (iss.get("volume_source") if k == "volume" else "") or "none"
    zh, cls = _SRC_ZH.get(src, (src, "regex"))
    tip = u"字段来源：%s" % zh
    if src == "filename":
        tip += u"（非 OCR：由文件名/doc id 反推，未在页面上读到）"
    out = '<span class="mfsrc %s" title="%s">%s</span>' % (cls, esc(tip), esc(zh))
    if k == "volume" and iss.get("volume_conflict"):
        c = iss["volume_conflict"] or {}
        out += ('<span class="mfconf" title="卷号冲突：%s 组给出 %s（%s 页支持），已选 %s（来自 %s）">⚠ 冲突</span>'
                % (esc(str(c.get("from"))), esc(str(c.get("value"))), esc(str(c.get("pages"))),
                   esc(str(c.get("chosen"))), esc(str(c.get("chosen_from")))))
    if k == "issue":
        if iss.get("issue_dropped_same_as_volume") is not None:
            out += ('<span class="mfconf" title="期号 %s 与卷号同值，判为通巻号，已从「期」剔除">⚠ 期=卷</span>'
                    % esc(str(iss.get("issue_dropped_same_as_volume"))))
        if iss.get("issue_from_tongkwan") is not None:
            out += ('<span class="mfsrc tk" title="期号取自通巻号 %s">通巻</span>'
                    % esc(str(iss.get("issue_from_tongkwan"))))
    return out


def _meta_is_ja(meta):
    """日文正文判定(只决定面板文案/警告是否启用): 标题/摘要/关键词出现假名即视为日文。
    韩文(谚文)/中文(纯汉字)文献不会命中, 面板保持原有行为。

    2026-11-20: keywords_source == "auto" 的自动词不计入——ja_keywords 用日文分词
    会给非日文文献产出片假名规范形(フランス/ヒストリー), 若把它当证据, 法语/俄语
    文献会被自证成日文(ru01/fr01 实证)。

    同日: 作者名、机构名、期刊名不再作为正文语言证据。日本期刊上的英文论文
    常带日文作者/机构/刊名, 若计入会让整篇英文论文显示成“日文标题/日文摘要”。
    正文语言只取标题、摘要和作者关键词; 纯汉字日文题名且无摘要时仍会漏判,
    这是已知边界, 由 `looks_japanese`/数据层语言字段后续补强。"""
    from metapy.common import _JP_KANA_RE
    if _JP_KANA_RE.search(str((meta.get("title") or {}).get("value") or "")):
        return True
    parts = []
    for k in ("title_en", "abstract", "abstract_en"):
        parts.append(str((meta.get(k) or {}).get("value") or ""))
    if meta.get("keywords_source") != "auto":
        parts.extend(str(x) for x in (meta.get("keywords") or []))
    parts.extend(str(x) for x in (meta.get("keywords_en") or []))
    return len(_JP_KANA_RE.findall("".join(parts))) >= 3


def _meta_is_ko(meta):
    """韩文文献判定: 题录/摘要/关键词出现谚文即视为韩文(仅用于选择中文标签文案)。"""
    parts = []
    for k in ("title", "title_en", "journal", "journal_en", "abstract", "abstract_en"):
        parts.append(str((meta.get(k) or {}).get("value") or ""))
    if meta.get("keywords_source") != "auto":
        parts.extend(str(x) for x in (meta.get("keywords") or []))
    body = "".join(parts)
    return sum(1 for c in body if "\uac00" <= c <= "\ud7af") >= 3


def _meta_labels(ja, ko=False):
    """字段标签: 非日文只给中文原标签; 日文给“中文 · 日文”双语。
    ko=False 时把「摘要(韩)」降为中性「摘要」——法/俄/英文献原先会顶着“韩”字样。"""
    L = {k: (v[1] if ja else v[0]) for k, v in _META_LABELS.items()}
    if not ja and not ko:
        L["abstract"] = u"摘要"
    return L


def _meta_warnings(meta, ja):
    """字段级“待复核”提示(只提示, 不改数据): {字段名: [文案]}。
    仅日文文献启用——韩文/中文文档的元数据面板不新增任何提示。"""
    w = {}
    if not ja:
        return w
    from metapy.common import _JP_KANA_RE, JP_SECTION_TAG

    def add(k, msg):
        w.setdefault(k, []).append(msg)

    if not str((meta.get("abstract") or {}).get("value") or "").strip():
        add("abstract", u"日文摘要未抽取/原文无")
    abe = str((meta.get("abstract_en") or {}).get("value") or "").strip()
    if abe:
        affs = [str(x or "") for x in (meta.get("affiliations") or [])]
        if _JP_KANA_RE.search(abe):
            add("abstract_en", u"疑似机构/非英文摘要(含假名)")
        elif any(_gdice(abe, a) >= 0.6 for a in affs if a):
            add("abstract_en", u"疑似机构/非英文摘要(与机构高度相似)")
        elif len(abe) <= 160 and len(abe.split()) <= 20 and _EN_AFFIL.search(abe):
            add("abstract_en", u"疑似机构/非英文摘要(机构名样式)")
    if _KW_LINE.match(str((meta.get("title_en") or {}).get("value") or "")):
        add("title_en", u"疑似关键词行")
    aus = meta.get("authors") or []
    if not aus:
        add("authors", u"作者可能异常: 未抽取到作者")
    else:
        bad = [a.get("name") for a in aus
               if JP_SECTION_TAG.match((a.get("name") or "").strip())
               or any(s in (a.get("name") or "") for s in _JP_SECTION_WORDS)]
        if bad:
            add("authors", u"作者可能异常: 混入章节词 %s" % u"、".join(str(x) for x in bad[:3]))
    return w


def _wbadge(msgs):
    """“待复核”徽标 + 提示文案(hover 同文案); 无提示返回空串。"""
    if not msgs:
        return ""
    return ('<span class="mfwarn" title="%s">待复核</span><span class="mfwnote">%s</span>'
            % (html.escape(u"；".join(msgs), quote=True), html.escape(u"；".join(msgs))))


def _meta_longtext(text, limit, esc):
    """长字段不再硬截断(2026-11-23, T-20261123-VIEWER-TRUNC)。

    旧实现 title[:90]/[:120]、affiliations[:110]/[:160] 会把长题名/长机构串直接
    切没, 看起来像"没抽全"。现在: limit 以内全显; 超过则给可展开全文,
    摘要里明确标注"全文 N 字", 不再无声丢字。
    """
    text = str(text or "")
    if len(text) <= limit:
        return esc(text)
    return ('<details class="mfd"><summary>%s…(全文 %d 字, 点击展开)</summary>'
            '<div class="mft">%s</div></details>' % (esc(text[:limit]), len(text), esc(text)))


# ==================== ner_lite 实体(2026-11-26 从上游移植) ====================

_NER_KIND_ZH = {"funding": u"基金", "software": u"软件", "dataset": u"数据集", "org": u"机构"}
_ANN_ZH = {"multi_block": u"多块", "multi_occurrence": u"块内多次", "extended": u"已外延",
           "cross_block": u"跨块", "mention_in_biblio_footnote": u"著录脚注提及"}


def ner_lite_path(doc_dir, out_root=None):
    """ner_lite 产物路径(唯一实现在 qc.ner_lite_file: 嵌套优先、扁平兜底)。
    保留本别名以免调用方到处 import qc; 解析规则只有一份。"""
    return qc.ner_lite_path(doc_dir, out_root)


def _load_ner_lite(out_fp):
    """读 ner_lite 实体, 索引 {页1基: {uid: [条目]}}。文件缺失/损坏 = 无实体(None)。"""
    doc_dir = os.path.dirname(os.path.abspath(out_fp))
    recs = qc.ner_lite_records_at(doc_dir)
    idx = {}
    for r in recs:
        for loc in r.get("locations") or []:
            for s in loc.get("segments") or []:
                if not s.get("uid"):
                    continue
                idx.setdefault(s.get("page"), {}).setdefault(s["uid"], []).append({
                    "kind": r.get("kind"), "name": r.get("name_model"),
                    "slice": s.get("slice"), "ann": r.get("annotations") or []})
    return idx or None


def _entity_cell(by_uid):
    """ner_lite 实体面板: kind 徽标 + 名称 + 原文切片 + 批注; 行点击沿用 .mf[data-u] 定位闪块。"""
    if not by_uid:
        return ""
    esc = lambda s: html.escape(str(s if s is not None else ""), quote=False)
    rows = []
    for uid, items in sorted(by_uid.items(), key=lambda kv: str(kv[0])):
        for it in items:
            ann = u"".join('<span class="mftag">%s</span>' % esc(_ANN_ZH.get(a, a))
                           for a in it["ann"])
            inner = ("<b>%s</b> %s <span class=\"esl\">%s</span>%s"
                     % (esc(_NER_KIND_ZH.get(it["kind"], it["kind"])),
                        esc(it["name"]), esc((it["slice"] or u"")[:80]), ann))
            rows.append('<div class="mf mid" data-u="%s">%s%s</div>'
                        % (html.escape(str(uid), quote=True), '<i class="md"></i>', inner))
    if not rows:
        return ""
    return (u'<div class="pane meta ent"><div class="ptitle src">ner_lite 实体'
            u'（本页 · 点击行=定位源块）</div>%s</div>' % u"".join(rows))


def _entity_counts(ents):
    """实体清单用: {kind: 条数}。"""
    c = {}
    for _pg in (ents or {}).values():
        for _items in _pg.values():
            for _it in _items:
                c[_it.get("kind")] = c.get(_it.get("kind"), 0) + 1
    return c


def _meta_checklist(meta, ents, body_chars, presence=None):
    """16 类实体清单(2026-11-26 从上游移植): 分组一眼看全抽出/未抽。

    有 presence(qc.presence_of)时按四态出标记: ✓有 / ○原文献无 / ✗未抽到 / ?未检测;
    无 presence 时退回旧的 ✓/✗ 二态(兼容旧调用与归档预览)。
    口径全部取自 qc, 本函数不做第二套判断。
    """
    has = lambda v: bool(v and str(v).strip())
    kinds = _entity_counts(ents)

    if presence:
        P, A, M, U = qc.PRESENT, qc.ABSENT, qc.MISSING, qc.UNKNOWN
        # 脚注与引文句是两套引证体系(二存一): 用引文句时, 脚注"原文无"是正常体例
        foot = P if meta.get("footnote_refs") else (
            A if presence.get("citation_spans") == P else presence.get("citation_spans", M))
        items = [
            ("题录", [("标题", presence.get("title")), ("作者", presence.get("authors")),
                      ("机构", presence.get("affiliations"))]),
            ("来源", [("期刊", presence.get("journal")), ("出版年", presence.get("year")),
                      ("卷", presence.get("volume")), ("期", presence.get("issue")),
                      ("页码", presence.get("pages"))]),
            ("内容", [("关键词", presence.get("keywords")), ("摘要", presence.get("abstract")),
                      ("正文", presence.get("body"))]),
            ("引证", [("脚注", foot), ("引文句", presence.get("citation_spans"))]),
            ("文献", [("参考文献", presence.get("references"))]),
            ("实体", [("基金", presence.get("funding")), ("研究软件", presence.get("software")),
                      ("科学数据集", presence.get("datasets"))]),
        ]
        cells = ""
        for gname, grp in items:
            cells += '<span class="ckg">%s</span>' % gname
            cells += "".join('<span class="ck %s" title="%s">%s %s</span>'
                             % (viewer_state_cls(st), qc.PRESENCE_ZH.get(st, ""),
                                qc.PRESENCE_MARK.get(st, u"?"), name)
                             for name, st in grp)
        return cells

    groups = [
        ("题录", [("标题", has((meta.get("title") or {}).get("value"))),
                  ("作者", bool(meta.get("authors"))),
                  ("机构", qc.affiliation_present(meta, kinds.get("org", 0)))]),
        ("来源", [("期刊", has((meta.get("journal") or {}).get("value"))),
                  ("出版年", has((meta.get("year") or {}).get("value"))),
                  ("卷", has((meta.get("volume") or {}).get("value"))),
                  ("期", has((meta.get("issue") or {}).get("value"))),
                  ("页码", has((meta.get("pages") or {}).get("value")))]),
        ("内容", [("关键词", bool(meta.get("keywords") or meta.get("keywords_lines"))),
                  ("摘要", has((meta.get("abstract") or {}).get("value"))),
                  ("正文", body_chars >= 500)]),
        ("引证", [("脚注", bool(meta.get("footnote_refs"))),
                  ("引文句", bool(meta.get("citation_spans")))]),
        ("文献", [("参考文献", bool(meta.get("references")))]),
        ("实体", [("基金", kinds.get("funding", 0) > 0),
                  ("研究软件", kinds.get("software", 0) > 0),
                  ("科学数据集", kinds.get("dataset", 0) > 0)]),
    ]
    cells = ""
    for gname, items in groups:
        cells += '<span class="ckg">%s</span>' % gname
        cells += "".join('<span class="ck %s">%s %s</span>'
                         % ("ok" if ok else "no", u"✓" if ok else u"✗", name)
                         for name, ok in items)
    return cells


def viewer_state_cls(state):
    return {qc.PRESENT: "ok", qc.ABSENT: "abs", qc.MISSING: "no"}.get(state, "unk")


def viewer_state_mark(state):
    return qc.PRESENCE_MARK.get(state, u"?")


def _meta_cell(meta, pno, audit=None, choices=None, evidence=None):
    """metadata 面板(方案A): 只列落在本页(pno, 1 基)的字段——原图×本页字段对照。
    每行 lv 色条=置信, data-u=unified uid(点击钉住该块的证据遮罩/闪共识框)。
    evidence=_meta_evidence_finder 的结果: 字段没 uid 时按文本回找块;
    data-bx=[页0起,x1,y1,x2,y2] 时点击/悬停定位到**该字段自己的行**(如合并块内的单条作者),
    优先于整块定位。
    组: 题录(标题/作者/机构) → 摘要(折叠全文) → 文献(表格行 + 本页编号连续徽标)。
    §38 双读: review_comment 与编号连续徽标(L1)取自 audit sidecar(按 uid join, 产品 meta 只有 level/source)。
    批次4d: choices(out_llm_trial/_choice.json)=双渠道人工选择, 文献行尾回显徽标; 匹配优先级
    (kind,raw_head) 精确 → uid → index 兜底(兜底加 ? 提示漂移)——index 重跑即漂移, uid 有 §45 漂移前科。"""
    if not meta:
        return ""
    ja = _meta_is_ja(meta)
    L = _meta_labels(ja, (not ja) and _meta_is_ko(meta))
    W = _meta_warnings(meta, ja)
    lab_ref = u"本页参考文献 · 文献" if ja else u"本页文献"
    lab_ftn = u"本页脚注 · 脚注" if ja else u"本页脚注"
    grp = []

    def row(lv, uid, inner, box=None):
        u = ' data-u="%s"' % html.escape(str(uid or ""), quote=True) if uid else ""
        b = ' data-bx="%s"' % html.escape(",".join(str(float(x)) for x in box), quote=True) \
            if box and len(box) == 5 else ""
        return '<div class="mf %s"%s%s>%s</div>' % (lv, u, b, inner)

    def dot(lv):
        return '<i class="md"></i>'

    esc = lambda s: html.escape(str(s if s is not None else ""), quote=False)

    def _uid(value, current=None, page=None):
        """字段 uid 优先; 没有就按文本回找, 让"有值但没锚"的行也能点。"""
        return current or (evidence(value, page) if evidence else None)
    # 批次4d 双渠道选择映射(raw_head 优先, uid/index 兜底)
    ch_by_rh, ch_by_uid, ch_by_idx = {}, {}, {}
    for c in (choices or []):
        ch_by_rh[(c.get("kind"), c.get("raw_head"))] = c
        ch_by_uid.setdefault((c.get("kind"), c.get("uid")), c)
        ch_by_idx.setdefault((c.get("kind"), c.get("index")), c)
    # —— 题录 ——
    t = meta.get("title") or {}
    if t.get("value") and (t.get("page") or 1) == pno:
        _tfb = (t.get("confidence") or {}).get("source") == "title_en_fallback"
        grp.append(("题录", row("supp" if _tfb else (t.get("confidence") or {}).get("level", "mid"),
                                 _uid(t["value"], t.get("uid"), pno),
                                 dot(0) + ('<span class="msup">英文兜底</span> ' if _tfb else "")
                                 + "<b>%s</b> " % L["title"] + esc(t["value"]))))
    te = meta.get("title_en") or {}
    if te.get("value") and (te.get("page") or 1) == pno:
        _te_bad = _looks_like_author_line(te["value"])
        grp.append(("题录", row((te.get("confidence") or {}).get("level", "mid"),
                                 _uid(te["value"], te.get("uid"), pno),
                                 dot(0) + ('<span class="mauto">疑似作者行</span> ' if _te_bad else "")
                                 + "<b>%s</b> " % L["title_en"] + _wbadge(W.get("title_en"))
                                 + esc(te["value"]))))
    aus = [a for a in (meta.get("authors") or []) if (a.get("page") or 1) == pno]
    for _ai, a in enumerate(aus):
        nm = a.get("name") or ""
        if a.get("roman"):
            nm += " (%s)" % a["roman"]
        if a.get("role"):
            nm += " [%s]" % a["role"]
        af = a.get("affiliation") or ""
        _ab = a.get("box") or []
        _abox = [(a.get("page") or pno) - 1] + list(_ab) if len(_ab) == 4 else None
        # 一人一行: 合并块里每位作者各带自己的 box, 悬停/点击定位到自己那行(而不是整块)
        grp.append(("题录", row("mid", _uid(a.get("name"), a.get("uid"), pno),
                                 dot(0) + "<b>%s</b>" % L["authors"]
                                 + (_wbadge(W.get("authors")) if _ai == 0 else "")
                                 + "<table><tr><td>%s</td><td>%s</td></tr></table>" % (esc(nm), esc(af)),
                                 box=_abox)))
    affs = meta.get("affiliations") or []
    if pno == 1:
        for aff in affs:
            grp.append(("题录", row("mid", _uid(aff),
                                     dot(0) + "<b>%s</b> " % L["affiliations"] + esc(aff))))
    # 字段有值也不代表抽对: 作者 0 人(本页无行可挂)单独出一行“待复核”
    if pno == 1 and W.get("authors") and not (meta.get("authors") or []):
        grp.append(("题录", row("warn", None, dot(0) + "<b>%s</b> " % L["authors"]
                                 + _wbadge(W["authors"]))))
    # —— 摘要 ——
    # 摘要为空时没有行可挂: 第 1 页在组首补一行“待复核”(只提示, 不造数据)
    if pno == 1 and W.get("abstract") and not str((meta.get("abstract") or {}).get("value") or "").strip():
        grp.append(("摘要", row("warn", None, dot(0) + "<b>%s</b> " % L["abstract"]
                                 + _wbadge(W["abstract"]))))
    _abm = meta.get("abstract") or {}
    _ab_fb = bool(_abm.get("fallback")) or \
        ((_abm.get("confidence") or {}).get("source") == "abstract_en")
    for k, lab in (("abstract", L["abstract"]), ("abstract_en", L["abstract_en"])):
        f = meta.get(k) or {}
        if f.get("value") and (f.get("page") or 1) == pno:
            if k == "abstract" and _ab_fb:
                # 英文顶替: 主项写"原文献无", 不把英文摆到原文摘要的位置
                grp.append(("摘要", row("supp", None,
                                        dot(0) + "<b>%s</b> " % lab
                                        + '<span class="mftag">原文献无</span>'
                                        + '<span class="mfwnote">原文仅提供英文摘要，见下方补充</span>')))
                continue
            v = f["value"]
            inner = dot(0) + ("<b>%s</b>" % lab if k != "abstract_en"
                              else '<span class="msup">补充</span> <b>%s</b>' % lab) \
                + _wbadge(W.get(k)) + " "
            if len(v) > 140:
                inner += ('<details class="mfd"><summary>%s…(全文 %d 字)</summary>'
                          '<div class="mft">%s</div></details>' % (_texesc(v[:140]), len(v), _texesc(v)))
            else:
                inner += _texesc(v)
            grp.append(("摘要", row((f.get("confidence") or {}).get("level", "mid"),
                                    _uid(v, (f.get("confidence") or {}).get("uid_head"),
                                         f.get("page") or pno), inner)))
    # —— 文献(本页条目) + 脚注引文(本页, --stage frefs 独立键 footnote_refs) ——
    def _raw_head(s):
        from metapy.common import RAW_HEAD_LEN, _foldv
        return _foldv(s or "")[:RAW_HEAD_LEN]

    def _ref_rows(refs_list, au_map, kind):
        trs = []
        for r in refs_list:
            lv = (r.get("confidence") or {}).get("level", "low")
            au = "; ".join(r.get("authors") or [])
            au_d = esc(au)   # 横带宽列: 不再硬截, CSS 单行省略 + 行 tooltip
            if r.get("title"):
                ti = r["title"]
            elif kind == "fref":
                ti = r.get("raw") or "(无原文)"
            else:
                ti = "(未抽出)"
            tags = ""
            if r.get("grammar"):
                tags += '<span class="mftag">%s</span>' % esc(r["grammar"])
            if r.get("et_al"):
                tags += '<span class="mftag">et_al</span>'
            if r.get("notice_no"):
                tags += '<span class="mftag">Notice No.%s</span>' % esc(r["notice_no"])
            c = ch_by_rh.get((kind, _raw_head(r.get("raw")))) \
                or ch_by_uid.get((kind, r.get("uid"))) \
                or ch_by_idx.get((kind, r.get("index")))
            if c:
                pick = c.get("pick")
                other = c.get("llm_value") if pick == "regex" else c.get("regex_value")
                disp = u"已选LLM" if pick == "llm" else u"已选正则"
                if not ch_by_rh.get((kind, _raw_head(r.get("raw")))):
                    disp += "?"   # 兜底匹配(可能漂移)
                tip2 = html.escape(json.dumps(other, ensure_ascii=False)[:300], quote=True)
                tags += '<span class="mftag" title="舍弃值: %s">%s</span>' % (tip2, disp)
            if r.get("title"):
                ti_d = tags + _texesc(ti)
            elif kind == "fref":
                ti_d = tags + '<span class="mftag">脚注原文</span>' + _texesc(ti)
            else:
                ti_d = tags + "<span style='color:#dc2626'>%s</span>" % _texesc(ti)
            src_d = _texesc(r.get("source") or "")
            rc = (au_map.get(r.get("uid")) or {}).get("review_comment")
            tip = html.escape(("%s | %s | %s | %s%s%s" % (au, r.get("year") or "?",
                                                      r.get("title") or "", r.get("source") or "",
                                                      " | Notice No." + r["notice_no"] if r.get("notice_no") else "",
                                                      " | 复核: " + rc if rc else ""))[:400], quote=True)
            trs.append('<tr class="mf %s" data-u="%s" data-e="%s" title="%s"><td class="cnum"><i class="md"></i>#%s</td>'
                       "<td>%s</td><td class=\"cnum\">%s</td><td>%s</td><td>%s</td></tr>"
                       % (lv, html.escape(str(r.get("uid") or ""), quote=True), _evidence_key(kind, r), tip,
                          r.get("num") if r.get("num") is not None else "-",
                          au_d, esc(r.get("year") or "?"), ti_d, src_d))
        return trs

    def _refexp_btns(meta):
        """全库 refs 导出按钮(纯前端 CSV/BibTeX); 无 refs 时禁用。"""
        all_refs = meta.get("references") or []
        payload = html.escape(json.dumps(all_refs, ensure_ascii=False), quote=True)
        doc = esc(meta.get("doc") or "")
        dis = "" if all_refs else " disabled"
        return ('<span class="refexp"><button data-doc="%s" data-refs="%s"%s'
                ' onclick="refsExport(this,\'csv\')">导出 CSV</button>'
                '<button data-doc="%s" data-refs="%s"%s'
                ' onclick="refsExport(this,\'bib\')">导出 BibTeX</button></span>'
                % (doc, payload, dis, doc, payload, dis))

    au_by_uid = {x.get("uid"): x for x in (((audit or {}).get("references") or [])
                                            + ((audit or {}).get("footnote_refs") or []))}
    tbl_head = ('<table class="refs"><colgroup><col style="width:52px">'
                '<col style="width:20%"><col style="width:46px"><col>'
                '<col style="width:26%"></colgroup>')
    cspt_head = ('<table class="refs cspt"><colgroup><col style="width:52px">'
                 '<col style="width:20%"><col style="width:46px"><col>'
                 '<col style="width:26%"></colgroup>')
    refs = [r for r in (meta.get("references") or []) if r.get("page") == pno]
    if refs:
        val = (audit or {}).get("ref_validation") or {}
        seq_ok = (val.get("num_sequence") or {}).get("ok")
        badge = ""
        if seq_ok is not None:
            badge = '<span class="mbadge %s">编号连续%s</span>' % ("ok" if seq_ok else "bad",
                                                                    "✓" if seq_ok else "✗")
        grp.append(("文献%s" % badge,
                    dot(0) + '<b>%s %d 条</b>' % (lab_ref, len(refs))
                    + tbl_head + "".join(_ref_rows(refs, au_by_uid, "ref")) + "</table>"))
    fnrefs = [r for r in (meta.get("footnote_refs") or []) if r.get("page") == pno]
    if fnrefs:
        grp.append(("脚注",
                    dot(0) + '<b>%s %d 条(frefs)</b>' % (lab_ftn, len(fnrefs))
                    + tbl_head + "".join(_ref_rows(fnrefs, au_by_uid, "fref")) + "</table>"))
    # —— 行内引文句(--stage cspan): 同段同句合并展示; 引文高亮+对号徽标; hover=原图块框 ——
    cspans = [s for s in (meta.get("citation_spans") or []) if s.get("page") == pno]
    if cspans:
        def _hl_group(sent, spans):
            offsets = []
            for s in spans:
                off = s.get("offset") or []
                if len(off) == 2 and 0 <= off[0] < off[1] <= len(sent):
                    offsets.append((off[0], off[1]))
            merged = []
            for a, b in sorted(offsets):
                if merged and a < merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
                else:
                    merged.append((a, b))
            out, cursor = [], 0
            for a, b in merged:
                out.extend((_texesc(sent[cursor:a]), "<mark>", _texesc(sent[a:b]), "</mark>"))
                cursor = b
            out.append(_texesc(sent[cursor:]))
            return "".join(out)
        ref_by_idx = {i: r for i, r in enumerate(meta.get("references") or [])}
        kind_tag = {"narrative": u"名字+年", "parenthetical": u"括号", "numeric": u"数字"}
        lv_map = {"exact": "high", "partial": "mid", "unlinked": "low"}
        lv_rank = {"high": 0, "mid": 1, "low": 2}
        crows = []
        groups = _cspan_sentence_groups(cspans)
        for group in groups:
            first = group[0]
            sent = first.get("sentence") or ""
            kinds = list(dict.fromkeys(s.get("kind") or "?" for s in group))
            confs = list(dict.fromkeys(s.get("confidence") or "" for s in group))
            levels = [lv_map.get(s.get("confidence"), "mid") for s in group]
            level = max(levels, key=lambda lv: lv_rank[lv])
            links, seen = [], set()
            for s in group:
                for lr in s.get("linked_refs") or []:
                    idx = lr.get("index")
                    if idx in seen:
                        continue
                    seen.add(idx)
                    tgt = ref_by_idx.get(idx)
                    if tgt is not None:
                        links.append("<span class=mftag>→ #%s %s</span>" % (
                            tgt.get("num") if tgt.get("num") is not None else "-",
                            esc((tgt.get("title") or "(未抽出)")[:38])))
            tip = html.escape(("%s | %s" % (sent, "/".join(confs)))[:400], quote=True)
            kind_s = "/".join(kind_tag.get(k, k) for k in kinds)
            conf_s = "".join('<span class="mftag">%s</span>' % esc(c) for c in confs)
            crows.append('<tr class="mf %s" data-u="%s" title="%s"><td class="cnum">'
                         '<i class="md"></i>%s</td><td colspan="3">%s%s</td><td>%s</td></tr>'
                         % (level, html.escape(str(first.get("uid") or ""), quote=True), tip,
                            esc(kind_s), conf_s, _hl_group(sent, group), "".join(links)))
        units = ('<span class="mftag">%d 处引文</span>' % len(cspans)
                 if len(groups) != len(cspans) else "")
        grp.append(("引文句",
                    dot(0) + '<b>本页引文句 %d 条(cspan)</b>' % len(groups) + units
                    + cspt_head + "".join(crows) + "</table>"))
    if not grp:
        return ""
    out, last = [], None
    for gname, html_s in grp:
        if gname != last:
            out.append('<div class="mfg"><div class="mfh">%s</div>' % gname)
            last = gname
        out.append(html_s)
    out.append("</div>" * len({g[0] for g in grp}))
    return '<div class="pane meta"><div class="ptitle src">metadata（本页字段 · 点击行=看证据）</div>' \
           '<div class="mfw">%s</div><div class="pmask"></div></div>' % "".join(out)


def _meta_overview(meta, audit=None, evidence=None, ents=None, body_chars=0, presence=None):
    """metadata 总览横带(只挂第 1 页 section): 16 类实体清单 + 全部抽取字段一览——题录/来源
    (期刊年卷期页)/关键词/摘要(折叠全文)/三类大列表计数(refs/frefs/cspan 全库分布+徽标,
    不展开, 明细在每页横带)。

    2026-11-26 移植上游: 首行加「实体清单」(16 类 ✓/✗), ents=ner_lite 索引、body_chars=正文
    总字符(qc.body_text_chars 同口径)。清单只回答"有没有", 不回答"对不对"——后者归 qc 三态。
    有 uid 的字段行保留 data-u, 点击=钉第 1 页该块证据(与每页横带同一机制);
    evidence 在字段没 uid 时按文本回找(卷/期/页这类常由合并块或规范化产出, 原先点了没反应)。"""
    import collections
    if not meta:
        return ""
    ja = _meta_is_ja(meta)
    L = _meta_labels(ja, (not ja) and _meta_is_ko(meta))
    W = _meta_warnings(meta, ja)
    esc = lambda s: html.escape(str(s if s is not None else ""), quote=False)

    def row(lv, uid, inner, box=None):
        u = ' data-u="%s"' % html.escape(str(uid), quote=True) if uid else ""
        b = ' data-bx="%s"' % html.escape(",".join(str(float(x)) for x in box), quote=True) \
            if box and len(box) == 5 else ""
        return '<div class="mf %s"%s%s>%s</div>' % (lv, u, b, inner)

    def dot():
        return '<i class="md"></i>'

    def _uid(value, current=None, page=1):
        """总览带挂在第 1 页: 字段本来就有 uid 的照旧(跨页也能点, 点击走 jumpToUid 翻页),
        没有时按文本回找, 优先第 1 页的块。"""
        return current or (evidence(value, page) if evidence else None)

    def dist_text(cnt):
        return " / ".join("%s %d" % (k, cnt[k]) for k in ("high", "mid", "low") if cnt.get(k))

    def page_span(items):
        ps = sorted({(x.get("page") or 1) for x in items})
        return "第 %d-%d 页" % (ps[0], ps[-1]) if ps else ""

    grp = []
    # —— 16 类实体清单(2026-11-26 移植上游): 一眼看全 抽出/未抽, 口径与 qc 一致 ——
    grp.append(("实体清单", row("mid", None,
                                dot() + "<b>实体清单</b> " + _meta_checklist(meta, ents, body_chars,
                                                                            presence=presence)
                                + (u'<span class="ckl">✓有 ○原文献无 ✗未抽到 ?未检测'
                                   u'(不计准确率: ○ 与 ?)</span>' if presence else ""))))
    # —— 题录 ——
    def _p1_uid(f):
        """字段 evidence 在第 1 页才给锚(点击钉证据); 跨页字段维持原口径不给——
        首页 section 里没有它的眼/共识框, 钉不住, 不如不给。"""
        if (f.get("page") or 1) == 1:
            return _uid(f.get("value"), f.get("uid"), 1)
        return None

    def _pg_hint(f):
        return "" if (f.get("page") or 1) == 1 else '<span class="mftag">证据在第 %d 页</span>' % f["page"]

    t = meta.get("title") or {}
    if t.get("value"):
        # 英文题名兜底(title_en_fallback): 值能看, 但不是原文语种题名 —— 打标 + 降为补充行,
        # 清单里同时记"未抽到"(presence 口径), 不虚增标题命中率。
        _tfb = (t.get("confidence") or {}).get("source") == "title_en_fallback"
        grp.append(("题录", row("supp" if _tfb else (t.get("confidence") or {}).get("level", "mid"),
                                _p1_uid(t),
                                dot() + ('<span class="msup">英文兜底·非原文语种</span> ' if _tfb else "")
                                + "<b>%s</b> " % L["title"] + _pg_hint(t) + esc(t["value"]))))
    te = meta.get("title_en") or {}
    if te.get("value"):
        # 2026-11-26 用户定: 英文是补充项, 不与被抽语种题名平级 —— 弱化成可折叠补充行。
        # 旧产物里 title_en 可能是英文作者行(抽取层已修, 重跑前存量仍是旧值), 打标提示重跑。
        _te_bad = _looks_like_author_line(te["value"])
        grp.append(("题录", row("supp", _p1_uid(te),
                                 dot() + ('<span class="mauto">疑似作者行·待重抽</span> '
                                          if _te_bad else '<span class="msup">补充</span> ')
                                 + "<b>%s</b>" % L["title_en"]
                                 + _wbadge(W.get("title_en")) + " " + _pg_hint(te)
                                 + _meta_longtext(te["value"], 80, esc))))
    aus = meta.get("authors") or []
    for _ai, a in enumerate(aus):
        nm = a.get("name") or ""
        if a.get("roman"):
            nm += " (%s)" % a["roman"]
        if a.get("role"):
            nm += " [%s]" % a["role"]
        _ab = a.get("box") or []
        _abox = [(a.get("page") or 1) - 1] + list(_ab) if len(_ab) == 4 else None
        # 一人一行(合并块里整块 uid 相同, 只有 box 能区分是谁那行)
        grp.append(("题录", row("mid", _uid(a.get("name"), a.get("uid"), a.get("page") or 1),
                                 dot() + "<b>%s</b>" % (L["authors"] if _ai else
                                                        "%s %d 人" % (L["authors"], len(aus)))
                                 + (_wbadge(W.get("authors")) if _ai == 0 else "")
                                 + "<table><tr><td>%s</td><td>%s</td></tr></table>"
                                 % (esc(nm), esc(a.get("affiliation") or "")), box=_abox)))
    if not aus and W.get("authors"):
        grp.append(("题录", row("warn", None, dot() + "<b>%s</b> " % L["authors"] + _wbadge(W["authors"]))))
    affs = meta.get("affiliations") or []
    for aff in affs:
        grp.append(("题录", row("mid", _uid(aff), dot() + "<b>%s</b> " % L["affiliations"] + esc(aff))))
    # —— 来源(--stage issue: 本篇期刊/年/卷/期/页) ——
    def _source_uid(k, f):
        if f.get("uid"):
            return f["uid"]
        if k == "pages" and evidence is not None and hasattr(evidence, "span"):
            return evidence.span(f.get("value"))
        return _uid(f.get("value"), None, f.get("page") or 1)

    _iss = ((audit or {}).get("issue") or {})
    for k in ("journal", "journal_en", "year", "volume", "issue", "pages"):
        f = meta.get(k) or {}
        if f.get("value") is not None:
            grp.append(("来源", row((f.get("confidence") or {}).get("level", "mid"),
                                     _source_uid(k, f),
                                     dot() + "<b>%s</b> %s" % (L[k], esc(f["value"]))
                                     + _src_badge(k, f, _iss))))
    # —— 关键词(韩/英双字段, 2026-11-09 用户拍板: 有双板的都提取) ——
    # 行带 evidence uid(audit.issue.keywords.source*): 点击=跳到原文关键词行所在块并橙框闪烁。
    kw_src = (((audit or {}).get("issue") or {}).get("keywords") or {})
    kw_lines = meta.get("keywords_lines") or []

    def _kw_raw(english):
        """keywords_lines 里挑出对应语种那一行, 用它回找块(整串 join 太长, 滑窗命中率反而低)。"""
        for line in kw_lines:
            if bool(re.match(r"(?i)\s*key[-\s]*words?\b", line)) == english:
                return line
        return kw_lines[0] if kw_lines else ""

    kws = meta.get("keywords") or []
    kws_en = meta.get("keywords_en") or []
    kw_auto = meta.get("keywords_source") == "auto"
    kw_state = (presence or {}).get("keywords") or (qc.PRESENT if (kws and not kw_auto)
                                                    else qc.MISSING)
    if kw_state == qc.PRESENT and kws:
        grp.append(("关键词", row("mid", _uid(_kw_raw(False) or ", ".join(kws),
                                            (kw_src.get("source") or {}).get("uid"), 1),
                                  dot() + "<b>%s %d 个</b> " % (L["keywords"], len(kws))
                                  + esc(", ".join(kws)[:200]))))
    else:
        # 主项缺: 显式写"原文献无/未抽到", 不拿推定词或英文行冒充主项
        grp.append(("关键词", row("supp" if kw_state == qc.ABSENT else "warn", None,
                                  dot() + "<b>%s</b> " % L["keywords"]
                                  + '<span class="mftag">%s</span>'
                                  % qc.PRESENCE_ZH.get(kw_state, u"未抽到"))))
    # 推定词: 抽取层已不再写进 keywords(2026-11-26), 只在 keywords_auto 里, 这里单独摆出来
    kw_auto_list = meta.get("keywords_auto") or []
    if kw_auto and kw_auto_list:
        grp.append(("关键词补充", row("supp", None,
                                     dot() + '<span class="mauto">%s</span> <b>%s %d 个</b> '
                                     % (u"推定词·非原文", L["keywords"], len(kw_auto_list))
                                     + esc(", ".join(kw_auto_list)[:200]))))
    elif kws and kw_state != qc.PRESENT:
        grp.append(("关键词补充", row("supp", None,
                                     dot() + '<span class="mauto">%s</span> <b>%s %d 个</b> '
                                     % (u"补充", L["keywords"], len(kws))
                                     + esc(", ".join(kws)[:200]))))
    # 2026-11-30: 降级后端下推定词会为空(旧正则曾把整句当名词), 显式说明原因,
    # 避免页面看起来像"抽取失败"。仅在本机无形态素后端时出现。
    if kw_auto and not kw_auto_list:
        try:
            from metapy import ja_tokenize as _jt
            _degraded = bool(_jt.diagnostics().get("degraded"))
        except Exception:
            _degraded = False
        if _degraded:
            grp.append(("关键词补充", row("supp", None,
                                         dot() + '<span class="mauto">%s</span> <b>%s</b> '
                                         % (u"未安装日文分词库", L["keywords"])
                                         + esc(u"推定词已关闭; 安装 sudachipy 后自动恢复"))))
    if kws_en:
        # 级别仍用 mid(保持行可点击定位的既有形态), 层次靠"关键词补充"组 + 补充徽标表达
        grp.append(("关键词补充", row("mid", _uid(_kw_raw(True) or ", ".join(kws_en),
                                               (kw_src.get("source_en") or {}).get("uid"), 1),
                                      dot() + '<span class="msup">补充</span> <b>%s %d 个</b> '
                                      % (L["keywords_en"], len(kws_en))
                                      + esc(", ".join(kws_en)[:200]))))
    # —— 摘要(折叠全文) ——
    # 摘要为空时没有行可挂: 组首补一行“待复核”(只提示, 不造数据)
    ab = meta.get("abstract") or {}
    ab_conf = ab.get("confidence") or {}
    ab_val = str(ab.get("value") or "").strip()
    # 英文顶替(abstract_from_en / fallback): 值虽然是英文, 但它是"补充项", 不能当主项显示
    ab_fb = bool(ab.get("fallback")) or ab_conf.get("source") == "abstract_en"
    ab_state = (presence or {}).get("abstract") or (qc.MISSING if not ab_val else qc.PRESENT)
    if ab_val and not ab_fb:
        v = ab_val
        inner = dot() + "<b>%s</b>" % L["abstract"] + _wbadge(W.get("abstract")) + " "
        if (ab.get("page") or 1) != 1:
            inner += '<span class="mftag">证据在第 %d 页</span>' % ab["page"]
        if len(v) > 140:
            inner += ('<details class="mfd"><summary>%s…(全文 %d 字)</summary>'
                      '<div class="mft">%s</div></details>' % (_texesc(v[:140]), len(v), _texesc(v)))
        else:
            inner += _texesc(v)
        grp.append(("摘要", row(ab_conf.get("level", "mid"),
                                _uid(v, ab_conf.get("uid_head")
                                     if (ab.get("page") or 1) == 1 else None, 1), inner)))
    else:
        note = qc.PRESENCE_ZH.get(ab_state, u"未抽到")
        tail = u"原文仅提供英文摘要，英文见下方补充" if ab_fb else ""
        grp.append(("摘要", row("supp" if ab_state == qc.ABSENT else "warn", None,
                                dot() + "<b>%s</b> " % L["abstract"]
                                + '<span class="mftag">%s</span>' % note
                                + ('<span class="mfwnote">%s</span>' % tail if tail else "")
                                + ("" if ab_fb else _wbadge(W.get("abstract"))))))
    abe = meta.get("abstract_en") or {}
    if abe.get("value") and (ab_fb or abe.get("value") != ab_val):
        v = abe["value"]
        grp.append(("摘要补充", row("supp", None,
                                   dot() + '<span class="msup">补充</span> <b>%s</b> '
                                   % L["abstract_en"]
                                   + ('<details class="mfd"><summary>英文摘要…(全文 %d 字)</summary>'
                                      '<div class="mft">%s</div></details>'
                                      % (len(v), _texesc(v)) if len(v) > 80 else _texesc(v)))))
    # —— 三类大列表: 全库计数 + 分布(明细在每页横带) ——
    refs = meta.get("references") or []
    if refs:
        val = (audit or {}).get("ref_validation") or {}
        seq_ok = (val.get("num_sequence") or {}).get("ok")
        badge = ('<span class="mbadge %s">编号连续%s</span>' % ("ok" if seq_ok else "bad",
                                                                 u"✓" if seq_ok else u"✗")) if seq_ok is not None else ""
        cnt = collections.Counter((r.get("confidence") or {}).get("level") for r in refs)
        grp.append(("文献", row("mid", None,
                                 dot() + "<b>%s %d 条</b>%s %s · %s" % (
                                     L["references"], len(refs), badge, dist_text(cnt), page_span(refs)))))
    fnrefs = meta.get("footnote_refs") or []
    if fnrefs:
        cnt = collections.Counter((r.get("confidence") or {}).get("level") for r in fnrefs)
        grp.append(("文献", row("mid", None,
                                 dot() + "<b>%s %d 条</b>(frefs) %s · %s" % (
                                     L["footnote"], len(fnrefs), dist_text(cnt), page_span(fnrefs)))))
    cspans = meta.get("citation_spans") or []
    if cspans:
        cc = collections.Counter({"exact": "high", "partial": "mid", "unlinked": "low"}.get(
            s.get("confidence"), "mid") for s in cspans)
        ck = collections.Counter(s.get("kind") for s in cspans)
        kinds = " / ".join("%s %d" % ({"narrative": u"名字+年", "parenthetical": u"括号",
                                       "numeric": u"数字"}.get(k, k), n)
                           for k, n in ck.most_common())
        sentence_count = len(_cspan_sentence_groups(cspans))
        unit_count = " · %d 处引文" % len(cspans) if sentence_count != len(cspans) else ""
        grp.append(("引文句", row("mid", None,
                                   dot() + "<b>引文句 %d 条</b>(cspan)%s 对号 %s · %s · %s" % (
                                       sentence_count, unit_count, dist_text(cc), kinds, page_span(cspans)))))
    if not grp:
        return ""
    out, last = [], None
    for gname, html_s in grp:
        if gname != last:
            out.append('<div class="mfg"><div class="mfh">%s</div>' % gname)
            last = gname
        out.append(html_s)
    out.append("</div>" * len({g[0] for g in grp}))
    return ('<div class="pane meta ov"><div class="ptitle ov">metadata 总览（全部抽取字段 · 明细按页见下方横带）</div>'
            '<div class="mfw">%s</div><div class="pmask"></div></div>' % "".join(out))



def _search_index_json(meta):
    """全局搜索索引: [类型, 页码, uid, 可搜文本]。metadata/refs/cspan 三源合并, 纯前端检索。"""
    rows = []
    if not meta:
        return "[]"

    def add(kind, page, uid, text):
        t = " ".join(str(text or "").split())
        if t:
            rows.append([kind, page or 1, uid or "", t[:4000]])

    def field(k):
        v = meta.get(k)
        return (v.get("value"), v.get("page") or 1, v.get("uid") or "") if isinstance(v, dict) else (v, 1, "")

    for k, lab in (("title", "题录"), ("title_en", "题录"), ("abstract", "摘要"),
                   ("abstract_en", "摘要"), ("journal", "来源"), ("journal_en", "来源")):
        val, pg, uid = field(k)
        if val:
            add(lab + "·" + k, pg, uid, val)
    for a in (meta.get("authors") or []):
        if isinstance(a, dict):
            add("作者", a.get("page") or 1, a.get("uid") or "", a.get("name") or "")
        else:
            add("作者", 1, "", a)
    kws = [k.get("value") if isinstance(k, dict) else k for k in (meta.get("keywords") or [])]
    if kws:
        add("关键词", 1, "", " / ".join(str(x) for x in kws if x))
    val, pg, uid = field("body")
    if val:
        add("正文", pg, uid, val)
    for r in (meta.get("references") or []):
        add("文献", r.get("page"), r.get("uid"),
            " ".join(str(r.get(k) or "") for k in ("title", "authors_raw", "source", "doi")))
    for s in (meta.get("citation_spans") or []):
        add("引文", s.get("page"), s.get("uid"),
            (s.get("sentence") or "") + " " + (s.get("citation_text") or ""))
    return json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")


_META_EXPORT_KEYS = ("doc", "title", "title_en", "authors", "affiliations", "abstract",
                     "abstract_en", "journal", "journal_en", "year", "volume", "issue",
                     "pages", "keywords", "body", "references", "citation_spans")


def _meta_export_payload(meta):
    """导出用元数据: 字段值解包(去掉 {value,confidence,page,uid} 外壳), 列表类保持原样。"""
    out = {}
    if not meta:
        return out
    for k in _META_EXPORT_KEYS:
        if k not in meta:
            continue
        v = meta[k]
        if k not in ("references", "citation_spans") and isinstance(v, dict) and "value" in v:
            v = v.get("value")
        out[k] = v
    return out


def _meta_export_btn(meta):
    """metadata 总览右上「导出 JSON」按钮: 纯前端 Blob 下载; 无字段时 disabled。"""
    payload = _meta_export_payload(meta)
    data = html.escape(json.dumps(payload, ensure_ascii=False), quote=True)
    doc = html.escape(str((meta or {}).get("doc") or ""), quote=True)
    dis = "" if any(v not in (None, "", [], {}) for v in payload.values()) else " disabled"
    return ('<span class="mfx"><button type="button" data-doc="%s" data-meta="%s"%s'
            ' onclick="metaExport(this)" title="导出本篇完整 metadata(UTF-8, pretty JSON)">导出 JSON</button></span>'
            % (doc, data, dis))


_LAY_CONTENT = ("Text", "Footnote")

def _layout_overlay(u_list, W, H):
    """layout_ja 标注(2026-11-12, T-20261112-TRAE-LAYOUT) -> (页顶条带 html, 原图叠加 svg)。
    数据源是 unified/page_N.json 里每个块的 layout: {detected, boundary, col, zone, reading_order},
    由 metapy/layout_ja.py 写回; 这里只读展示, 不改 unified、不重排、不写任何产物。
    单栏页不出左右栏标记(只出 detected/zone/読順); 双栏页出「左栏 #a–#b / 右栏 #c–#d」+ 每条序号。
    序号画在块左上/右上外侧(右栏块放右侧), 直径约 3% 页宽, 默认显示, 由 header 的「layout 标注」切 body.layoff 隐藏。"""
    items = [u for u in (u_list or []) if (u.get("layout") or {}).get("detected")]
    if not items:
        return "", ""
    lay0 = items[0]["layout"]
    dbl = lay0.get("detected") == "double"
    boundary = lay0.get("boundary") if dbl else None

    def ro(u):
        v = u["layout"].get("reading_order")
        return v if v is not None else 10 ** 6

    def is_content(u):
        """参与栏流的块: Text/Footnote 且非前区, 且不是通栏(宽>65%页宽)。
        通栏判据只用宽度: layout_ja 的 boundary 是栏归属阈值而非几何中线(左栏块常越过它),
        用「跨 boundary」判通栏会把整栏正文误判成通栏。摘要/脚注/跨栏图表本来就是宽块, 宽度即可识别。
        col 不在 0/1 的块(layout_ja 用 -1 标记 full 跨栏块)也不属于任何一栏, 不能按左栏画。"""
        if u.get("type") not in _LAY_CONTENT or u["layout"].get("zone") == "front":
            return False
        if u["layout"].get("col") not in (0, 1):
            return False
        box = u.get("box") or []
        if len(box) != 4:
            return False
        return box[2] - box[0] <= 0.65 * W

    front = [u for u in items if u["layout"].get("zone") == "front"]
    body = [u for u in items if u["layout"].get("zone") != "front"]
    ro_max = max((u["layout"].get("reading_order") or 0) for u in items)

    def chip(cls, text, uid, tip):
        return ('<span class="laychip %s" data-layu="%s" title="%s">%s</span>'
                % (cls, html.escape(str(uid or ""), quote=True), html.escape(tip, quote=True), text))

    parts = ['<span class="laytag %s">%s</span>' % ("dbl" if dbl else "sgl",
                                                    u"双欄 layout" if dbl else u"単欄 layout")]
    if boundary is not None:
        parts.append('<span class="laytag">%s</span>' % (u"境界 x=%d" % round(boundary)))
    if front:
        parts.append(chip("front", u"前区 front %d 块" % len(front),
                          min(front, key=ro).get("uid"), u"前区(标题/作者/摘要): 点击跳到首块"))
    parts.append('<span class="laytag">%s</span>' % (u"正文 body %d 块" % len(body)))
    if dbl:
        for col, name in ((0, u"左栏"), (1, u"右栏")):
            lane = [u for u in body if is_content(u) and (u["layout"].get("col") or 0) == col]
            if not lane:
                continue
            parts.append(chip("c%d" % col, u"%s %d 块 #%d–#%d" % (
                name, len(lane), min(ro(u) for u in lane), max(ro(u) for u in lane)),
                              min(lane, key=ro).get("uid"), u"点击跳到%s首块" % name))
    else:
        parts.append('<span class="laytag">%s</span>' % u"栏标记: 无(单栏)")
    parts.append(chip("", u"読順 0→%d" % ro_max, min(items, key=ro).get("uid"),
                      u"点击跳到阅读序首块"))

    svg = []
    if boundary is not None:
        svg.append('<line class="layb" x1="%d" y1="0" x2="%d" y2="%d"/>'
                   % (round(boundary), round(boundary), H))
    r = 26
    for u in sorted(items, key=ro):
        box = u.get("box") or []
        lg = u["layout"]
        if len(box) != 4 or lg.get("reading_order") is None:
            continue
        zoom = lg.get("zone") == "front"
        col = lg.get("col") or 0
        cls = "layn front" if zoom else ("layn c1" if (dbl and col == 1) else "layn c0")
        if not zoom and not is_content(u):
            cls = "layn fix"          # 标题/图表/页眉页脚/通栏块: 不参与栏流, 灰色序号
        elif not zoom and not dbl:
            cls = "layn sgl"          # 单栏: 青绿序号, 不暗示左右栏(任务: 单栏不出栏标记)
        if dbl and col == 1 and not zoom:
            cx = min(W - r - 4, box[2] + r + 4)
        else:
            cx = max(r + 4, box[0] - r - 4)
        cy = min(H - r - 4, max(r + 4, box[1] + r))
        svg.append('<g class="%s" data-layu="%s"><circle cx="%d" cy="%d" r="%d"/>'
                   '<text x="%d" y="%d">%d</text></g>'
                   % (cls, html.escape(str(u.get("uid")), quote=True), cx, cy, r, cx, cy,
                      lg["reading_order"]))
    return '<div class="laybar">%s</div>' % "".join(parts), '<g class="layg">%s</g>' % "".join(svg)


def _meta_clean_affiliations(meta):
    """展示层机构清洗(2026-11-26): 旧产物的 affiliations 带 '$ ^{1} $' 前缀、
    'Received … accepted …' 尾巴, 或整条其实是摘要/引文(全库 334 篇)。

    只改本次渲染的副本, 不动磁盘 metadata —— 判据与抽取层共用 metapy.common.
    clean_affiliations, 不另造一份。重跑过元数据链的产物本来就已经干净, 这里是兜底。
    """
    if not meta:
        return meta
    try:
        from metapy.common import clean_affiliations
    except Exception:
        return meta
    try:
        affs = meta.get("affiliations") or []
        cleaned = clean_affiliations(affs)
        aus = meta.get("authors") or []
        aus2 = []
        aus_changed = False
        for a in aus:
            if isinstance(a, dict) and a.get("affiliation"):
                c = clean_affiliations([a["affiliation"]])
                v = c[0] if c else None
                if v != a["affiliation"]:
                    a = dict(a)
                    a["affiliation"] = v
                    aus_changed = True
            aus2.append(a)
        if cleaned == list(affs) and not aus_changed:
            return meta
    except Exception:
        return meta
    m = dict(meta)
    m["affiliations"] = cleaned
    if aus_changed:
        m["authors"] = aus2
    return m


def build_compare_viewer(out_fp, title, sizes, per_ch, src_dirs=None, unified_pages=None, unified_driven=False, meta=None, audit=None, choices=None):
    """1:3 对照查看器: 每页 左原图(叠全部块框) + 右三栏各渠道块列表。
    per_ch = {"mineru": per_page|md字符串|None, ...}; 块 id 带渠道前缀, 同渠道内 rect<->文本联动, 无跨渠道联动。
    src_dirs = {ch: raw 目录 basename} 供引擎抽取图按实际来源目录引用(不再硬编码 raw/<ch>/, API 文档源是 <ch>_api)。
    unified_pages = {页号0起: [unified对象...]} 存在时, 👁差异标注与遮罩改由 unify 归一化层驱动:
    review=true 的对象出眼(眼色按置信分级: mid=琥珀 low=红 coverage=紫), 遮罩=统一对象视角(分歧类型/置信依据/各家读法dice),
    原图栏叠加共识几何虚线框。
    unified_driven=False(老产物/--no-unify)时走旧的临时聚组逻辑; 为 True 时旧的差异眼一律不出——
    两套判据叠加会把归一化层判定无分歧的块又点亮一批, 复检队列被人为放大。"""
    meta = _meta_clean_affiliations(meta)   # 展示层兜底: 旧产物的脏机构串不端到页面上
    n = len(sizes)
    nav = "".join('<a href="#p%d">%d</a>' % (i, i + 1) for i in range(n))
    # 字段级证据回找: 题录值在 unified 文本里反查块 uid(抽取器没给 uid 时用它兜底)
    meta_evidence = _meta_evidence_finder(unified_pages)
    # 实体(ner_lite)与正文总字符: 只取一次, 供总览「实体清单」与每页实体面板复用
    ents = _load_ner_lite(out_fp)
    body_chars = qc.body_text_chars(u for _us in (unified_pages or {}).values()
                                    for u in _us)
    # 16 类存在性四态(2026-11-26): 原文献无/未抽到分开, 供清单与质检同口径显示
    _dd = os.path.dirname(os.path.abspath(out_fp))
    # 用本次要渲染的那份 meta 判存在性: 归档预览/测试里磁盘 metadata.json 可能缺或旧,
    # 以磁盘为准会和页面上显示的内容自相矛盾
    presence = qc.presence_of(os.path.basename(_dd), _dd, meta=meta) if meta is not None else None
    # 缩略图导航(复用 pages/page_N.jpg, 不新增静态资源; lazy load)
    thumbs = "".join(
        '<a href="#p%d" data-p="%d" title="第 %d 页"><img src="pages/page_%d.jpg" loading="lazy"'
        ' decoding="async" alt="第 %d 页"><span class="tn">%d</span></a>'
        % (i, i, i + 1, i, i + 1, i + 1) for i in range(n))
    secs, data, groups_json = [], {}, {}
    chs = tuple(k for k in ("mineru", "dots", "paddle", "pdf_text")
                if per_ch.get(k) is not None)
    lay_any = False
    for p in range(n):
        W, H = sizes[p]
        rects, col_html = [], {}
        nemp, first_emp, first_ffd, nffd = 0, None, None, 0
        by_ch = {}
        for ch in chs:
            src = per_ch.get(ch)
            blocks = (src or {}).get(p) if isinstance(src, dict) else None
            by_ch[ch] = list(enumerate(blocks or []))
            if blocks:
                rb = []
                for i, b in enumerate(blocks):
                    bid = "%s_%d_%d" % (ch, p, i)
                    raw = b.get("text") or ""
                    data[bid] = {"cat": b["cat"], "txt": raw[:60]}
                    is_emp = not raw.strip() and b.get("cat") != "Picture"
                    if is_emp:
                        nemp += 1; first_emp = first_emp or bid
                    if "\ufffd" in raw:
                        nffd += 1; first_ffd = first_ffd or bid
                    anchor = ""
                    if bid == first_emp: anchor = ' id="emp_%s"' % bid
                    elif bid == first_ffd: anchor = ' id="ffd_%s"' % bid
                    cls = "blk %s%s" % (ch, " emp" if is_emp else "")
                    rb.append('<div class="%s" data-b="%s"%s><span class="tag">%s</span>%s</div>'
                              % (cls, bid, anchor, _tag(b), _blk_text(b, "raw/%s/" % (src_dirs or {}).get(ch, ch),
                                                                 ("pages/page_%d.jpg" % p, (W, H)))))
                    box = b["box"]
                    rcls = NS.get(b["cat"], "txt") + (" emp" if is_emp else "")
                    rects.append('<rect data-b="%s" class="r %s" x="%s" y="%s" width="%s" height="%s"/>' % (
                        bid, rcls, box[0], box[1], max(2, box[2] - box[0]), max(2, box[3] - box[1])))
                col_html[ch] = '<div class="txt">%s</div>' % "\n".join(rb)
            elif isinstance(src, str):
                col_html[ch] = '<div class="none">md 模式无块级</div>'
            elif src is None:
                col_html[ch] = '<div class="none">无产物</div>'
            else:
                col_html[ch] = '<div class="none">该渠道此页无结构化输出</div>'
        eyes = []
        if unified_driven:
            # —— unified 模式: 眼/遮罩由归一化层驱动(review=true 才出眼), 原图叠加共识几何框 ——
            for ui, u in enumerate(unified_pages.get(p) or []):
                sev = min((r["dice"] for r in u["readings"] if (r["text"] or "").strip()), default=1.0)
                hint = ""
                if not u.get("review"):
                    if sev >= 0.5:
                        continue
                    hint = " · 某家读法严重异常(dice=%.2f)" % sev  # 信息提示眼: high 语义不变, 但异常读法要让人能看见
                panes, lvl = _unified_group_panes(u, chs)
                if hint:
                    lvl = "lo"
                gid = u["uid"]  # 与 unified\page_N.json 的 uid 一致(列表已按阅读序重排, 勿用 enumerate 序号)
                groups_json[gid] = {"panes": panes}
                bx = u["box"]
                rw, rh = max(2, bx[2] - bx[0]), max(2, bx[3] - bx[1])
                rects.append('<rect class="r umb" data-u="%s" x="%s" y="%s" width="%s" height="%s"/>'
                             % (gid, bx[0], bx[1], rw, rh))  # 白色衬底让共识框在深色块区/白底都可见
                rects.append('<rect class="r um" x="%s" y="%s" width="%s" height="%s"/>' % (bx[0], bx[1], rw, rh))
                eyes.append('<div class="eye %s" data-g="%s" style="left:%.2f%%;top:%.2f%%" title="%s · %s">👁</div>'
                            % (lvl, gid, (bx[0] + bx[2]) / 2.0 / W * 100, (bx[1] + bx[3]) / 2.0 / H * 100,
                               u["confidence"]["level"], u["divergence"]["kind"] + hint))
        else:
            # —— 跨渠道分组: 有差异/问题的区域在原文栏标小眼睛, 悬停时四栏浮遮罩(差异分析) ——
            groups = []
            for ch in chs:
                for i, b in by_ch[ch]:
                    if not b.get("box"):
                        continue
                    for g in groups:
                        c0, i0, b0 = g[0]
                        if b0.get("box") and (_iou(b["box"], b0["box"]) >= 0.3
                                              or _gdice(b.get("text"), b0.get("text")) >= 0.5
                                              or _cin(b["box"], b0["box"])):
                            g.append((ch, i, b))
                            break
                    else:
                        groups.append([(ch, i, b)])
            for gi, g in enumerate(groups):
                # 结构性组(页眉/页脚/页码)不算差异标注, 不出眼睛(避免一页一堆噪音按钮)
                if all(b.get("cat") in ("Page-header", "Page-footer", "Page-number") for c, i, b in g):
                    continue
                panes, interesting, anchor = _cmp_group_masks(g, chs)
                if not interesting:
                    continue
                gid = "G%d_%d" % (p, gi)
                groups_json[gid] = {"panes": panes}
                eyes.append('<div class="eye" data-g="%s" style="left:%.2f%%;top:%.2f%%" title="悬停/点击：四栏差异分析遮罩">👁</div>'
                            % (gid, (anchor[0] + anchor[2]) / 2.0 / W * 100, (anchor[1] + anchor[3]) / 2.0 / H * 100))
        # refs/frefs 按条目内容选择成员框；cspan 保持 unified 块级定位。
        if meta is not None and unified_pages is not None:
            evidence = ([("ref", s) for s in (meta.get("references") or [])]
                        + [("fref", s) for s in (meta.get("footnote_refs") or [])]
                        + [("cspan", s) for s in (meta.get("citation_spans") or [])])
            cite_uids = {s.get("uid") for _, s in evidence
                         if s.get("page") == p + 1 and s.get("uid")}
            for u in unified_pages.get(p) or []:
                if u.get("uid") not in cite_uids:
                    continue
                seen = set()
                for kind, item in evidence:
                    if item.get("page") != p + 1 or item.get("uid") != u.get("uid"):
                        continue
                    ekey = _evidence_key(kind, item) if kind in ("ref", "fref") else ""
                    if ekey in seen:
                        continue
                    seen.add(ekey)
                    bx = _evidence_member_box(u, item) if ekey else u["box"]
                    data_e = ' data-e="%s"' % ekey if ekey else ""
                    rects.append('<rect class="r cite-target" data-u="%s"%s x="%s" y="%s" width="%s" height="%s"/>'
                                 % (u["uid"], data_e, bx[0], bx[1], max(2, bx[2] - bx[0]), max(2, bx[3] - bx[1])))
        lay_strip, lay_svg = _layout_overlay((unified_pages or {}).get(p), W, H)
        if lay_strip:
            lay_any = True
        img_cell = ('<div class="pane"><div class="ptitle src">原文件（区块联动 · 👁=%s）</div>'
                    '<div class="imgw"><img src="pages/page_%d.jpg"/><svg viewBox="0 0 %d %d" preserveAspectRatio="none">%s</svg>%s</div>'
                    '<div class="pmask"></div></div>'
                    % ("unified 复检项(虚线=共识框)" if unified_pages is not None else "差异分析",
                       p, W, H, "".join(rects) + (lay_svg or ""), "".join(eyes)))
        ch_cells = "".join('<div class="pane ch"><div class="ptitle %s">%s</div>%s<div class="pmask"></div></div>'
                           % (ch, _CMP_CN.get(ch, ch), col_html[ch]) for ch in chs)
        ov_cell = ""
        if meta is not None:
            if p == 0:
                # 实体清单(16 类)并入总览首行, 不另起横带; 正文项判据 = qc.body_text_chars
                ov_cell = _meta_overview(meta, audit, meta_evidence,
                                         ents=ents, body_chars=body_chars,
                                         presence=presence) or ""
            ch_cells += _meta_cell(meta, p + 1, audit, choices, meta_evidence) or ""
        # 本页实体面板(ner_lite): 无产物/本页无实体时返回空串, 页面行为不变
        ch_cells += _entity_cell((ents or {}).get(p + 1)) or ""
        flag = ""
        if nffd:
            flag += ' <a class="bad jump" data-t="ffd_%s" title="跳到本页首个含错误字符的块">FFFD×%d</a>' % (first_ffd, nffd)
        if nemp:
            flag += ' <a class="empf jump" data-t="emp_%s" title="跳到本页首个空块">空块×%d</a>' % (first_emp, nemp)
        gcls = "grid onech" if len(chs) == 1 else "grid"
        secs.append('<section id="p%d"><h2>第 %d 页%s <span class="stat" id="st_p%d"></span></h2>%s<div class="%s">%s%s%s</div></section>' % (p, p + 1, flag, p, lay_strip, gcls, ov_cell, img_cell, ch_cells))
    v = COMPARE_TMPL.replace("@@TITLE@@", title).replace("@@NAV@@", nav)
    # 列数自适应: 左原图 + 每渠道 1 栏。原来写死 4 列(1 图 + 3 渠道), 渠道数一变就错位。
    v = v.replace("grid-template-columns:1.15fr 1fr 1fr 1fr",
                  "grid-template-columns:1.15fr " + " ".join(["1fr"] * max(1, len(chs))))
    v = v.replace("@@CITEDATA@@", _cite_index_json(meta))
    v = v.replace("@@REVIEWDATA@@", _review_index_json(meta))
    v = v.replace("@@BODY@@", '<div class="wrap">%s</div>' % "\n".join(secs))
    v = v.replace("@@DATA@@", json.dumps(data, ensure_ascii=False))
    v = v.replace("@@GROUPS@@", json.dumps(groups_json, ensure_ascii=False))
    # 全量块坐标表(0基页+框): metadata 条目点击跳转原文块的定位依据——含无眼/无框的
    # 普通块(review=false 且读法健康时 umb/cite-target 都不画), 非 unified 模式为空表。
    ubox = {}
    if unified_pages is not None:
        for p0 in sorted(unified_pages):
            for u in unified_pages[p0] or []:
                if u.get("uid") and u.get("box"):
                    ubox[u["uid"]] = [p0] + list(u["box"])
    v = v.replace("@@UBOX@@", json.dumps(ubox, ensure_ascii=False))
    with io.open(out_fp, "w", encoding="utf-8") as fh:
        fh.write(v)
    return len(data)
