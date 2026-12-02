#!/usr/bin/env python3
"""Combine the shipped base catalog and verified compiler-rule delta, without search."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from prefix_classifier import ClassLibrary


def build(output, active=False):
    base_path = HERE.parent / "verified/classes.phase.json"
    delta_path = HERE / "classes.phase.json"
    report = json.loads((HERE / "verification.json").read_text(encoding="utf-8"))
    if hashlib.sha256(delta_path.read_bytes()).hexdigest() != report["delta_sha256"]:
        raise ValueError("compiler delta does not match its verification report")
    base = json.loads(base_path.read_text(encoding="utf-8"))
    delta = json.loads(delta_path.read_text(encoding="utf-8"))
    if (base["schema"], base["equivalence"]) != (delta["schema"], delta["equivalence"]):
        raise ValueError("catalog schemas/semantics differ")
    classes = {c["id"]: c for c in base["classes"]}
    # Delta entries also extend two existing classes; keep each complete replacement.
    classes.update({c["id"]: c for c in delta["classes"]})
    merged = dict(base, classes=sorted(classes.values(), key=lambda c: c["id"]))
    ClassLibrary.from_dict(merged)
    encoded = json.dumps(merged, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    if digest != report["sha256"]:
        raise ValueError("merged catalog does not match the verified catalog hash")
    source_digest = digest
    if active:
        from prefix_classifier.boundary_links import BoundaryRuleIndex

        library = ClassLibrary.from_dict(merged)
        index = BoundaryRuleIndex(library)
        selected = {key[0] for key in index.by_witness}
        merged = library.to_dict()
        merged["classes"] = [c for c in merged["classes"] if c["id"] in selected]
        encoded = json.dumps(merged, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(encoded).hexdigest()
    protected = {base_path.resolve(), delta_path.resolve(), (HERE / "verification.json").resolve()}
    if output.resolve() in protected:
        raise ValueError("output must not overwrite a source catalog or report")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encoded)
    return dict(
        classes=len(merged["classes"]),
        members=sum(len(c["members"]) for c in merged["classes"]),
        sha256=digest,
        source_sha256=source_digest,
        output=str(output),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", "-o", type=Path, required=True)
    parser.add_argument(
        "--active",
        action="store_true",
        help="emit complete classes used by the concrete guided matcher",
    )
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.output, args.active)))
    except (OSError, ValueError) as exc:
        parser.exit(1, "error: %s\n" % exc)
