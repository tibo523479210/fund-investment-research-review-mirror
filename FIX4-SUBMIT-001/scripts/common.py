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
