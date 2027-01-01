"""Bull/Bear program-level input isolation: separate packages, manifest, SHA256.
Any opponent-owned material in a package terminates that role immediately."""
from common import sha256_text, canonical

class IsolationFailure(Exception): pass

def build_package(role, materials):
    """materials: list of {name, owner: common|bull|bear|..., content}.
    Bull may receive common+bull only; Bear common+bear only."""
    if role not in ("bull", "bear"):
        raise IsolationFailure(f"isolation packages only for bull/bear, got {role}")
    allowed = {"common", role}
    files, failures = [], []
    for m in materials:
        if m.get("owner") not in allowed:
            failures.append({"role": role, "file": m.get("name"), "owner": m.get("owner"),
                             "reason": "opponent/foreign material in blind-opening package"})
        else:
            files.append({"name": m["name"], "owner": m["owner"],
                          "sha256": sha256_text(m["content"]), "bytes": len(m["content"].encode())})
    if failures:
        raise IsolationFailure(f"isolation failure for {role}: {failures}; role terminated")
    pkg = {"role": role, "files": files}
    pkg["package_sha256"] = sha256_text(canonical(pkg))
    pkg["content"] = "\n\n".join(f"## {m['name']}\n{m['content']}" for m in materials)
    return pkg

def verify_package(pkg, materials):
    rebuilt = build_package(pkg["role"], materials)
    return rebuilt["package_sha256"] == pkg["package_sha256"]
