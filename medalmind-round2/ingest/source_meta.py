"""Source metadata for round two documents (no LLM, no question text involved).

The LA 2028 source records say who published them and when; some are provisional, out of date or wrong,
and none says so about itself. We keep that metadata on the Doc vertex so the agent can weigh sources:
  source        who published it (e.g. a results service, a jury, a newspaper, a blog)
  source_type   kind of record (scoreboard capture, jury decision, schedule, bulletin, news item, ...)
  published     publication time, ISO-8601 where it can be normalised
  synthetic     1 for the fictional LA 2028 documents

Field names are read from the JSON keys first, then from "Key: value" header lines at the top of the text.
Run `python -m ingest.source_meta corpus.jsonl` to print which keys the corpus actually uses.
"""
import json
import re
import sys
from collections import Counter

SOURCE_KEYS = ("source", "source_name", "publisher", "outlet", "author", "issued_by", "from")
TYPE_KEYS = ("source_type", "record_type", "doc_type", "document_type", "kind", "type", "category")
TIME_KEYS = ("published_at", "publication_time", "published", "publication_date", "timestamp", "issued_at",
             "as_of", "datetime", "date", "time")
HEADER_RE = re.compile(r"^([A-Za-z][A-Za-z _-]{1,30}):\s*(.+?)\s*$")

# Trust tiers by kind of record. Official decisions outrank provisional captures and commentary,
# whatever their date. Matched by keyword so small naming differences in the data still map.
TRUST_TIERS = [
    (("jury", "appeal", "protest decision", "official result", "final result", "ratified", "sanction", "decision"), 1.0),
    (("registration", "entry list", "accreditation"), 0.9),
    (("schedule", "bulletin", "notice", "communique", "press release", "statement"), 0.8),
    (("scoreboard", "live", "provisional", "timing", "unofficial"), 0.6),
    (("news", "report", "article", "wire"), 0.4),
    (("blog", "email", "e-mail", "forum", "social", "post", "rumour", "rumor", "fan"), 0.2),
]


def trust_of(source_type: str, source: str = "") -> float:
    t = f"{source_type} {source}".lower()
    for keys, w in TRUST_TIERS:
        if any(k in t for k in keys):
            return w
    return 0.5


def _norm_key(k):
    return re.sub(r"[^a-z]", "_", k.lower()).strip("_")


def _pick(d, keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return ""


def _header(text, max_lines=12):
    out = {}
    for line in (text or "").splitlines()[:max_lines]:
        m = HEADER_RE.match(line)
        if m:
            out[_norm_key(m.group(1))] = m.group(2)
        elif line.strip():
            break  # header block ends at the first line that is not "Key: value"
    return out


def normalise_time(s: str) -> str:
    """Return a sortable ISO-ish string; unknown formats are kept as they are."""
    s = (s or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?", s)
    if m:
        y, mo, d, hh, mm, ss = m.groups()
        return f"{y}-{mo}-{d}T{hh or '00'}:{mm or '00'}:{ss or '00'}"
    try:
        from datetime import datetime
        for fmt in ("%d %B %Y %H:%M", "%d %B %Y", "%B %d, %Y %H:%M", "%B %d, %Y", "%d %b %Y %H:%M", "%d %b %Y"):
            try:
                return datetime.strptime(s, fmt).strftime("%Y-%m-%dT%H:%M:%S")
            except ValueError:
                pass
    except Exception:
        pass
    return s


def source_meta(doc: dict) -> dict:
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    flat = {**{_norm_key(k): v for k, v in meta.items()}, **{_norm_key(k): v for k, v in doc.items() if k != "text"}}
    hdr = _header(doc.get("text", ""))
    source = _pick(flat, SOURCE_KEYS) or _pick(hdr, SOURCE_KEYS)
    stype = _pick(flat, TYPE_KEYS) or _pick(hdr, TYPE_KEYS)
    published = _pick(flat, TIME_KEYS) or _pick(hdr, TIME_KEYS)
    synthetic = 1 if doc.get("synthetic") is True or meta.get("synthetic") is True else 0
    return {"synthetic": synthetic, "source": str(source)[:200], "source_type": str(stype)[:100],
            "published": normalise_time(str(published))[:40],
            "is_source_record": 1 if (synthetic and (source or stype) and published) else 0}


if __name__ == "__main__":
    path = sys.argv[1]
    keys, hdr_keys, types, n, nrec = Counter(), Counter(), Counter(), 0, 0
    for line in open(path, encoding="utf-8"):
        d = json.loads(line)
        if not d.get("synthetic"):
            continue
        n += 1
        keys.update(k for k in d if k != "text")
        hdr_keys.update(_header(d.get("text", "")))
        m = source_meta(d)
        nrec += m["is_source_record"]
        types[(m["source_type"] or "?", round(trust_of(m["source_type"], m["source"]), 1))] += 1
    print(f"synthetic docs: {n}, detected as source records: {nrec}")
    print("JSON keys:", dict(keys))
    print("text header keys:", dict(hdr_keys.most_common(20)))
    print("source_type -> trust:", dict(types))
