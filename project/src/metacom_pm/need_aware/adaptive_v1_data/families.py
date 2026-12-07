"""Source-family closure before partitioning, independent of response outcomes."""
from collections import defaultdict
import unicodedata

from .artifacts import digest, unique


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def components(rows):
    """Join explicit provenance, owner and exact normalized source fingerprints.

    Near-duplicate candidates require a separate reviewed link; similarity is not
    itself proof of shared people. All external links are preserved in the hash.
    """
    unique(rows, "source_id")
    parent = {}

    def root(key):
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def join(a, b):
        parent[root(a)] = root(b)

    for row in rows:
        sid = "source:" + row["source_id"]
        root(sid)
        if row.get("owner_id"):
            join(sid, "owner:" + row["owner_id"])
        for key in row.get("fingerprints", []):
            join(sid, "fingerprint:" + key)
        for key in row.get("derived_from", []) + row.get("reviewed_near_duplicate_ids", []):
            join(sid, "source:" + key)
    groups = defaultdict(list)
    for row in rows:
        groups[root("source:" + row["source_id"])].append(row)
    return {"nacf-" + digest(sorted(r["source_id"] for r in members))[:24]: members
            for members in groups.values()}


def allocate(rows, *, dev_count=60, fit_count=240, seed=20261207):
    groups = components(rows)
    eligible = []
    fixed = {}
    for family, members in groups.items():
        inherited = {r.get("inherited_split") for r in members} - {None}
        if any(r.get("excluded_reasons") for r in members) or inherited - {"fit"}:
            fixed[family] = ("locked", "inherited protection or unresolved source")
        elif inherited == {"fit"}:
            fixed[family] = ("fit", "inherited fit; never promoted into new dev")
        else:
            eligible.append(family)
    eligible.sort(key=lambda f: digest([seed, f]))
    chosen_dev = set(eligible[:dev_count])
    chosen_fit = set(eligible[dev_count:dev_count + fit_count])
    out = []
    for family, members in sorted(groups.items()):
        split, reason = fixed.get(family, ("dev", "fixed new development") if family in chosen_dev else
            ("fit", "fixed new fit candidate") if family in chosen_fit else ("locked", "unselected reserve"))
        ids = sorted(r["source_id"] for r in members)
        out.append(dict(family_id=family, connected_ids=ids, split=split, reason=reason,
                        manifest_sha256=digest([r for r in sorted(members, key=lambda r:r["source_id"])])))
    return out
