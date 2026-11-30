# -*- coding: utf-8 -*-
"""Japanese morphology with explicit, auditable fallback.

Offsets always refer to the unchanged input, in Python characters (end exclusive).
Sudachi is preferred; Janome is optional. Regex provides coarse spans only and
must not supply semantic content words to keywords or citation resolution.
"""
import importlib.metadata
import json
import re
import sys
import warnings

_TOKENIZER = None
_DICTIONARY = None
_BACKEND = "regex"
_REQUESTED = "auto"
_DEFAULT_MODE = "C"
_REQUIRE_MORPHOLOGY = False
_ERRORS = []
_WARNED = set()
_FAILURE = None
_MAX_INPUT_BYTES = 40000  # Safely below Sudachi's UTF-8 input limit.

# 熔断器: 单次失败只在「本次调用」降级, 首选后端仍保持首选;
# 连续失败达到上限才永久降级整进程。否则一篇异常文档会静默拖垮其后全部文档。
_BREAKER_LIMIT = 3
_CONSECUTIVE_FAILURES = 0


class TokenizerUnavailable(RuntimeError):
    """A requested morphology backend cannot be used."""


def configure(backend="auto", mode="C", require_morphology=False):
    """Configure a process before use; auto falls back, named backends fail closed.

    A/B/C are Sudachi granularity policies. Janome and regex have fixed granularity;
    diagnostics reports requested and effective modes separately.
    """
    global _TOKENIZER, _DICTIONARY, _BACKEND, _REQUESTED, _DEFAULT_MODE
    global _REQUIRE_MORPHOLOGY, _ERRORS, _WARNED, _FAILURE, _CONSECUTIVE_FAILURES
    if backend not in ("auto", "sudachi", "janome", "regex"):
        raise ValueError("backend must be auto, sudachi, janome or regex")
    mode = _validate_mode(mode)
    _TOKENIZER, _DICTIONARY, _BACKEND = None, None, "regex"
    _REQUESTED, _DEFAULT_MODE = backend, mode
    _REQUIRE_MORPHOLOGY = bool(require_morphology)
    _ERRORS, _WARNED, _FAILURE = [], set(), None
    _CONSECUTIVE_FAILURES = 0


def _validate_mode(mode):
    mode = str(mode).upper()
    if mode not in ("A", "B", "C"):
        raise ValueError("mode must be A, B or C")
    return mode


def _warn_fallback():
    global _WARNED
    if _BACKEND not in _WARNED:
        warnings.warn("Japanese tokenizer uses %s; %s. See diagnostics()." % (
            _BACKEND, "coarse spans only, semantic candidates disabled"
            if _BACKEND == "regex" else "Sudachi unavailable, fixed Janome granularity"),
            RuntimeWarning, stacklevel=3)
        _WARNED.add(_BACKEND)


def _initialize(candidates):
    global _TOKENIZER, _DICTIONARY, _BACKEND, _FAILURE
    for name in candidates:
        try:
            if name == "sudachi":
                from sudachipy import dictionary
                try:
                    d = dictionary.Dictionary(dict="core")
                except TypeError:
                    d = dictionary.Dictionary(dict_type="core")
                _TOKENIZER = d.tokenizer() if hasattr(d, "tokenizer") else d.create()
                _DICTIONARY = d  # Keep the dictionary alive with its tokenizer.
            elif name == "janome":
                from janome.tokenizer import Tokenizer
                _TOKENIZER, _DICTIONARY = Tokenizer(), None
            else:
                if _REQUIRE_MORPHOLOGY:
                    raise TokenizerUnavailable("morphology required; regex is coarse only")
                _TOKENIZER, _DICTIONARY = False, None
            _BACKEND = name
            if _REQUESTED == "auto" and name != "sudachi":
                _warn_fallback()
            return _TOKENIZER
        except Exception as exc:
            _ERRORS.append({"backend": name, "phase": "initialize",
                            "type": type(exc).__name__, "message": str(exc)})
    _FAILURE = "Japanese tokenizer unavailable: " + "; ".join(
        "%s: %s" % (e["backend"], e["message"]) for e in _ERRORS)
    raise TokenizerUnavailable(_FAILURE)


