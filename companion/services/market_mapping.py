"""Reviewed raw item identity crosswalk, not a copy of Hub metadata.

Source: PokeMMO-Tools/pokemmo-hub a4020e9c82e625fe2ef5a315df5524b45e089c62.
Offline review: GitHub Actions 48852180076. Exact names + raw IDs only;
17 mismatched raw names, ambiguous groups and duplicate local names excluded.
The bundled catalog deliberately omits item description prose. This map
requires the exact reviewed bundled reference and the same raw group/name
identity in the active catalog (including after a signed reference reload).
"""
from __future__ import annotations
from collections import Counter
import hashlib
import json
import threading
import unicodedata
from ..config import BUNDLED_DATA_DIR
from .dex import load_bundled_items

SOURCE_REVISION="a4020e9c82e625fe2ef5a315df5524b45e089c62"
REFERENCE_SHA256="1c7a5649a437cf1e8cec72b0b0e4e80e52f61e82332ed513f51b251864eb1af1"
# Full identity digest independently reproduced from the old reviewed and fresh private catalogs.
REVIEWED_IDENTITY_SHA256="38da646483cccc05f0a996c8ebfc3ff15a5b524328bde300b26bb3c6bac6056f"
ID_SHA256="548e6f68787bf4cb8b105412bb9cb64e2eed1b38fb7a5583af9a9cec341054be"
# Ranges compactly encode the exact reviewed set, not guessed ID arithmetic.
RANGES="121-132,259,261,266,268-270,272-275,278-284,288,349-350,352-353,356,359,361-376,1000-1004,1018-1046,1050-1065,1090-1091,1100,1103,1106-1120,1122-1124,1126-1131,1179-1199,1211,1215,1217,1225-1247,1249-1267,1270-1296,1299,1302-1333,1335-1340,1400-1445,1447-1518,1520-1526,1534-1539,1542-1543,1547,1570-1586,1592-1613,1615-1619,1621,1623,1625-1626,1629-1634,1636-1641,1643,1645,1647-1652,1655-1656,1658-1659,1661-1667,1669,1672-1681,1683-1689,1692,1696-1713,1715-1716,1723,1725-1726,1729,1731-1736,1738-1740,1744-1746,1749-1750,1752,1754-1762,1764,1900-1903,2256-2318,2320-2338,2340-2349,2351-2376,2378-2381,2383-2395,2398-2478,2480-2495,2499,2503-2504,2506-2507,2510-2513,2517,2521,2526,2535,2554,2558-2560,2562-2563,2565-2566,2771-2773,2776-2777,2780,2784-2787,3029,3031,3044-3047,3280-3348,3353,3358-3376,3378-3390,3536-3547,3549-3655,3657-3662,3664-3669,3671-3714,3716-3725,3793-3794,3797-3803,3805-3811,4048-4050,4304-4310,4560-4561,4576-4587,4591-4594,4597,4600-4606,4609-4611,4617-4627,4631,4635-4636,4639-4640,4647-4679,4681,4683-4685,4687,4689-4716,4718-4719,4721-4725,4727-4728,4816-4828,4833,4844,4846,4856,4867-4868,4873,4878,5002-5004,5006-5016,5018-5021,5023-5025,5027-5030,5034,5036-5043,5045-5049,5051-5063,5065,5069,5071-5078,5080-5098,5106-5112,5116-5119,5134-5166,5168-5176,5178-5183,5201-5208,5213-5224,5226-5259,5265-5327,5329-5333,5335-5338,5340-5344,5346-5354,5356-5364,5366-5377,5381,5383-5384,5386-5392,5394-5396,5399-5419,5428-5434,5436-5441,5443,5448-5449,5451-5452,5454-5455,5458-5462,5464-5465,5468-5474,5477-5478,5480-5482,5484-5502,5505-5533,5537-5571,5574-5618,5620-5621,5623-5625,8137-8148"

def approved_ids():
    out=[]
    for part in RANGES.split(","):
        a,sep,b=part.partition("-")
        out.extend(range(int(a),int(b if sep else a)+1))
    if len(out)!=1789 or len(set(out))!=1789 or hashlib.sha256(",".join(map(str,out)).encode()).hexdigest()!=ID_SHA256:
        raise ValueError("Reviewed Hub mapping digest mismatch")
    return frozenset(out)

def norm_name(value):
    return " ".join(unicodedata.normalize("NFKC",value).casefold().split()) if isinstance(value,str) else ""

def group_identity(g):
    return norm_name(g.get("name")),tuple(sorted({r["id"] for r in g.get("records",[]) if type(r.get("id")) is int}))

def identities(catalog,ids):
    groups=(catalog or {}).get("groups",[])
    name_counts=Counter(norm_name(g.get("name")) for g in groups)
    raw_counts=Counter(i for g in groups for i in group_identity(g)[1])
    group_counts=Counter(g.get("id") for g in groups)
    out={}
    for g in groups:
        name,raw=group_identity(g)
        candidates=ids.intersection(raw)
        if (g.get("category")=="placeholder" or not name or name_counts[name]!=1
            or len(candidates)!=1 or any(raw_counts[i]!=1 for i in raw)
            or type(g.get("id")) is not int or group_counts[g["id"]]!=1):
            continue
        pid=next(iter(candidates))
        out[pid]=(g["id"],(name,raw))
    return out

def reviewed_identity_digest(rows):
    serial = [[pid, local_id, name, list(raw)] for pid, (local_id, (name, raw)) in sorted(rows.items())]
    return hashlib.sha256(json.dumps(serial, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


class HubIdentityMap:
    def __init__(self):
        self._lock=threading.Lock()
        self._baseline=None
        self._catalog=None
        self._resolved={}
        self.error=None

    def _load(self):
        try:
            if hashlib.sha256((BUNDLED_DATA_DIR/"reference"/"items.json.gz").read_bytes()).hexdigest()!=REFERENCE_SHA256:
                raise ValueError("Reviewed reference has changed")
            ids=approved_ids()
            baseline=identities(load_bundled_items(),ids)
            if set(baseline)!=ids or reviewed_identity_digest(baseline)!=REVIEWED_IDENTITY_SHA256:
                raise ValueError("Reviewed identities no longer resolve exactly")
            return baseline
        except (OSError,ValueError,TypeError,KeyError):
            self.error="mapping_unavailable"
            return {}

    def resolve(self,catalog):
        with self._lock:
            if self._baseline is None:self._baseline=self._load()
            if catalog is not self._catalog:
                current=identities(catalog,set(self._baseline))
                self._resolved={local_id:pid for pid,(local_id,identity) in current.items()
                                if identity==self._baseline[pid][1]}
                self._catalog=catalog
            # Callers receive their own lightweight ID mapping, never mutate catalog.
            return dict(self._resolved)
