"""tests/test_check_invitation_sources.py: the re-read of the PECR and ICO pages is a diff, and its baseline is intact.

Reasoning:
- scripts/check_invitation_sources.py compares the pages online with the text saved when the legitimate interests
  assessment was signed (docs/education-invitation-sources/). The fetcher is replaced here, so no test touches the network.
- The committed baseline must stay what the script would have written: each manifest hash is the hash of its saved text, each
  address is the one the script fetches, and the digest names every address and the start of every hash.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_invitation_sources as cis  # noqa: E402

PAGE = (
    "<html><head><script>var x = 1;</script><style>p{}</style></head><body><nav>menu</nav>"
    "<main><h1>Title</h1><p>Rule one &amp; two applies. Latest updates - 28 April 2026</p>"
    "<p>Second   sentence.</p></main><footer>cookies</footer></body></html>"
)


def serve(pages: dict[str, str]):
    def fetcher(url: str) -> str:
        if url not in pages:
            raise ConnectionError("no such page")
        return pages[url]

    return fetcher


def all_pages(text: str = PAGE) -> dict[str, str]:
    return {url: text for _title, url in cis.SOURCES.values()}


def test_extract_keeps_the_main_text_only_and_folds_whitespace() -> None:
    text = cis.extract(PAGE)
    assert text == "Title Rule one & two applies. Latest updates - 28 April 2026 Second sentence."
    assert "menu" not in text and "cookies" not in text and "var x" not in text
    assert cis.extract("<p>no main element</p>") == "no main element"


def test_dates_and_notices_are_picked_out_of_the_text() -> None:
    text = "Latest updates - 28 April 2026 and Amendment 05/02/2026. This guidance is under review."
    assert cis.dates_in(text) == ["Amendment 05/02/2026", "Latest updates - 28 April 2026"]
    assert cis.flags_in(text) == ["under review"]


def test_update_then_compare_is_unchanged_and_a_change_shows_as_a_diff(tmp_path: Path) -> None:
    manifest = cis.update(serve(all_pages()), tmp_path)
    assert set(manifest) == set(cis.SOURCES)
    assert all(len(row["sha256"]) == 64 for row in manifest.values())
    same = cis.compare(serve(all_pages()), tmp_path)
    assert {r.state for r in same} == {"same"}

    changed = all_pages()
    url = cis.SOURCES["ico-b2b"][1]
    changed[url] = PAGE.replace("Second   sentence.", "A new sentence about universities.")
    results = {r.key: r for r in cis.compare(serve(changed), tmp_path)}
    assert results["ico-b2b"].state == "changed" and results["reg22"].state == "same"
    assert any("A new sentence about universities." in line for line in results["ico-b2b"].diff)
    assert any(
        line.startswith("-") and "Second sentence." in line for line in results["ico-b2b"].diff
    )


def test_a_failed_fetch_is_reported_by_class_only_and_a_missing_baseline_is_new(
    tmp_path: Path,
) -> None:
    cis.update(serve(all_pages()), tmp_path)
    pages = all_pages()
    del pages[cis.SOURCES["reg23"][1]]
    results = {r.key: r for r in cis.compare(serve(pages), tmp_path)}
    assert results["reg23"].state == "error" and results["reg23"].detail == "ConnectionError"
    assert "no such page" not in repr(results["reg23"])
    empty = tmp_path / "empty"
    empty.mkdir()
    assert {r.state for r in cis.compare(serve(all_pages()), empty)} == {"new"}


def test_main_exit_codes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cis, "DIRECTORY", tmp_path)
    monkeypatch.setattr(cis, "fetch", serve(all_pages()))
    assert cis.main(["--update"]) == 0
    assert cis.main([]) == 0
    assert "SAME" in capsys.readouterr().out
    monkeypatch.setattr(
        cis,
        "fetch",
        serve(
            {
                **all_pages(),
                cis.SOURCES["reg22"][1]: PAGE.replace("Second   sentence.", "Different."),
            }
        ),
    )
    assert cis.main([]) == 1
    out = capsys.readouterr().out
    assert "CHANGED" in out and "reg22" in out
    monkeypatch.setattr(cis, "fetch", serve({}))
    assert cis.main([]) == 2


def test_the_real_snapshot_folder_is_not_touched_by_these_tests() -> None:
    # the defaults are resolved when called: a replaced fetch or directory must be honoured, never the live pages
    import inspect

    for function in (cis.compare, cis.update):
        defaults = [p.default for p in inspect.signature(function).parameters.values()]
        assert defaults == [None, None], function.__name__


def test_the_committed_baseline_matches_the_script_and_the_digest() -> None:
    directory = ROOT / "docs" / "education-invitation-sources"
    manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
    digest = (ROOT / "docs" / "education-invitation-reread-digest.md").read_text("utf-8")
    assert set(manifest) == set(cis.SOURCES)
    for key, (title, url) in cis.SOURCES.items():
        row = manifest[key]
        assert row["url"] == url and row["title"] == title
        text = (directory / f"{key}.txt").read_text("utf-8").rstrip("\n")
        assert cis.fingerprint(text) == row["sha256"], key
        assert len(text) == row["chars"], key
        assert url in digest and row["sha256"][:12] in digest, key
