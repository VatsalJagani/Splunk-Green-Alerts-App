"""Release helper for the Green Alerts app. See .github/RELEASING.md.

    python3 .github/scripts/release.py version          # the version in default/app.conf
    python3 .github/scripts/release.py prepare 1.3.1    # what the Prepare release workflow runs
    python3 .github/scripts/release.py notes v1.3.1     # the GitHub release notes for a tag

`prepare` sets the version in default/app.conf and turns the entries under
"#### Unreleased" in the README's Release Notes into the section for the new version.

This lives under .github/ because splunk-app-action leaves .github out of the app
package. Only the Python standard library is used, so it runs on any runner as is.
"""

import re
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_URL = "https://github.com/VatsalJagani/Splunk-Green-Alerts-App"

# The release notes are the "Release Notes" section of the README, which Splunkbase shows.
NOTES_FILE = REPO_ROOT / "README.md"
UNRELEASED = "#### Unreleased"
# A release's heading, e.g. "#### Version 1.3.0 (July 2026)".
RELEASE_HEADING_RE = re.compile(r"^#### Version (\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?)\b", re.MULTILINE)


def release_heading(version: str, day: date) -> str:
    return f"#### Version {version} ({day.strftime('%b %Y')})"


_VERSION = r"\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?"
# Files that hold the version, as (path, pattern): group 2 is the version, kept between
# groups 1 and 3. The first one is where `version` reads it. app.conf has it under both
# [launcher] and [id].
VERSION_FILES: list[tuple[Path, re.Pattern[str]]] = [
    (
        REPO_ROOT / "default" / "app.conf",
        re.compile(rf"^(version = )({_VERSION})()$", re.MULTILINE),
    ),
]

VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)((?:a|b|rc)\d+)?$")
# Release tags, including older two-part ones like v1.4.
OLD_TAG_RE = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?((?:a|b|rc)\d+)?$")


def parse_version(version: str) -> tuple[int, int, int, int, str]:
    """A sortable form of a version like 1.2.0 or 2.0.0rc1 (a pre-release sorts first)."""
    match = VERSION_RE.match(version)
    if not match:
        raise SystemExit(f"'{version}' is not a version like 1.2.0 or 2.0.0rc1 (no leading 'v').")
    major, minor, patch, suffix = match.groups()
    return int(major), int(minor), int(patch), 0 if suffix else 1, suffix or ""


def released_versions(text: str) -> list[str]:
    """The versions that have a section in the release notes, newest first."""
    return [match.group(1) for match in RELEASE_HEADING_RE.finditer(text)]


def read_version() -> str:
    if VERSION_FILES:
        path, pattern = VERSION_FILES[0]
        match = pattern.search(path.read_text(encoding="utf-8"))
        if not match:
            raise SystemExit(f"Couldn't find the version in {path.relative_to(REPO_ROOT)}.")
        return match.group(2)
    versions = released_versions(NOTES_FILE.read_text(encoding="utf-8"))
    if not versions:
        raise SystemExit(f"{NOTES_FILE.name} has no release section yet.")
    return versions[0]


def set_version(version: str) -> list[str]:
    """Writes `version` wherever VERSION_FILES names it. Returns the files it changed."""
    changed = []
    for path, pattern in VERSION_FILES:
        text = path.read_text(encoding="utf-8")
        new_text, count = pattern.subn(lambda m: f"{m.group(1)}{version}{m.group(3)}", text)
        if count == 0:
            raise SystemExit(f"Couldn't find the version in {path.relative_to(REPO_ROOT)}.")
        path.write_text(new_text, encoding="utf-8")
        changed.append(f"{path.relative_to(REPO_ROOT)} ({count}x)")
    return changed


def _section_end(lines: list[str], start: int) -> int:
    """The index of the line after the section whose heading is lines[start]."""
    level = len(UNRELEASED.split(" ", 1)[0])
    next_heading = re.compile(rf"^#{{1,{level}}} ")
    for i in range(start + 1, len(lines)):
        if next_heading.match(lines[i]):
            return i
    return len(lines)