def _get_tokenizer():
    if _FAILURE:
        raise TokenizerUnavailable(_FAILURE)
    if _TOKENIZER is None:
        return _initialize(["sudachi", "janome", "regex"]
                           if _REQUESTED == "auto" else [_REQUESTED])
    return _TOKENIZER


def backend():
    _get_tokenizer()
    return _BACKEND


def _versions():
    versions = {}
    for name in ("SudachiPy", "sudachidict_core", "Janome"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def diagnostics(mode=None):
    """JSON-serializable provenance; never changes or normalizes the input."""
    mode = _validate_mode(_DEFAULT_MODE if mode is None else mode)
    try:
        b, error = backend(), None
    except TokenizerUnavailable as exc:
        b, error = "unavailable", str(exc)
    morphology = b in ("sudachi", "janome")
    return {"schema_version": 1, "backend": b, "requested_backend": _REQUESTED,
            "mode": mode, "effective_mode": mode if b == "sudachi" else None,
            "dictionary": "core" if b == "sudachi" else ("ipadic" if b == "janome" else None),
            "package_versions": _versions(), "degraded": not morphology,
            "capabilities": {"offsets": b != "unavailable", "morphology": morphology,
                             "content_words": morphology},
            "normalized_kind": {"sudachi": "dictionary_normalized_form",
                                "janome": "base_form", "regex": "surface"}.get(b),
            "offset_unit": "python_character", "max_input_bytes": _MAX_INPUT_BYTES,
            "errors": [dict(e) for e in _ERRORS], "error": error}


def _token(surface, normalized, reading, pos, start, end, b):
    raw_pos = list(pos or ["*"])
    major = raw_pos[0]
    if major in ("記号", "空白"):
        major = "補助記号"
    elif major == "形状詞" or (major == "名詞" and len(raw_pos) > 1
                               and raw_pos[1] == "形容動詞語幹"):
        major = "形容詞"
    return {"surface": surface, "normalized": normalized if normalized not in (None, "", "*") else surface,
            "reading": reading if reading not in (None, "*") else "",
            "pos": (raw_pos + ["*"] * 6)[:6], "pos_raw": raw_pos,
            "pos_major": major, "start": start, "end": end,
            "backend": b, "degraded": b == "regex", "boundary_forced": False}


def _sudachi_mode(mode):
    from sudachipy import tokenizer as st
    return {"A": st.Tokenizer.SplitMode.A, "B": st.Tokenizer.SplitMode.B,
            "C": st.Tokenizer.SplitMode.C}[mode]


def _tokenize_sudachi(text, mode="C"):
    rows = []
    for m in _get_tokenizer().tokenize(text, _sudachi_mode(mode)):
        # SudachiPy 偶发零宽 token(begin==end, surface 为空; 真实日文语料实测,
        # 见 00184_jalps_49_1_49_59 偏移 134)。它不携带任何原文, 丢弃即可;
        # 若放行会被 _aligned 判为契约违约, 进而整进程降级为 regex。
        if m.end() <= m.begin():
            continue
        rows.append(_token(m.surface(), m.normalized_form(), m.reading_form(),
                           m.part_of_speech(), m.begin(), m.end(), "sudachi"))
    return rows


def _tokenize_janome(text):
    out, cursor = [], 0
    for m in _get_tokenizer().tokenize(text):
        s = m.surface
        start = text.find(s, cursor)
        if not s or start < 0 or text[cursor:start].strip():
            raise ValueError("Janome surface cannot be aligned to original input at %d" % cursor)
        if start > cursor:
            gap = text[cursor:start]
            out.append(_token(gap, gap, "", ["空白"], cursor, start, "janome"))
        end = start + len(s)
        out.append(_token(s, m.base_form, m.reading, (m.part_of_speech or "*").split(","),
                          start, end, "janome"))
        cursor = end
    if cursor < len(text):
        if text[cursor:].strip():
            raise ValueError("Janome dropped non-whitespace input at %d" % cursor)
        out.append(_token(text[cursor:], text[cursor:], "", ["空白"], cursor, len(text), "janome"))
    return out


_RE_FALLBACK = re.compile(
    r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆ヵヶ]+"
    r"|[A-Za-z0-9][A-Za-z0-9_.:/%+\-]*|.", re.S)


