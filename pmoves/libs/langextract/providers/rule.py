import os
import re
from typing import Dict, Any, List
from lxml import etree

from .base import BaseProvider

ERROR_TAGS = {"error","exception","stacktrace","stack","code","message","service","host","timestamp","time","severity","level"}

# --- Chunk size ceiling -------------------------------------------------------
# The rule provider splits on blank lines and, until this cap existed, emitted
# each paragraph whole. A single long paragraph (a wall of prose, a fenced code
# block, a minified blob, or markdown using single newlines) therefore became
# ONE chunk of unbounded size.
#
# Measured on DGX Spark 2026-12-29: 26 of ~60 embedding requests arrived at
# exactly n_tokens=8191 against Ollama's n_ctx=8192 slot. Those chunks were being
# silently truncated at the model's context limit -- full compute paid for a
# chunk whose tail was discarded, and that tail was never indexed. Retrieval
# quality degrades silently because nothing errors.
#
# 2000 chars matches the ceiling already used by pmoves/tools/ingest_docs.py
# (chunk_markdown / chunk_yaml / chunk_file), so both ingest paths agree.
_DEFAULT_MAX_CHUNK_CHARS = 2000
_DEFAULT_CHUNK_OVERLAP_CHARS = 200
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _env_int(name: str, default: int, floor: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return max(floor, int(raw))
    except (TypeError, ValueError):
        return default


def _max_chunk_chars() -> int:
    return _env_int("LANGEXTRACT_MAX_CHUNK_CHARS", _DEFAULT_MAX_CHUNK_CHARS, floor=200)


def _chunk_overlap() -> int:
    limit = _max_chunk_chars()
    return min(
        _env_int("LANGEXTRACT_CHUNK_OVERLAP", _DEFAULT_CHUNK_OVERLAP_CHARS),
        limit // 2,
    )


def _split_oversized(text: str, limit: int, overlap: int) -> List[str]:
    """Split ``text`` so that no returned piece exceeds ``limit`` characters.

    Boundary preference is sentence -> word -> hard cut, so a single pathological
    run (no punctuation, no spaces -- base64, minified JS, a CJK wall) still
    cannot exceed the limit and blow past the embedding model's context window.
    """
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    pieces: List[str] = []
    buf = ""
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        # A single sentence longer than the budget: break it down further.
        while len(sentence) > limit:
            if buf:
                pieces.append(buf)
                buf = ""
            cut = sentence.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            pieces.append(sentence[:cut].rstrip())
            sentence = sentence[cut:].lstrip()
        if not sentence:
            continue
        if buf and len(buf) + 1 + len(sentence) > limit:
            pieces.append(buf)
            buf = sentence
        else:
            buf = f"{buf} {sentence}" if buf else sentence
    if buf:
        pieces.append(buf)

    if overlap <= 0 or len(pieces) < 2:
        return pieces

    # Carry a tail of the previous piece into the next so a sentence split across
    # the boundary is still retrievable by either half. Start the tail on a word
    # boundary and never let the merge exceed the limit.
    out = [pieces[0]]
    for prev, cur in zip(pieces, pieces[1:]):
        tail = prev[-overlap:]
        space = tail.find(" ")
        if space != -1:
            tail = tail[space + 1:]
        merged = f"{tail} {cur}" if tail else cur
        out.append(merged if len(merged) <= limit else cur)
    return out

class RuleProvider(BaseProvider):
    def extract_text(
        self,
        document: str,
        namespace: str,
        doc_id: str,
        metadata: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        chunks: List[Dict[str, Any]] = []
        limit = _max_chunk_chars()
        overlap = _chunk_overlap()
        # split paragraphs by blank lines
        paras = re.split(r"\n\s*\n+", document or "")
        sec = 0
        for para in paras:
            p = para.strip()
            if not p:
                continue
            sec += 1
            section = f"sec{sec}"
            for part in _split_oversized(p, limit, overlap):
                chunks.append({
                    'doc_id': doc_id,
                    'section_id': section,
                    'chunk_id': f"{doc_id}-{section}-{len(chunks)+1}",
                    'namespace': namespace,
                    'text': part,
                    'kind': 'paragraph'
                })
                # Extract questions from the piece rather than the whole paragraph,
                # so a question inside an oversized paragraph is still found.
                sentences = re.split(r"(?<=[\?])\s+", part)
                for s in sentences:
                    st = s.strip()
                    if st.endswith('?'):
                        chunks.append({
                            'doc_id': doc_id,
                            'section_id': section,
                            'chunk_id': f"{doc_id}-{section}-{len(chunks)+1}",
                            'namespace': namespace,
                            'text': st,
                            'kind': 'question'
                        })
        return {"chunks": chunks, "errors": []}

    def extract_xml(
        self,
        xml: str,
        namespace: str,
        doc_id: str,
        metadata: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        parser = etree.XMLParser(recover=True)
        root = etree.fromstring((xml or '').encode('utf-8'), parser=parser)
        chunks: List[Dict[str,Any]] = []
        errors: List[Dict[str,Any]] = []
        sec_counter = 0

        def add_chunk(section: str, text: str, kind: str = 'text'):
            # Same ceiling as extract_text: an XML text node can be arbitrarily
            # long, and an unbounded chunk is silently truncated by the embedding
            # model's context window instead of being split.
            body = (text or '').strip()
            for part in _split_oversized(body, _max_chunk_chars(), _chunk_overlap()):
                chunks.append({
                    'doc_id': doc_id,
                    'section_id': section,
                    'chunk_id': f"{doc_id}-{section}-{len(chunks)+1}",
                    'namespace': namespace,
                    'text': part,
                    'kind': kind
                })

        def maybe_error(el):
            tag = etree.QName(el.tag).localname.lower() if isinstance(el.tag, str) else ''
            if tag in ERROR_TAGS or (el.get('severity') or el.get('level')):
                rec: Dict[str, Any] = {
                    'doc_id': doc_id,
                    'namespace': namespace,
                    'tag': tag or 'error',
                    'message': (el.text or '').strip() or el.get('message') or '',
                    'code': el.get('code') or '',
                    'service': el.get('service') or el.get('component') or '',
                    'host': el.get('host') or '',
                    'severity': el.get('severity') or el.get('level') or '',
                    'timestamp': el.get('timestamp') or el.get('time') or ''
                }
                for child in el:
                    cname = etree.QName(child.tag).localname.lower() if isinstance(child.tag, str) else ''
                    ctext = (child.text or '').strip()
                    if cname in ('stacktrace','stack') and ctext:
                        rec['stack'] = ctext
                    if cname == 'message' and ctext and not rec.get('message'):
                        rec['message'] = ctext
                txt = (el.text or '').strip()
                if txt and not rec.get('message'):
                    m = re.search(r"(ERR|ERROR|EXC|FATAL)[^\n]{0,120}", txt, re.I)
                    if m:
                        rec['message'] = m.group(0)
                errors.append(rec)

        for el in root.iter():
            tag = etree.QName(el.tag).localname.lower() if isinstance(el.tag, str) else ''
            txt = (el.text or '').strip()
            if not txt:
                continue
            maybe_error(el)
            if tag in ('title','h1','h2','h3','header'):
                sec_counter += 1
                add_chunk(f"sec{sec_counter}", txt, 'title')
            elif tag in ('p','para','paragraph'):
                add_chunk(f"sec{sec_counter or 1}", txt, 'paragraph')
                qs = [s.strip() for s in txt.split('?') if s.strip()]
                for q in qs:
                    if txt.find(q+'?') != -1:
                        add_chunk(f"sec{sec_counter or 1}", q+'?', 'question')
            elif tag in ('q','question'):
                add_chunk(f"sec{sec_counter or 1}", txt if txt.endswith('?') else txt+'?', 'question')
            else:
                if len(txt) > 40:
                    add_chunk(f"sec{sec_counter or 1}", txt, 'text')

        return {"chunks": chunks, "errors": errors}

