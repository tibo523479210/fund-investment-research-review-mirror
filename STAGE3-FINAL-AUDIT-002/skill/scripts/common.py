"""Shared constants/utilities. Rules authority: ../SKILL.md"""
import hashlib, json, os
DECISION_STATES = ["ADD_RESEARCH", "REDUCE_RESEARCH", "HOLD_OBSERVE", "DEFER_DECISION"]
LABELS_ZH = {"ADD_RESEARCH": "加仓研究", "REDUCE_RESEARCH": "减仓研究",
             "HOLD_OBSERVE": "继续持有观察", "DEFER_DECISION": "暂缓决策"}
ROLES = ["bull", "bear", "rebuttal", "audit", "risk", "chair"]
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def sha256_text(s): return hashlib.sha256(s.encode("utf-8")).hexdigest()
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""): h.update(chunk)
    return h.hexdigest()
def canonical(obj): return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
def load_config(path=None):
    import yaml
    with open(path or os.path.join(SKILL_DIR, "config/defaults.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)
def validate_schema(instance, schema_name):
    """Return list of error strings (empty = valid). Illegal enum/missing/type -> errors."""
    try:
        import jsonschema
    except ImportError:
        return ["jsonschema not available; cannot validate"]
    with open(os.path.join(SKILL_DIR, "schemas", schema_name), encoding="utf-8") as f:
        schema = json.load(f)
    v = jsonschema.Draft7Validator(schema)
    return [f"{list(e.path)}: {e.message}" for e in sorted(v.iter_errors(instance), key=str)]


# ---- fix5: strict dates, research identity normalization, peak clock ----
import datetime as _dt, re as _re, unicodedata as _ud
def parse_date_strict(v, name="date"):
    """Strict YYYY-MM-DD real calendar date; anything else raises (no
    string-compare fallback, no default pass)."""
    if not isinstance(v, str) or not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError(f"{name} must be strict YYYY-MM-DD, got {v!r}")
    try: return _dt.date.fromisoformat(v)
    except ValueError: raise ValueError(f"{name} not a real calendar date: {v!r}")
def parse_ts_strict(v, name="timestamp"):
    """ISO timestamp WITH explicit timezone required; naive = ambiguous, reject."""
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{name} must be ISO timestamp string, got {v!r}")
    s = v.strip().replace("Z", "+00:00") if v.strip().endswith("Z") else v.strip()
    try: t = _dt.datetime.fromisoformat(s)
    except ValueError: raise ValueError(f"{name} unparseable: {v!r}")
    if t.tzinfo is None:
        raise ValueError(f"{name} lacks explicit timezone (ambiguous, default block): {v!r}")
    return t
def normalize_fund_code(code):
    s = _ud.normalize("NFKC", str(code or "")).strip().upper()
    s = _re.sub(r"[\s\u200b-]", "", s)
    return s.zfill(6) if s.isdigit() else s
def normalize_research_key(key, aliases=None):
    """Canonical research identity: NFKC, casefold, whitespace/zero-width
    removed, separator variants unified, numeric fund code zero-padded,
    configured aliases mapped. Changing spelling cannot reset budget/veto."""
    s = _ud.normalize("NFKC", str(key or "")).strip().casefold()
    s = _re.sub(r"[\s\u200b\u3000]+", "", s)
    s = _re.sub(r"[/|_\\]+", ":", s)
    s = _re.sub(r":{2,}", ":", s).strip(":")
    parts = s.split(":")
    if parts and parts[0].isdigit(): parts[0] = parts[0].zfill(6)
    s = ":".join(parts)
    if aliases:
        amap = {}
        for a, c in aliases.items():
            aa = _ud.normalize("NFKC", str(a)).strip().casefold()
            aa = _re.sub(r"[\s\u200b\u3000]+", "", aa)
            amap[aa] = c
        if s in amap: s = normalize_research_key(amap[s])
        elif parts and parts[0] in amap:
            s = normalize_research_key(amap[parts[0]] + ":" + ":".join(parts[1:]))
    if not s: raise ValueError("research_key empty after normalization")
    return s
def is_peak_time(when, holidays=()):
    """DeepSeek peak: Asia/Shanghai weekday 09-12,14-18, excl. holidays.
    Naive datetime treated as Asia/Shanghai wall time."""
    try:
        from zoneinfo import ZoneInfo
        sh = ZoneInfo("Asia/Shanghai")
    except Exception:
        sh = _dt.timezone(_dt.timedelta(hours=8))
    t = when.replace(tzinfo=sh) if when.tzinfo is None else when.astimezone(sh)
    if t.weekday() >= 5: return False
    hol = {str(h) for h in (holidays or ())}
    if t.date().isoformat() in hol: return False
    return (9 <= t.hour < 12) or (14 <= t.hour < 18)