def _tokenize_regex(text):
    return [_token(m.group(0), m.group(0), "", ["*"], m.start(), m.end(), "regex")
            for m in _RE_FALLBACK.finditer(text)]


def _chunk_spans(text, max_bytes=None):
    """Yield (start, end, forced_end); retain every character, prefer sentences.

    A sentence longer than the byte budget must be cut. Such seams are marked;
    no claim is made that morphological boundaries there match an uncut input.
    """
    max_bytes = _MAX_INPUT_BYTES if max_bytes is None else max_bytes
    if max_bytes < 4:
        raise ValueError("max_bytes must allow any UTF-8 character (>=4)")
    start = 0
    while start < len(text):
        end, size, sentence_end, space_end = start, 0, None, None
        while end < len(text):
            n = len(text[end].encode("utf-8"))
            if size + n > max_bytes:
                break
            size += n
            end += 1
            if text[end - 1] in "。！？!?\r\n":
                sentence_end = end
            elif text[end - 1].isspace():
                space_end = end
        if end == len(text):
            yield start, end, False
            return
        boundary = sentence_end or space_end
        cut = boundary or end
        yield start, cut, boundary is None
        start = cut


def _aligned(rows, text):
    cursor = 0
    for t in rows:
        if t["end"] == t["start"]:
            continue                      # 零宽 token 不占原文, 不参与游标推进
        if t["start"] != cursor or t["end"] <= cursor or text[t["start"]:t["end"]] != t["surface"]:
            raise ValueError("Tokenizer offset contract violated at %d" % cursor)
        cursor = t["end"]
    if cursor != len(text):
        raise ValueError("Tokenizer did not preserve all original input")


def _tokenize_once(b, text, mode):
    """One backend over the whole input; a result never mixes backends."""
    out, previous_forced = [], False
    for start, end, forced in _chunk_spans(text):
        chunk = text[start:end]
        rows = (_tokenize_sudachi(chunk, mode) if b == "sudachi" else
                _tokenize_janome(chunk) if b == "janome" else _tokenize_regex(chunk))
        _aligned(rows, chunk)
        for t in rows:
            t["boundary_forced"] = bool((previous_forced and t["start"] == 0)
                                        or (forced and t["end"] == len(chunk)))
            t["start"] += start
            t["end"] += start
        out.extend(rows)
        previous_forced = forced
    _aligned(out, text)
    return out


def tokenize(text, mode=None):
    """Token list with identical schema on every backend; supports long input.

    A backend failure is contained to the current call: it retries once on the
    next available backend (a single result still never mixes backends), but the
    preferred backend remains preferred for the next call. Only after
    _BREAKER_LIMIT consecutive failures is the process permanently demoted.
    """
    global _CONSECUTIVE_FAILURES, _TOKENIZER, _DICTIONARY, _BACKEND, _FAILURE
    text = "" if text is None else text
    if not isinstance(text, str):
        raise TypeError("text must be str or None")
    mode = _validate_mode(_DEFAULT_MODE if mode is None else mode)
    if not text:
        return []
    while True:
        b = backend()
        try:
            out = _tokenize_once(b, text, mode)
            _CONSECUTIVE_FAILURES = 0
            return out
        except Exception as exc:
            _ERRORS.append({"backend": b, "phase": "tokenize",
                            "type": type(exc).__name__, "message": str(exc)})
            if _REQUESTED != "auto" or b == "regex":
                raise TokenizerUnavailable("%s tokenization failed: %s" % (b, exc)) from exc
            _CONSECUTIVE_FAILURES += 1
            fallbacks = ["janome", "regex"] if b == "sudachi" else ["regex"]
            if _CONSECUTIVE_FAILURES >= _BREAKER_LIMIT:
                _initialize(fallbacks)          # 熔断: 永久降级整进程
                continue
            saved = (_TOKENIZER, _DICTIONARY, _BACKEND, _FAILURE)
            try:
                _initialize(fallbacks)          # 仅本次调用降级
                return _tokenize_once(backend(), text, mode)
            finally:
                _TOKENIZER, _DICTIONARY, _BACKEND, _FAILURE = saved


