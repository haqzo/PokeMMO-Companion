"""Preserve reviewed logical item identities across local/reference refreshes."""
from collections import Counter
from pathlib import Path
import re


def _name(value):
    return re.sub(r"\s+", " ", (value or "").replace("\\n", " ")).strip().lower() if isinstance(value, str) else ""


def _raw_ids(group):
    records = group.get("records") or []
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        return frozenset()
    ids = [r.get("id") for r in records]
    return frozenset(ids) if all(type(i) is int for i in ids) and len(ids) == len(set(ids)) else frozenset()


def stabilize_defog(group):
    """Only called after grouping by exact normalized name and description."""
    if _name(group.get("name")) == "hm - defog" and _raw_ids(group) == {1908, 8424}:
        group["id"] = 8424
        group["records"].sort(key=lambda r: r["id"] != 8424)
        canonical = group["records"][0]
        if canonical.get("has_icon"):
            group["icon"] = f"{canonical['icon_id']}.png"
    return group


def _compatible(new, old):
    n, o = _raw_ids(new), _raw_ids(old)
    if not n or not o or new.get("id") not in n or old.get("id") not in o:
        return False
    if new["id"] != old["id"] or not _name(new.get("name")) or _name(new.get("name")) != _name(old.get("name")):
        return False
    return n == o or (new["id"] == 8424 and _name(new["name"]) == "hm - defog" and n == {8424, 1908} and o == {8424})


def _unique_groups(catalog):
    if not isinstance(catalog, dict) or not isinstance(catalog.get("groups"), list):
        return {}
    groups = [g for g in catalog["groups"] if isinstance(g, dict)]
    ids = Counter(g.get("id") for g in groups if type(g.get("id")) is int)
    raw = Counter(i for g in groups for i in _raw_ids(g))
    return {g["id"]: g for g in groups if type(g.get("id")) is int and ids[g["id"]] == 1
            and _raw_ids(g) and all(raw[i] == 1 for i in _raw_ids(g))}


def inherit_item_metadata(catalog, previous, *, private_assets=None):
    """Fill missing labels, never replace reference facts or provider identity.

    Optional private artwork is accepted only from the actual local icon directory,
    after checking stable identity and exact raw icon IDs. No database changes.
    """
    if not catalog or not previous:
        return catalog
    old = _unique_groups(previous)
    current = _unique_groups(catalog)
    for key, group in current.items():
        prior = old.get(key)
        if not prior or not _compatible(group, prior):
            continue
        for lang, value in (prior.get("names") or {}).items():
            if isinstance(value, str) and value:
                group.setdefault("names", {}).setdefault(lang, value)
        # Private descriptions are only inherited on an exact description match,
        # or when the authoritative reference intentionally omits description prose.
        if private_assets is not None and "desc" not in group and isinstance(prior.get("desc"), str):
            group["desc"] = prior["desc"]
        if "desc" in group and group.get("desc") == prior.get("desc"):
            for lang, value in (prior.get("descs") or {}).items():
                if isinstance(value, str) and value:
                    group.setdefault("descs", {}).setdefault(lang, value)
        if private_assets is not None:
            folder = Path(private_assets)
            known = {r["id"]: r.get("icon_id") for r in prior["records"]}
            group.pop("icon", None)
            for record in group["records"]:
                icon_id = record.get("icon_id")
                present = (type(icon_id) is int and known.get(record["id"]) == icon_id
                           and (folder / f"{icon_id}.png").is_file())
                record["has_icon"] = present
                if present and not group.get("icon"):
                    group["icon"] = f"{icon_id}.png"
    langs = set(catalog.get("langs") or [])
    for group in catalog.get("groups", []):
        langs.update((group.get("names") or {}).keys())
        langs.update((group.get("descs") or {}).keys())
    catalog["langs"] = sorted(langs)
    if private_assets is not None and isinstance(catalog.get("stats"), dict):
        records = [r for g in catalog.get("groups", []) for r in g.get("records", [])]
        with_icon = sum(bool(r.get("has_icon")) for r in records)
        catalog["stats"].update(with_icon=with_icon, missing_icon=len(records)-with_icon)
    return catalog