def add_release_section(version: str, today: date | None = None) -> int:
    """Turns the "#### Unreleased" heading into the heading for `version`, so the entries
    written under it become this release's notes. The README ships inside the app, so no
    empty Unreleased heading is left behind: the next PR with a change adds it again.
    Returns how many lines of notes the new section has."""
    text = NOTES_FILE.read_text(encoding="utf-8")
    if version in released_versions(text):
        raise SystemExit(f"{NOTES_FILE.name} already has a section for {version}.")
    lines = text.splitlines(keepends=True)
    heading = release_heading(version, today or datetime.now(UTC).date())
    unreleased = next((i for i, line in enumerate(lines) if line.rstrip() == UNRELEASED), -1)
    if unreleased >= 0:
        section = lines[unreleased + 1 : _section_end(lines, unreleased)]
        notes = sum(1 for line in section if line.strip())
        lines[unreleased] = heading + "\n"
    else:
        # Nothing written since the last release: start an empty section above the newest one.
        newest = next((i for i, line in enumerate(lines) if RELEASE_HEADING_RE.match(line)), -1)
        if newest < 0:
            raise SystemExit(f"Couldn't find '{UNRELEASED}' or a release in {NOTES_FILE.name}.")
        notes = 0
        lines[newest:newest] = [heading + "\n", "\n"]
    NOTES_FILE.write_text("".join(lines), encoding="utf-8")
    return notes


def release_section(version: str) -> str:
    """The notes written for `version`, without its heading."""
    lines = NOTES_FILE.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, line in enumerate(lines):
        match = RELEASE_HEADING_RE.match(line)
        if match and match.group(1) == version:
            return "".join(lines[i + 1 : _section_end(lines, i)]).strip()
    return ""


def _git(*args: str) -> str:
    run = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    return run.stdout


def previous_tag(version: str) -> str | None:
    """The newest release tag older than `version`. Pre-release tags count only when
    `version` is a pre-release too."""
    wanted = parse_version(version)
    best: tuple[tuple[int, int, int, int, str], str] | None = None
    for tag in _git("tag", "--list", "v*").split():
        match = OLD_TAG_RE.match(tag)
        if not match:
            continue  # e.g. the major tag v1
        major, minor, patch, suffix = match.groups()
        candidate = parse_version(f"{major}.{minor}.{patch or 0}{suffix or ''}")
        if candidate[4] and not wanted[4]:
            continue
        if candidate < wanted and (best is None or candidate > best[0]):
            best = (candidate, tag)
    return best[1] if best else None


def release_notes(tag: str) -> str:
    """The GitHub release notes for `tag`: its section of the release notes, then the
    commits since the previous release. The tag has to exist (locally is enough)."""
    version = tag.removeprefix("v")
    section = release_section(version)
    if not section:
        raise SystemExit(
            f"{NOTES_FILE.name} has no notes for {version}. Write them under its heading "
            "(the Prepare release workflow adds it) before releasing."
        )
    previous = previous_tag(version)
    commits = _git("log", "--oneline", "--first-parent", f"{previous}..{tag}" if previous else tag)
    notes = f"## What's new\n\n{section}\n\n## Commits\n\n{commits.strip()}\n"
    if previous:
        notes += f"\n**Full changes:** {REPO_URL}/compare/{previous}...{tag}\n"
    return notes


def prepare(version: str) -> None:
    current = read_version()
    if parse_version(version) <= parse_version(current):
        raise SystemExit(f"{version} isn't newer than the current version, {current}.")
    if VERSION_FILES:
        print("Set the version in: " + ", ".join(set_version(version)))
    notes = add_release_section(version)
    print(f"{NOTES_FILE.name}: the notes under '{UNRELEASED}' are now the {version} section.")
    if notes == 0:
        print(f"::warning::'{UNRELEASED}' was empty, so {version} has no notes yet. Add them.")


def main(argv: list[str]) -> None:
    if argv[1:] == ["version"]:
        print(read_version())
    elif len(argv) == 3 and argv[1] == "prepare":
        prepare(argv[2])
    elif len(argv) == 3 and argv[1] == "notes":
        print(release_notes(argv[2]), end="")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
