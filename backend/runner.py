"""The actual analysis call, shared by the web tier and the worker."""
import sys

import config
from analyzer import normalize_analysis


class AnalysisUnavailable(RuntimeError):
    """The real analyzer could not be imported and mocking is not allowed."""


def _load_analyzer():
    """Return a callable url -> raw analysis dict.

    `wikipedia_sources_bias` is installed as a real package (it is listed as
    `.` in requirements.txt), so this import does not depend on the process
    working directory. That matters because gunicorn runs with --chdir backend,
    which drops the repo root from sys.path.
    """
    try:
        from wikipedia_sources_bias import analyze_page

        return analyze_page
    except ImportError as exc:
        if not config.allow_mock():
            raise AnalysisUnavailable(
                "wikipedia_sources_bias is not importable and ALLOW_MOCK_ANALYSIS "
                "is not enabled. Refusing to serve mock data as if it were real. "
                f"Original import error: {exc}"
            ) from exc
        from mock import mock_analysis

        print(
            "WARNING: serving MOCK analysis data (ALLOW_MOCK_ANALYSIS is on).",
            file=sys.stderr,
        )
        return mock_analysis


# Analyse EVERY reference, not the first 10. A partial corpus makes the whole
# point of the tool unreliable: "87% French sources" means nothing if it was
# measured on an arbitrary tenth of the bibliography, and which tenth depends
# on reference order. The cost is handled elsewhere -- results are published
# progressively via partial_cb, so a long analysis renders as it goes.
MAX_SOURCES = None  # None = all references


def run_analysis(url, progress_cb=None, partial_cb=None):
    """Run an analysis over ALL of an article's references.

    progress_cb(stage, done, total) and partial_cb(raw_result) are optional.
    Both are passed through to the analyser when it supports them; the demo
    mock does not, hence the TypeError fallbacks.
    """
    analyze = _load_analyzer()
    kwargs = {"max_sources": MAX_SOURCES}
    if progress_cb is not None:
        kwargs["progress_cb"] = progress_cb
    if partial_cb is not None:
        kwargs["partial_cb"] = partial_cb
    try:
        raw = analyze(url, **kwargs)
    except TypeError:
        # The demo mock takes only a url.
        raw = analyze(url)
    return normalize_analysis(raw)
