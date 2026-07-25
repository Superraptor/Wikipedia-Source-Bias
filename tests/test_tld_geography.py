"""The TLD table: imported from Wikidata, with five stated overrides.

The properties worth pinning are not "does .sn resolve to Senegal" -- that is
Wikidata's job and it can change. They are the rules of the import: who is
eligible to hold a ccTLD, how a tie is broken, what is dropped rather than
guessed, and the fact that analysing a page never waits on WDQS.
"""
import pytest

from analyzer import REGIONS
from wikipedia_sources_bias import tld_geography
from wikipedia_sources_bias.analysis import analyze_source_bias
from wikipedia_sources_bias.heuristics_data import TLD_GEOGRAPHY_OVERRIDES


@pytest.fixture
def isolated_snapshot(tmp_path, monkeypatch):
    """Point the module at a snapshot the test owns, never the committed one."""
    path = tmp_path / "tld_snapshot.json"
    monkeypatch.setattr(tld_geography, "SNAPSHOT_PATH", str(path))
    tld_geography.reset_cache()
    yield path
    tld_geography.reset_cache()


def _row(country, tld, iso=None, continent="Europe", qid="Q1",
         micronation=False, dissolved=False):
    return {
        "item": f"http://www.wikidata.org/entity/{qid}",
        "itemLabel": country,
        "tld": tld,
        "iso": iso or "",
        "continentLabel": continent,
        "micronation": "true" if micronation else "false",
        "dissolved": "true" if dissolved else "false",
    }


def refresh(path, rows):
    return tld_geography.refresh(path=str(path), rows=rows,
                                 fetched_at="2026-01-01T00:00:00Z")


# --- who may hold a ccTLD --------------------------------------------------

def test_only_iso_3166_code_holders_are_eligible(isolated_snapshot):
    """IANA delegates a ccTLD to the holder of the matching ISO code. Without
    that test the import pulls in .google, .sncf, .scot and .bayern, and a
    source's country is reported as "Bavaria"."""
    refresh(isolated_snapshot, [
        _row("Denmark", ".dk", iso="DK"),
        _row("Bavaria", ".bayern"),
        _row("Google", ".google", continent=""),
    ])
    table = tld_geography.get_tld_geography()
    assert table[".dk"] == ("Denmark", "Europe")
    assert ".bayern" not in table
    assert ".google" not in table


def test_the_european_union_is_admitted_despite_holding_no_iso_code(isolated_snapshot):
    """.eu is an exceptionally reserved code, so Q458 has no P297."""
    refresh(isolated_snapshot, [_row("European Union", ".eu", qid="Q458")])
    assert tld_geography.get_tld_geography()[".eu"] == ("European Union", "Europe")


def test_dissolved_states_do_not_claim_a_suffix(isolated_snapshot):
    """British Hong Kong holds .hk on Wikidata; Hong Kong is who has it."""
    refresh(isolated_snapshot, [
        _row("British Hong Kong", ".hk", iso="HK", continent="Asia", qid="Q2", dissolved=True),
        _row("Hong Kong", ".hk", iso="HK", continent="Asia", qid="Q8646"),
    ])
    assert tld_geography.get_tld_geography()[".hk"] == ("Hong Kong", "Asia")


def test_micronations_do_not_claim_a_suffix(isolated_snapshot):
    """The Principality of Sealand claims .eu alongside the European Union."""
    refresh(isolated_snapshot, [
        _row("European Union", ".eu", qid="Q458"),
        _row("Principality of Sealand", ".eu", qid="Q13706", micronation=True),
    ])
    assert tld_geography.get_tld_geography()[".eu"] == ("European Union", "Europe")


# --- breaking a tie --------------------------------------------------------

def test_the_matching_iso_code_settles_a_tie(isolated_snapshot):
    """Denmark and the Kingdom of Denmark both hold .dk. ISO 3166-1 assigns
    "DK" to Denmark, which is also the item P17 resolves publishers to."""
    refresh(isolated_snapshot, [
        _row("Kingdom of Denmark", ".dk", qid="Q756617", iso="DKK"),
        _row("Denmark", ".dk", qid="Q35", iso="DK"),
    ])
    assert tld_geography.get_tld_geography()[".dk"] == ("Denmark", "Europe")


def test_a_tie_no_iso_code_can_settle_is_dropped_not_guessed(isolated_snapshot):
    meta = refresh(isolated_snapshot, [
        _row("Somewhere", ".zz", iso="AA", qid="Q2"),
        _row("Elsewhere", ".zz", iso="BB", qid="Q3"),
    ])
    assert ".zz" not in tld_geography.get_tld_geography()
    # Recorded rather than buried: an unresolved suffix is a Wikidata modelling
    # question somebody can go and settle.
    assert meta["ambiguous"][".zz"] == ["Elsewhere", "Somewhere"]


# --- our own judgement, and its limits -------------------------------------

