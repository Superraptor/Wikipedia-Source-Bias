"""Country-code TLD -> country, sourced from Wikidata instead of by hand.

The 73-entry table in `heuristics_data.py` was written by us: an unsourced
assertion about which country owns which suffix, that only ever grew when
somebody noticed a gap. Wikidata already holds the same fact, as P78
("top-level Internet domain"), maintained under CC0 by people who care about
it. 24% of the analysed corpus had no country at all, and `.ad`, `.ir`, `.lb`,
`.sn` ... were simply absent from our list.

The import reproduces 68 of those 73 rows exactly, so the hand-written table
shrinks to the five that state a reason to differ; see TLD_GEOGRAPHY_OVERRIDES.

WHO A ccTLD BELONGS TO. IANA delegates a ccTLD to the holder of the matching
ISO 3166-1 alpha-2 code, so that is the rule used here rather than a popularity
guess -- and it is what makes the import trustworthy enough to delete a curated
table over. Concretely:

  * only entities that hold an ISO 3166-1 code (P297) are eligible. That is the
    definition of a country code, and it is also what keeps `.google`, `.sncf`,
    `.onion`, `.scot` and `.bayern` out: a brand or a region has no such code,
    and importing them would have reported a source's country as "Bavaria".
    The European Union is the one documented exception -- `.eu` is an
    exceptionally reserved code, so Q458 is admitted explicitly;
  * dissolved entities (P576) are excluded, which is what removes British Hong
    Kong from `.hk` and the Soviet Union from `.su`;
  * micronations (P31/P279* Q188443) are excluded, which is what removes the
    Principality of Sealand from its rival claim to `.eu`;
  * where candidates still tie, the one whose ISO code MATCHES the suffix wins.
    This is what settles `.dk` on Denmark rather than the Kingdom of Denmark,
    and it is also what quietly discards the districts, the regional
    governments and the two commercial websites that hold a P78 statement.

Together those leave zero unresolved ambiguity across 248 suffixes. Anything
that did stay ambiguous would be DROPPED, not guessed, and recorded in the
snapshot metadata so the gap stays visible.

The snapshot lives in `tld_snapshot.json` NEXT TO THIS MODULE, and is committed.
It is deliberately not in the shared `cachestore`: that store is a MariaDB table
on Toolforge and a set of repo-root JSON files under the CLI, so the same
checkout would resolve `.sn` differently depending on which tier ran it, and the
web tier would have started with an empty table. Shipping the snapshot as
package data means every tier gets the same one, `pip install .` carries it, and
an analysis never waits on WDQS. Nothing here touches the network unless asked:

    python -m wikipedia_sources_bias.tld_geography --refresh

`region` is deliberately NOT taken straight from Wikidata's P30. The tool
reports "Middle East" and splits the Americas, which are editorial groupings no
continent property expresses; P30 only places a country the overrides do not.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
from typing import Any

from .heuristics_data import TLD_GEOGRAPHY_OVERRIDES

SNAPSHOT_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tld_snapshot.json"
)

_ENDPOINT = "https://query.wikidata.org/sparql"
_USER_AGENT = (
    "WikipediaSourcesBias/0.1 "
    "(https://github.com/Superraptor/Wikipedia-Source-Bias)"
)

# Only ASCII suffixes are usable. Wikidata also records the internationalised
# forms -- Israel carries both ".il" and ".ישראל" -- and a `host.endswith()`
# test against a hostname that urlparse has already punycoded would never
# match those.
_ASCII_TLD = re.compile(r"^\.[a-z]{2,63}$")

# Everything holding a P78 statement, with the four facts needed to decide who
# the suffix belongs to. The filtering is done in Python rather than in SPARQL
# on purpose: what gets excluded, and why, is then readable and unit-testable
# instead of buried in a query nobody re-reads.
#
# A class restriction (`P31/P279* wd:Q6256`) was tried and rejected: Hong Kong
# is modelled as a special administrative region rather than a country, so it
# silently lost `.hk`. The ISO-code test below is both narrower and correct.
SPARQL_QUERY = """
SELECT ?item ?itemLabel ?tld ?iso ?continentLabel ?micronation ?dissolved WHERE {
  ?item wdt:P78 ?tldItem .
  ?tldItem rdfs:label ?tld . FILTER(lang(?tld) = "en")
  OPTIONAL { ?item wdt:P297 ?iso }
  OPTIONAL { ?item wdt:P30 ?continent }
  BIND(EXISTS { ?item wdt:P31/wdt:P279* wd:Q188443 } AS ?micronation)
  BIND(EXISTS { ?item wdt:P576 ?end } AS ?dissolved)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
"""

# `.eu` is an ISO 3166-1 *exceptionally reserved* code, so the European Union
# holds no P297 and the eligibility test below would drop it -- taking
# politico.eu with it. Admitted by Q-id rather than by label, so a rename
# upstream cannot silently turn this into a match on something else.
_EU_ITEM = "Q458"

# ccTLDs the world uses as generic vanity suffixes. Wikidata is right that .io
# belongs to the Chagos Archipelago and .tv to Tuvalu; a citation sitting on
# one of them almost never does. Importing them would not fill the unmapped
# bucket, it would fill it with wrong answers -- and a wrong country is worse
# than "Unknown", which this tool reports as a finding rather than a gap.
#
# This is our editorial judgement, so it is published: /api/reference serves
# the resolved table, and these suffixes are absent from it.
#
# It applies ONLY to suffixes being imported, and it is the one judgement in
# this module that is ours rather than Wikidata's.
GENERIC_USE_CCTLDS = frozenset({
    # Sold worldwide as tech/vanity domains.
    ".io", ".ai", ".tv", ".cc", ".fm", ".gg", ".sh", ".st", ".to", ".ws",
    ".nu", ".im", ".gl", ".ly",
    # Registries that hand out domains free at scale, so the suffix says
    # nothing about who is publishing.
    ".tk", ".ml", ".ga", ".cf", ".gq",
})

# Never importable regardless of what Wikidata says, because they carry no
# country signal by construction. `backend/analyzer.py` treats these as the
# reason code `generic_tld`.
_NEVER_IMPORT = frozenset({".com", ".net", ".org", ".info", ".biz"})

# P30 gives continents; this tool reports regions. Only the unambiguous half of
# that mapping is encoded -- "Eurasia" and "Antarctica" are deliberately absent
# (Eurasia only ever appears alongside Europe or Asia, and Antarctica is not a
# region this tool reports).
_CONTINENT_TO_REGION = {
    "Europe": "Europe",
    "Asia": "Asia",
    "Africa": "Africa",
    "North America": "North America",
    "South America": "South America",
    "Oceania": "Oceania",
    "Insular Oceania": "Oceania",
}

# Applied when a country has several continents, so the imported region does
# not depend on the order WDQS happened to return rows in. Russia and Turkey
# are the cases that matter: Russia lands in Europe, Turkey in the Middle East.
_REGION_PRECEDENCE = (
    "Europe", "North America", "South America", "Asia", "Africa", "Oceania",
)

# "Middle East" is not a continent, so P30 cannot produce it -- it would place
# Jordan in "Asia" while Israel, Turkey and Saudi Arabia sit in "Middle East".
# Two spellings of one region inside one distribution is the exact bug
# `backend/analyzer.py` opens with, so the grouping is spelled out here.
#
# This is the set `backend/analyzer.py:REGION_MAP` already calls Middle East,
# plus the states it simply never listed. Egypt is NOT here: REGION_MAP places
# it in Africa, and reversing that is not this change's call to make.
_MIDDLE_EAST = frozenset({
    "Bahrain", "Iran", "Iraq", "Israel", "Jordan", "Kuwait", "Lebanon",
    "Oman", "Palestine", "Qatar", "Saudi Arabia", "State of Palestine",
    "Syria", "Turkey", "United Arab Emirates", "Yemen",
})

_lock = threading.Lock()
_merged: dict[str, tuple[str, str]] | None = None
_suffixes: list[str] | None = None


def _load_snapshot() -> dict[str, Any]:
    """Read the committed snapshot. A missing or corrupt one is not fatal:
    the overrides alone still answer, for the five suffixes they name."""
    try:
        with open(SNAPSHOT_PATH, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _normalise_entries(raw: Any) -> dict[str, tuple[str, str]]:
    """The snapshot is JSON, so pairs come back as lists."""
    out: dict[str, tuple[str, str]] = {}
    if not isinstance(raw, dict):
        return out
    for tld, pair in raw.items():
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            country, region = pair
            if isinstance(country, str) and isinstance(region, str) and country:
                out[str(tld)] = (country, region)
    return out


def _table() -> tuple[dict[str, tuple[str, str]], list[str]]:
    """The memoised table and its match order, as one consistent pair.

    Handed out together on purpose. Sources are analysed concurrently, so a
    caller that fetched the table and then read the suffix list separately
    could have `reset_cache()` land in between and silently resolve every host
    against an empty list.
    """
    global _merged, _suffixes
    with _lock:
        if _merged is None or _suffixes is None:
            merged = _normalise_entries(_load_snapshot().get("entries"))
            # Overrides last, so a stated disagreement always wins.
            merged.update(TLD_GEOGRAPHY_OVERRIDES)
            _merged = merged
            # Longest suffix first: with a table this size, ".co.uk" and ".uk"
            # both match bbc.co.uk and insertion order is no longer a
            # defensible tie-breaker.
            _suffixes = sorted(merged, key=len, reverse=True)
        return _merged, _suffixes


def get_tld_geography() -> dict[str, tuple[str, str]]:
    """The effective suffix -> (country, region) table.

    The committed Wikidata snapshot, overlaid by the overrides. Reads the
    file once and memoises; never touches the network.
    """
    return _table()[0]


def reset_cache() -> None:
    """Drop the memoised table. For tests, and after a refresh."""
    global _merged, _suffixes
    with _lock:
        _merged = None
        _suffixes = None


def resolve(host: str) -> tuple[str | None, str | None, str | None]:
    """(country, region, matched_suffix) for a hostname, or three Nones.

    Returning the suffix matters: the caller also derives a language from it,
    and used to run a *second* loop over the table to do so. With unordered
    dict iteration and two independent `break`s, the country and the language
    could come from two different suffixes of the same host.
    """
    if not host:
        return None, None, None
    table, suffixes = _table()
    host = host.lower().rstrip(".")
    for suffix in suffixes:
        if host.endswith(suffix):
            country, region = table[suffix]
            return country, region, suffix
    return None, None, None


def snapshot_meta() -> dict[str, Any]:
    """Provenance of the imported half of the table."""
    meta = _load_snapshot().get("meta")
    return dict(meta) if isinstance(meta, dict) else {}


def data_version() -> str:
    """Short content hash of the *effective* table.

    `provenance.METHOD_VERSION` fingerprints the code, and the code no longer
    contains this data. Without a second identifier, two checkouts holding
    different snapshots would report the same method_version for results that
    are not comparable -- which is the failure `provenance.py` exists to
    prevent.
    """
    table = get_tld_geography()
    payload = json.dumps(
        {k: list(v) for k, v in sorted(table.items())},
        sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _region_for(country: str, continents: set[str]) -> str | None:
    if country in _MIDDLE_EAST:
        return "Middle East"
    regions = {
        _CONTINENT_TO_REGION[c] for c in continents if c in _CONTINENT_TO_REGION
    }
    if not regions:
        return None
    if len(regions) == 1:
        return regions.pop()
    for candidate in _REGION_PRECEDENCE:
        if candidate in regions:
            return candidate
    return None


def _eligible(claimant: dict[str, Any]) -> bool:
    """Can this entity hold a country-code TLD at all?

    IANA delegates a ccTLD to the holder of the matching ISO 3166-1 code, so
    holding one (P297) is the test -- not "looks like a country". It is what
    keeps `.google`, `.sncf`, `.bayern` and `.scot` out of a table of
    countries: a brand or a region has no ISO 3166-1 code, and importing them
    would have reported a source's country as "Bavaria".
    """
    if claimant["dissolved"] or claimant["micronation"]:
        return False
    return bool(claimant["iso"]) or claimant["qid"] == _EU_ITEM


def _rows_to_entries(rows: list[dict[str, Any]]) -> tuple[
    dict[str, tuple[str, str]], dict[str, list[str]], list[str], list[str]
]:
    """Fold SPARQL rows into entries, plus what was dropped and why.

    Returns (entries, ambiguous, refused, no_region). The three rejection
    buckets are kept apart because they mean different things: `refused` is our
    judgement, `no_region` is a gap in Wikidata, `ambiguous` is a modelling
    question upstream. Merged into one list they would read as one problem.
    """
    candidates: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        tld = (row.get("tld") or "").strip()
        country = (row.get("itemLabel") or "").strip()
        if not country or not _ASCII_TLD.match(tld):
            continue
        claimant = candidates.setdefault(tld, {}).setdefault(country, {
            "qid": (row.get("item") or "").rsplit("/", 1)[-1],
            "iso": set(),
            "continents": set(),
            "micronation": False,
            "dissolved": False,
        })
        if row.get("iso"):
            claimant["iso"].add(row["iso"].strip().upper())
        if row.get("continentLabel"):
            claimant["continents"].add(row["continentLabel"].strip())
        if row.get("micronation") == "true":
            claimant["micronation"] = True
        if row.get("dissolved") == "true":
            claimant["dissolved"] = True

    entries: dict[str, tuple[str, str]] = {}
    ambiguous: dict[str, list[str]] = {}
    refused: list[str] = []
    no_region: list[str] = []

    for tld, claimants in candidates.items():
        if tld in TLD_GEOGRAPHY_OVERRIDES:
            # An override decides. Recording it as an import would be a lie
            # about where the value came from.
            continue
        if tld in _NEVER_IMPORT or tld in GENERIC_USE_CCTLDS:
            refused.append(tld)
            continue

        eligible = {n: c for n, c in claimants.items() if _eligible(c)}
        if not eligible:
            continue

        names = list(eligible)
        if len(names) > 1:
            # Several holders left: the one whose ISO code IS this suffix wins.
            # That settles .dk on Denmark rather than the Kingdom of Denmark,
            # and discards the districts and regional governments that also
            # carry a P78 statement.
            exact = [n for n in names if tld[1:].upper() in eligible[n]["iso"]]
            if len(exact) == 1:
                names = exact
        if len(names) > 1:
            ambiguous[tld] = sorted(names)
            continue

        country = names[0]
        region = _region_for(country, eligible[country]["continents"])
        if not region:
            # Ascension, Bouvet Island, Antarctica: real ISO code holders with
            # no continent on Wikidata. A region the frontend cannot translate
            # is not an improvement on "Unknown".
            no_region.append(tld)
            continue
        entries[tld] = (country, region)

    return entries, ambiguous, sorted(refused), sorted(no_region)


def fetch_from_wikidata(timeout: int = 60) -> list[dict[str, Any]]:
    """Run the P78 query. The only function here that hits the network."""
    import requests

    response = requests.get(
        _ENDPOINT,
        params={"query": SPARQL_QUERY, "format": "json"},
        headers={"User-Agent": _USER_AGENT,
                 "Accept": "application/sparql-results+json"},
        timeout=timeout,
    )
    response.raise_for_status()
    bindings = response.json().get("results", {}).get("bindings", [])
    return [
        {key: val.get("value", "") for key, val in binding.items()}
        for binding in bindings
    ]


def refresh(rows: list[dict[str, Any]] | None = None,
            fetched_at: str | None = None,
            path: str | None = None) -> dict[str, Any]:
    """Re-import the table from Wikidata and write the snapshot.

    `rows`, `fetched_at` and `path` are injectable so this is testable without
    the network and reproducible from a fixture.
    """
    if rows is None:
        rows = fetch_from_wikidata()

    entries, ambiguous, refused, no_region = _rows_to_entries(rows)
    if fetched_at is None:
        from datetime import datetime, timezone
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    meta = {
        "source": "Wikidata P78 (top-level Internet domain), CC0",
        "endpoint": _ENDPOINT,
        "query_sha256": hashlib.sha256(
            SPARQL_QUERY.encode("utf-8")).hexdigest()[:12],
        "fetched_at": fetched_at,
        "imported": len(entries),
        "overrides": len(TLD_GEOGRAPHY_OVERRIDES),
        # Kept rather than dropped silently, and kept apart: each of these is
        # a different kind of gap, and only the first one is ours.
        "refused_generic_use": refused,
        "ambiguous": ambiguous,
        "no_region_on_wikidata": no_region,
    }
    snapshot = {
        "meta": meta,
        "entries": {k: list(v) for k, v in sorted(entries.items())},
    }

    target = path or SNAPSHOT_PATH
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=2, ensure_ascii=False, sort_keys=True)
        handle.write("\n")
    if target == SNAPSHOT_PATH:
        reset_cache()
    return meta


def _main(argv: list[str]) -> int:
    if "--refresh" not in argv:
        print(__doc__)
        print(f"\ncurrent table: {len(get_tld_geography())} suffixes "
              f"(data_version {data_version()})")
        meta = snapshot_meta()
        if meta:
            print(f"snapshot fetched {meta.get('fetched_at')}, "
                  f"{meta.get('imported')} imported")
        return 0

    print("querying Wikidata for P78 ...", file=sys.stderr)
    meta = refresh()
    print(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"\neffective table: {len(get_tld_geography())} suffixes "
          f"({meta['imported']} imported + {meta['overrides']} overrides), "
          f"data_version {data_version()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
