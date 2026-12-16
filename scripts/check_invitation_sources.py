#!/usr/bin/env python3
"""scripts/check_invitation_sources.py: have the PECR and ICO pages the invitations rely on changed since the last reading?

Reasoning (docs/education-invitation-reread-digest.md, docs/education-invitation-lia.md section 7):
- The invitations are direct marketing by e-mail, so the legitimate interests assessment says to re-read, on the day of each
  batch, PECR regulations 22 and 23 and the ICO's pages on electronic mail and business-to-business marketing. The ICO's
  business-to-business page says it is "under review" (Data (Use and Access) Act 2025), so it can change before a batch.
- The text of each page was saved when the assessment was signed (docs/education-invitation-sources/, one .txt per page and
  a manifest with its address, the date it was read, a SHA-256 of the text and any "last updated" strings). This script
  fetches the same pages again, extracts the text the same way, and prints "unchanged" or a unified diff, so the re-read is
  a diff and not a read from scratch.
- It reads public pages only: no account, no cookie, no personal data. Both sites publish under the Open Government Licence
  v3.0, which is why the text may be kept in the repository. The ICO plans page loads its table of planned guidance by
  script, so that table is not in the text: look at it by hand.

Usage (repo root):
    python scripts/check_invitation_sources.py            # compare, print any diff; exit 0 same, 1 changed, 2 fetch failed
    python scripts/check_invitation_sources.py --update   # replace the snapshots and the manifest with what is online now
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import html
import json
import re
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "docs" / "education-invitation-sources"
ICO = "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/"
EMAIL = ICO + "guidance-on-direct-marketing-using-electronic-mail/"
SOURCES: dict[str, tuple[str, str]] = {
    "reg22": (
        "PECR 2003, regulation 22",
        "https://www.legislation.gov.uk/uksi/2003/2426/regulation/22",
    ),
    "reg23": (
        "PECR 2003, regulation 23",
        "https://www.legislation.gov.uk/uksi/2003/2426/regulation/23",
    ),
    "ico-hub": ("ICO: direct marketing and PECR (hub)", ICO),
    "ico-b2b": ("ICO: business-to-business marketing", ICO + "business-to-business-marketing/"),
    "ico-email": ("ICO: direct marketing using electronic mail", EMAIL),
    "ico-comply": (
        "ICO: how do we comply with the PECR electronic mail marketing rules",
        EMAIL + "how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules/",
    ),
    "ico-plans": (
        "ICO: plans for new and updated guidance",
        "https://ico.org.uk/about-the-ico/what-we-do/our-plans-for-new-and-updated-guidance/",
    ),
}
# strings that show a page's own date or notice; recorded so a change in them is visible at a glance
DATE_PATTERNS = (
    r"Latest updates?\s*-\s*\d{1,2} \w+ 20\d\d",
    r"Amendment \d{2}/\d{2}/20\d\d",
    r"inserted \(\d{1,2}\.\d{1,2}\.20\d\d\)",
)
FLAGS = ("under review", "may be subject to change")
MAX_DIFF_LINES = 60


@dataclass
class Result:
    key: str
    state: str  # "same" | "changed" | "new" | "error"
    diff: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    detail: str = ""


def extract(raw: str) -> str:
    """The page's main text: scripts and styles dropped, tags dropped, entities decoded, whitespace folded."""
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", "", raw)
    found = re.search(r"(?is)<main[^>]*>(.*?)</main>", body)
    main = found.group(1) if found else body
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", main))
    return re.sub(r"\s+", " ", text).strip()


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fetch(url: str) -> str:
    request = urllib.request.Request(  # noqa: S310 - fixed https addresses of public pages
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; pyvar-source-check)"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # nosec B310
        return str(response.read().decode("utf-8", "replace"))


def dates_in(text: str) -> list[str]:
    found: list[str] = []
    for pattern in DATE_PATTERNS:
        found += re.findall(pattern, text)
    return sorted(set(found))


def flags_in(text: str) -> list[str]:
    return [flag for flag in FLAGS if flag in text.lower()]


def wrap(text: str) -> list[str]:
    """One sentence a line, so that a diff shows what changed and not a whole page as one line."""
    return [line for line in re.split(r"(?<=[.;:])\s+", text) if line]


def compare(
    fetcher: Callable[[str], str] | None = None, directory: Path | None = None
) -> list[Result]:
    # defaults are looked up when called, not when defined, so a replaced `fetch` or `DIRECTORY` is honoured
    fetcher = fetcher or fetch
    directory = directory or DIRECTORY
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {}
    results = []
    for key, (_title, url) in SOURCES.items():
        try:
            text = extract(fetcher(url))
        except Exception as exc:  # noqa: BLE001 - reported by class only, the run goes on
            results.append(Result(key, "error", detail=type(exc).__name__))
            continue
        saved = directory / f"{key}.txt"
        known = manifest.get(key, {}).get("sha256")
        result = Result(key, "new", dates=dates_in(text), flags=flags_in(text))
        if known and saved.exists():
            if fingerprint(text) == known:
                result.state = "same"
            else:
                result.state = "changed"
                before = wrap(saved.read_text("utf-8"))
                result.diff = list(
                    difflib.unified_diff(
                        before, wrap(text), "saved", "online now", lineterm="", n=0
                    )
                )
        results.append(result)
    return results


def update(
    fetcher: Callable[[str], str] | None = None, directory: Path | None = None
) -> dict[str, dict[str, object]]:
    fetcher = fetcher or fetch
    directory = directory or DIRECTORY
    directory.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, object]] = {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    for key, (title, url) in SOURCES.items():
        text = extract(fetcher(url))
        (directory / f"{key}.txt").write_text(text + "\n", encoding="utf-8")
        manifest[key] = {
            "title": title,
            "url": url,
            "read_at": now,
            "chars": len(text),
            "sha256": fingerprint(text),
            "dates_on_page": dates_in(text),
            "notices": flags_in(text),
        }
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--update", action="store_true", help="replace the snapshots with what is online now"
    )
    args = parser.parse_args(argv)
    if args.update:
        manifest = update()
        for key, row in manifest.items():
            print(f"{key:<11} saved {row['chars']} characters, sha256 {str(row['sha256'])[:12]}")
        return 0
    results = compare()
    code = 0
    for result in results:
        extra = f"  dates: {'; '.join(result.dates)}" if result.dates else ""
        extra += f"  notices: {', '.join(result.flags)}" if result.flags else ""
        print(
            f"{result.key:<11} {result.state.upper()}{extra}{('  ' + result.detail) if result.detail else ''}"
        )
        if result.state == "changed":
            code = max(code, 1)
            for line in result.diff[:MAX_DIFF_LINES]:
                print("    " + line)
            if len(result.diff) > MAX_DIFF_LINES:
                print(f"    … {len(result.diff) - MAX_DIFF_LINES} more diff lines")
        if result.state in ("error", "new"):
            code = 2
    return code


if __name__ == "__main__":
    sys.exit(main())