def test_generic_use_cctlds_are_refused(isolated_snapshot):
    """Wikidata is right that .io is the Chagos Archipelago. A citation on a
    .io address is not, and a wrong country is worse than 'Unknown'."""
    meta = refresh(isolated_snapshot, [
        _row("British Indian Ocean Territory", ".io", iso="IO", continent="Africa"),
    ])
    assert ".io" not in tld_geography.get_tld_geography()
    assert ".io" in meta["refused_generic_use"]
    assert analyze_source_bias("https://blog.example.io/x")["geography"]["country"] == "Unknown"


def test_an_iso_holder_with_no_continent_is_reported_separately(isolated_snapshot):
    """Bouvet Island and Antarctica are real code holders Wikidata gives no
    continent. That is a gap upstream, not a judgement of ours, so it is not
    filed under the refusals."""
    meta = refresh(isolated_snapshot, [_row("Bouvet Island", ".bv", iso="BV", continent="")])
    assert ".bv" not in tld_geography.get_tld_geography()
    assert meta["no_region_on_wikidata"] == [".bv"]
    assert ".bv" not in meta["refused_generic_use"]


def test_non_ascii_suffixes_are_ignored(isolated_snapshot):
    """Wikidata records ".ישראל" next to ".il". urlparse hands us punycode, so
    an IDN label could never match and would only bloat the table."""
    refresh(isolated_snapshot, [_row("Israel", ".ישראל", iso="IL", continent="Asia")])
    assert all(t.isascii() for t in tld_geography.get_tld_geography())


def test_middle_east_grouping_is_applied_to_imports(isolated_snapshot):
    """P30 would put Jordan in "Asia" while Israel and Turkey sit in "Middle
    East" -- two spellings of one region in one distribution."""
    refresh(isolated_snapshot, [_row("Jordan", ".jo", iso="JO", continent="Asia")])
    assert tld_geography.get_tld_geography()[".jo"] == ("Jordan", "Middle East")


# --- the five overrides ----------------------------------------------------

def test_overrides_win_over_the_import(isolated_snapshot):
    refresh(isolated_snapshot, [
        _row("People's Republic of China", ".cn", iso="CN", continent="Asia"),
    ])
    assert tld_geography.get_tld_geography()[".cn"] == ("China", "Asia")


def test_an_overridden_suffix_is_not_recorded_as_imported(isolated_snapshot):
    """Filing it under the import would misattribute where the value came from."""
    meta = refresh(isolated_snapshot, [
        _row("People's Republic of China", ".cn", iso="CN", continent="Asia"),
    ])
    assert meta["imported"] == 0


def test_the_override_list_stays_short_and_justified():
    """Each override is a stated disagreement, not a place to park a fix. If
    this list grows, the reason belongs in a comment next to it -- and usually
    upstream on the Wikidata item instead."""
    assert set(TLD_GEOGRAPHY_OVERRIDES) == {".cn", ".nl", ".gov", ".edu", ".mil"}


@pytest.mark.parametrize("suffix,geo", sorted(TLD_GEOGRAPHY_OVERRIDES.items()))
def test_every_override_actually_applies(suffix, geo):
    assert tld_geography.get_tld_geography()[suffix] == geo


def test_country_vocabulary_matches_the_rest_of_the_pipeline():
    """The two overrides that exist because Wikidata's LABEL is not this tool's
    vocabulary. Getting these wrong puts .cn sources and Wikidata-resolved
    Chinese publishers in different buckets of one distribution."""
    table = tld_geography.get_tld_geography()
    assert table[".cn"][0] == "China"
    assert table[".nl"][0] == "Netherlands"


# --- the committed snapshot ------------------------------------------------

def test_the_snapshot_carries_the_bulk_of_the_table():
    table = tld_geography.get_tld_geography()
    assert len(table) > 200, "the Wikidata snapshot is missing or empty"
    assert tld_geography.snapshot_meta()["imported"] > 200


def test_every_region_is_in_the_canonical_vocabulary():
    """`backend/analyzer.py` opens by explaining what happened last time two
    region vocabularies collided in one field."""
    for suffix, (country, region) in tld_geography.get_tld_geography().items():
        assert region in REGIONS, f"{suffix} -> {country}: bad region {region!r}"


def test_no_brand_or_region_gtld_reached_the_table():
    table = tld_geography.get_tld_geography()
    for suffix in (".google", ".sncf", ".bnpparibas", ".onion", ".scot",
                   ".bayern", ".wales", ".bzh", ".moscow"):
        assert suffix not in table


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


@pytest.mark.parametrize("url,expected", [
    # The multi-part suffixes the old table listed one by one. They need no
    # entry of their own: the host still ends in the base ccTLD.
    ("https://www.bbc.co.uk/news/x", "United Kingdom"),
    ("https://www.ox.ac.uk/x", "United Kingdom"),
    ("https://www.abc.net.au/news/x", "Australia"),
    ("https://www.stuff.co.nz/x", "New Zealand"),
    ("https://www.asahi.co.jp/x", "Japan"),
    ("https://g1.globo.com.br/x", "Brazil"),
])
def test_multi_part_suffixes_resolve_through_the_base_cctld(url, expected):
    assert analyze_source_bias(url)["geography"]["country"] == expected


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
