"""Automated repository hygiene and internal Markdown link checks."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "src" / "harddaysengine"
DOC_TARGETS: tuple[Path, ...] = (
    ROOT / "README.md",
    ROOT / "docs" / "ARCHITECTURE.md",
    ROOT / "docs" / "DECISIONS.md",
    ROOT / "AGENTS.md",
    ROOT / "GEMINI.md",
)
LINK_CHECK_DOCS: tuple[Path, ...] = (
    ROOT / "README.md",
    ROOT / "AGENTS.md",
    ROOT / "GEMINI.md",
)

FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("label", re.compile(r"\bLAB_[0-9A-Fa-f]{4}\b")),
    ("cpp_file", re.compile(r"\.(?:cpp|hpp)\b", re.IGNORECASE)),
    ("ref_path", re.compile(r"\breference/", re.IGNORECASE)),
)

_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_INLINE_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_REF_LINK_RE = re.compile(r"^\[[^\]]+\]:\s*(\S+)")
_SLUG_STRIP_RE = re.compile(r"[^\w\s-]")


def _scan_text(label: str, text: str) -> list[str]:
    """Return formatted hygiene violations for *text*."""
    violations: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for rule_name, pattern in FORBIDDEN_PATTERNS:
            match = pattern.search(line)
            if match is not None:
                violations.append(f"{label}:{lineno}: [{rule_name}] {match.group(0)!r}")
    return violations


def _iter_hygiene_targets() -> list[Path]:
    """Return every source and documentation file scanned by the hygiene gate."""
    targets = sorted(SRC_DIR.rglob("*.py"))
    targets.extend(DOC_TARGETS)
    return targets


def _github_slug(heading: str) -> str:
    """Convert a Markdown heading title into its GitHub-style anchor slug."""
    cleaned = heading.strip().lower().replace("`", "")
    cleaned = _SLUG_STRIP_RE.sub("", cleaned)
    return cleaned.replace(" ", "-")


def _extract_heading_slugs(text: str) -> set[str]:
    """Collect all GitHub-style heading anchors in *text*, handling duplicates."""
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = _HEADING_RE.match(line)
        if match is None:
            continue
        base = _github_slug(match.group(1))
        seen = counts.get(base, 0)
        counts[base] = seen + 1
        slugs.add(base if seen == 0 else f"{base}-{seen}")
    return slugs


def _extract_link_targets(text: str) -> list[tuple[int, str]]:
    """Return ``(lineno, target)`` pairs for non-image links outside fenced code blocks."""
    found: list[tuple[int, str]] = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in _INLINE_LINK_RE.finditer(line):
            found.append((lineno, match.group(1)))
        ref_match = _REF_LINK_RE.match(line)
        if ref_match is not None:
            found.append((lineno, ref_match.group(1)))
    return found


def _is_external_target(target: str) -> bool:
    """Return whether *target* points to an external URL or mailto address."""
    return target.startswith(("http://", "https://", "mailto:"))


def _check_markdown_links(doc_path: Path, text: str) -> list[str]:
    """Validate relative file links and heading anchors in *text*."""
    errors: list[str] = []
    own_slugs = _extract_heading_slugs(text)
    rel_doc = doc_path.relative_to(ROOT)
    for lineno, target in _extract_link_targets(text):
        if _is_external_target(target):
            continue
        path_part, _, anchor = target.partition("#")
        if not path_part:
            if anchor not in own_slugs:
                errors.append(f"{rel_doc}:{lineno}: missing anchor #{anchor}")
            continue
        resolved = (doc_path.parent / path_part).resolve()
        if not resolved.exists():
            errors.append(f"{rel_doc}:{lineno}: missing file {path_part!r}")
            continue
        if anchor and resolved.is_file():
            target_slugs = _extract_heading_slugs(resolved.read_text(encoding="utf-8"))
            if anchor not in target_slugs:
                errors.append(f"{rel_doc}:{lineno}: missing anchor {target!r}")
    return errors


def test_source_and_docs_contain_no_forbidden_patterns() -> None:
    """Source files and core documentation must be free of forbidden patterns."""
    violations: list[str] = []
    for path in _iter_hygiene_targets():
        assert path.is_file(), f"Expected hygiene target to exist: {path}"
        rel = str(path.relative_to(ROOT))
        violations.extend(_scan_text(rel, path.read_text(encoding="utf-8")))
    assert not violations, "Hygiene violations found:\n" + "\n".join(violations)


def test_hygiene_checker_catches_all_forbidden_patterns() -> None:
    """Negative control proving every forbidden pattern triggers a violation."""
    samples = "\n".join(
        [
            "see LAB_0572 for layout",
            "defined in combat_ui.cpp and combat_load.hpp",
            "path reference/external/docs",
        ]
    )
    found = _scan_text("synthetic", samples)
    found_rules = {entry.split("[", 1)[1].split("]", 1)[0] for entry in found}
    expected_rules = {name for name, _ in FORBIDDEN_PATTERNS}
    assert found_rules == expected_rules


def test_internal_markdown_links_resolve() -> None:
    """All internal file links and anchors in README, AGENTS, and GEMINI resolve."""
    errors: list[str] = []
    for doc_path in LINK_CHECK_DOCS:
        assert doc_path.is_file(), f"Expected Markdown doc to exist: {doc_path}"
        errors.extend(_check_markdown_links(doc_path, doc_path.read_text(encoding="utf-8")))
    assert not errors, "Broken internal Markdown links:\n" + "\n".join(errors)


def test_markdown_link_checker_catches_broken_links() -> None:
    """Negative control proving broken internal links and anchors are caught."""
    sample = "# Overview\n\nSee [bad](#missing-section) and [gone](no_such_file.md).\n"
    errors = _check_markdown_links(ROOT / "README.md", sample)
    assert len(errors) == 2
    assert any("missing anchor #missing-section" in err for err in errors)
    assert any("missing file 'no_such_file.md'" in err for err in errors)
