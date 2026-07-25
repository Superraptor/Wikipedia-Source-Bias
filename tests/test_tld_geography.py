"""The TLD table, half curated and half imported from Wikidata.

The properties worth pinning are not "does .sn resolve to Senegal" -- that is
Wikidata's job and it can change. They are the invariants of the merge: the
seed is never overridden, an ambiguous suffix is dropped rather than guessed,
the vocabulary stays canonical, and analysing a page never waits on WDQS.
"""
import pytest

from analyzer import REGIONS
from wikipedia_sources_bias import tld_geography
from wikipedia_sources_bias.analysis import analyze_source_bias
from wikipedia_sources_bias.heuristics_data import TLD_GEOGRAPHY_MAP as SEED


@pytest.fixture
def isolated_snapshot(tmp_path, monkeypatch):
    """Point the module at a snapshot the test owns, never the committed one."""
    path = tmp_path / "tld_snapshot.json"
    monkeypatch.setattr(tld_geography, "SNAPSHOT_PATH", str(path))
    tld_geography.reset_cache()
    yield path
    tld_geography.reset_cache()


def _row(country, tld, continent=""):
    return {"itemLabel": country, "tld": tld, "continentLabel": continent}


# --- the merge -------------------------------------------------------------

def test_seed_is_never_overridden_by_wikidata(isolated_snapshot):
    """Wikidata says .nl is the Kingdom of the Netherlands. The seed says
    Netherlands, every other table in the tool says Netherlands, and the seed
    is what a curated decision is for."""
    tld_geography.refresh(path=str(isolated_snapshot), rows=[_row("Kingdom of the Netherlands", ".nl", "Europe")],
                          fetched_at="2026-01-01T00:00:00Z")
    assert tld_geography.get_tld_geography()[".nl"] == ("Netherlands", "Europe")


def test_ambiguous_suffixes_are_dropped_not_guessed(isolated_snapshot):
    meta = tld_geography.refresh(
        path=str(isolated_snapshot),
        rows=[_row("Somewhere", ".zz", "Europe"), _row("Elsewhere", ".zz", "Europe")],
        fetched_at="2026-01-01T00:00:00Z",
    )
    assert ".zz" not in tld_geography.get_tld_geography()
    # Dropped, but recorded: an unresolved suffix is a Wikidata modelling
    # question somebody can go and settle, not something to bury.
    assert meta["ambiguous"][".zz"] == ["Elsewhere", "Somewhere"]


def test_generic_use_cctlds_are_refused(isolated_snapshot):
    """Wikidata is right that .io is the Chagos Archipelago. A citation on a
    .io address is not, and a wrong country is worse than 'Unknown'."""
    tld_geography.refresh(path=str(isolated_snapshot), rows=[_row("British Indian Ocean Territory", ".io", "Africa")],
                          fetched_at="2026-01-01T00:00:00Z")
    assert ".io" not in tld_geography.get_tld_geography()
    assert analyze_source_bias("https://blog.example.io/x")["geography"]["country"] == "Unknown"


def test_country_with_no_usable_continent_is_skipped(isolated_snapshot):
    """A region the frontend cannot translate is not an improvement on
    'Unknown'."""
    meta = tld_geography.refresh(path=str(isolated_snapshot), rows=[_row("Nowhere", ".zz", "Antarctica")],
                                 fetched_at="2026-01-01T00:00:00Z")
    assert ".zz" not in tld_geography.get_tld_geography()
    assert ".zz" in meta["skipped_generic"]


def test_non_ascii_suffixes_are_ignored(isolated_snapshot):
    """Wikidata records ".ישראל" next to ".il". urlparse hands us punycode, so
    an IDN label could never match and would only bloat the table."""
    tld_geography.refresh(path=str(isolated_snapshot), rows=[_row("Israel", ".ישראל", "Asia")],
                          fetched_at="2026-01-01T00:00:00Z")
    assert all(t.isascii() for t in tld_geography.get_tld_geography())


def test_middle_east_grouping_is_applied_to_imports(isolated_snapshot):
    """The seed puts Israel in 'Middle East'. An imported Jordan landing in
    'Asia' would split one region across two buckets of one distribution."""
    tld_geography.refresh(path=str(isolated_snapshot), rows=[_row("Jordan", ".jo", "Asia")],
                          fetched_at="2026-01-01T00:00:00Z")
    assert tld_geography.get_tld_geography()[".jo"] == ("Jordan", "Middle East")


# --- the committed snapshot ------------------------------------------------

def test_committed_snapshot_extends_the_seed():
    table = tld_geography.get_tld_geography()
    assert len(table) > len(SEED), "the Wikidata snapshot is missing or empty"
    for suffix, geo in SEED.items():
        assert table[suffix] == geo


def test_every_region_is_in_the_canonical_vocabulary():
    """`backend/analyzer.py` opens by explaining what happened last time two
    region vocabularies collided in one field."""
    for suffix, (country, region) in tld_geography.get_tld_geography().items():
        assert region in REGIONS, f"{suffix} -> {country}: bad region {region!r}"


def test_data_version_tracks_the_table():
    before = tld_geography.data_version()
    assert len(before) == 12
    assert tld_geography.data_version() == before


# --- resolution ------------------------------------------------------------

@pytest.mark.parametrize("url,expected", [
    # Every one of these resolved to "Unknown" before the import.
    ("https://www.bopa.ad/documents/x", "Andorra"),
    ("https://newsmaker.md/rus/novosti/x", "Moldova"),
    ("https://www.aps.dz/algerie/x", "Algeria"),
    ("https://www.seneweb.sn/news/x", "Senegal"),
    ("https://www.irna.ir/news/x", "Iran"),
])
def test_previously_unknown_cctlds_now_resolve(url, expected):
    assert analyze_source_bias(url)["geography"]["country"] == expected


def test_longest_suffix_wins():
    """With 200+ suffixes, '.co.uk' and '.uk' both match bbc.co.uk and
    insertion order stops being a defensible tie-breaker."""
    country, region, suffix = tld_geography.resolve("www.bbc.co.uk")
    assert (country, suffix) == ("United Kingdom", ".co.uk")


def test_country_and_language_come_from_the_same_suffix():
    """They used to come from two independent loops over an unordered dict."""
    profile = analyze_source_bias("https://www.lefigaro.fr/x")
    assert profile["geography"]["country"] == "France"
    assert profile["language"] == "French"


def test_generic_tld_still_carries_no_country():
    assert analyze_source_bias("https://example.com/x")["geography"]["country"] == "Unknown"


def test_resolution_never_touches_the_network(monkeypatch):
    """An analysis must not wait on WDQS. The snapshot is committed precisely
    so the hot path stays offline."""
    def explode(*a, **kw):
        raise AssertionError("resolution hit the network")

    monkeypatch.setattr(tld_geography, "fetch_from_wikidata", explode)
    tld_geography.reset_cache()
    assert tld_geography.resolve("www.lemonde.fr")[0] == "France"
