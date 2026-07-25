"""Where a source's language came from, and what happens when nowhere.

`language` used to default to "English". Not for English sources -- for every
source the heuristics could not read, which on the analysed corpus was 2858 of
7500. The English share of the language distribution was therefore inflated by
every .com the tool failed to place, in a tool whose subject is exactly that
kind of skew. "Unknown" is the finding, as it already is for geography.
"""
import pytest

from analyzer import normalize_analysis
from wikipedia_sources_bias.analysis import analyze_source_bias


def test_generic_domain_claims_no_language():
    profile = analyze_source_bias("https://example.com/some/article")
    assert profile["language"] == "unknown"
    assert profile["language_source"] == "default"


def test_curated_domain_reports_its_curated_language():
    profile = analyze_source_bias("https://www.lemonde.fr/article")
    assert profile["language"] == "French"
    assert profile["language_source"] == "curated"


def test_cctld_language_is_attributed_to_the_tld():
    """An uncurated .de domain, so the ccTLD is the only signal available."""
    profile = analyze_source_bias("https://beispiel.de/artikel")
    assert profile["language"] == "German"
    assert profile["language_source"] == "tld"


def test_path_marker_beats_the_tld_and_says_so():
    """A /fr/ section of a German domain is French, and the path is why."""
    profile = analyze_source_bias("https://example.de/fr/article")
    assert profile["language"] == "French"
    assert profile["language_source"] == "path"


@pytest.mark.parametrize("url", [
    "https://example.com/x",
    "https://example.net/x",
    "https://example.org/x",
])
def test_no_generic_tld_is_assumed_english(url):
    assert analyze_source_bias(url)["language"] != "English"


def test_normalisation_keeps_the_provenance():
    raw = {"sources": [{"url": "https://x.com/a", "domain": "x.com",
                        "language": "unknown", "language_source": "default"}]}
    assert normalize_analysis(raw)["sources"][0]["language_source"] == "default"


def test_analyses_cached_before_the_field_existed_are_marked_unknown():
    """Not "default": for an old payload we genuinely do not know how the
    language was reached, and saying so is cheaper than guessing."""
    raw = {"sources": [{"url": "https://x.com/a", "domain": "x.com",
                        "language": "English"}]}
    assert normalize_analysis(raw)["sources"][0]["language_source"] == "unknown"
