"""No coloured stripe on the left edge of a box, anywhere in the repository.

A thick coloured left border on a banner, a card or a notice (or the same thing
drawn with an inset shadow) is the signature of generated interfaces, like the
em dash in text (see ``CLAUDE.md``). The tone of a message is carried by the
banner's own colour (``banner-red``, ``banner-green``) and by its words.

Structural lines stay allowed: a 1 or 2 px rule (org chart connectors, a reply
thread) and transparent borders (CSS triangles).
"""
from __future__ import annotations

import re
import subprocess

from tests.test_typography import REPO, _files

PATTERNS = [
    # CSS and inline HTML: a left border 3 px or more, unless transparent.
    re.compile(r"border-(?:left|inline-start)\s*:\s*[3-9]\d*px\s+solid\s+(?!transparent)"),
    # React inline style.
    re.compile(r"borderLeft\s*:\s*[\"'`][3-9]\d*px\s+solid"),
    # The same stripe drawn as an inset shadow.
    re.compile(r"inset\s+[3-9]\d*px\s+0\s+0"),
]


def _tracked() -> list:
    """The files the repository tracks: local, git-ignored folders are not ours.
    Without git (an image without .git), every file the typography guard reads."""
    try:
        out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=REPO, capture_output=True, text=True,
                             check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return _files()
    keep = {p.resolve() for p in _files()}
    return [REPO / f for f in out if (REPO / f).resolve() in keep]


def test_no_left_accent_stripe():
    hits = []
    for path in _tracked():
        if path.name == "openapi.json":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for n, line in enumerate(text.splitlines(), 1):
            if any(p.search(line) for p in PATTERNS):
                hits.append(f"{path.relative_to(REPO)}:{n}: {line.strip()[:100]}")
    assert not hits, "Coloured left stripes (see CLAUDE.md):\n" + "\n".join(hits)