def split_sentences(text):
    """Simple punctuation/newline sentence splitting; not linguistic gold."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [p.strip() for p in re.split(r"(?<=[。！？!?])\s*|\n+", text) if p and p.strip()]


_STOP = {
    "する", "為る", "ある", "有る", "いる", "居る", "なる", "成る",
    "こと", "もの", "ため", "よう", "など", "この", "その", "あの",
    "これ", "それ", "あれ", "ここ", "そこ", "また", "および", "及び",
    "について", "による", "より", "から", "まで", "として",
}


def _chunks(text, max_chars=12000):
    """Compatibility helper; new tokenization uses UTF-8 byte-budgeted spans."""
    for start, end, _ in _chunk_spans(text or "", min(_MAX_INPUT_BYTES, max_chars * 3)):
        yield text[start:end]


def content_words(text, limit=None, min_len=2, mode=None):
    """Morphological content words only; regex returns [] rather than sentences."""
    if limit is not None and (not isinstance(limit, int) or limit < 0):
        raise ValueError("limit must be a non-negative integer or None")
    if limit == 0:
        return []
    counts = {}
    for t in tokenize(text, mode):
        if t["degraded"] or t["boundary_forced"]:
            continue
        top = t["pos_major"]
        if top not in ("名詞", "固有名詞", "動詞", "形容詞", "副詞"):
            continue
        w = t["normalized"].strip()
        if len(w) < min_len or w in _STOP or re.fullmatch(r"[\d\W_]+", w):
            continue
        d = counts.setdefault(w, {"word": w, "surface": t["surface"], "pos": top,
                                  "count": 0, "backend": t["backend"], "degraded": False})
        d["count"] += 1
    rows = sorted(counts.values(), key=lambda x: (-x["count"], -len(x["word"]), x["word"]))
    return rows if limit is None else rows[:limit]


def _selftest():
    s = "日本語の文献を処理する。次に引用を確認する。"
    toks = tokenize(s)
    _aligned(toks, s)
    assert split_sentences(s) == ["日本語の文献を処理する。", "次に引用を確認する。"]
    if backend() == "regex":
        assert content_words(s) == []
        print("ja_tokenize selftest: PASS (regex, DEGRADED: coarse spans; morphology unavailable)")
    else:
        assert any(t["surface"] == "日本語" for t in toks), toks
        assert any(w["word"] == "文献" for w in content_words(s))
        print("ja_tokenize selftest: PASS (%s, morphology and offsets)" % backend())
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*")
    ap.add_argument("--backend", choices=("auto", "sudachi", "janome", "regex"), default="auto")
    ap.add_argument("--mode", choices=("A", "B", "C"), default="C")
    ap.add_argument("--require-morphology", action="store_true")
    a = ap.parse_args()
    configure(a.backend, a.mode, a.require_morphology)
    if a.text == ["selfcheck"]:
        sys.exit(_selftest())
    text = " ".join(a.text) if a.text else "日本語の文献を処理する。"
    print(json.dumps({"backend": backend(), "diagnostics": diagnostics(),
                      "tokens": tokenize(text), "sentences": split_sentences(text),
                      "content_words": content_words(text, 20)}, ensure_ascii=False, indent=1))
