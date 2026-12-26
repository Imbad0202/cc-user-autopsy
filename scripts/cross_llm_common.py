# scripts/cross_llm_common.py
"""Shared helpers for the cross-LLM scanner adapters.

The adapters (scan_codex.py, scan_grok.py, scan_antigravity.py) emit the
same row shape as scan_transcripts.py plus `source` and `coverage`, and —
for sources whose log files span multiple days (observed with resumed
Codex rollouts) — a `segments` list of activity windows split at idle
gaps, so parallel detection never counts idle days as active time.
"""
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

SEGMENT_GAP_MINUTES = 30

_NORM_KEEP_RE = re.compile(r"[^\w一-鿿]+")
_NORM_WS_RE = re.compile(r"\s+")


def normalize_prompt(text):
    """Normalize an instruction for exact-match repetition detection.

    Deliberately exact-match only (v1): lowercased, punctuation folded to
    spaces, whitespace collapsed. No truncation — identity uses the full
    normalized string, so two long instructions that only differ after a
    shared prefix must NOT collapse into one pattern (zero false positives
    beats higher recall for a tax the user will be told to fix). No fuzzy
    matching either. Display truncation (the ≤120-char exemplar shown to the
    user) happens separately in aggregate.bs_repeated_instructions.

    Shared with aggregate.py (which imports this rather than keeping its own
    copy) and the scan_*.py adapters, which call prompt_identity() below on
    the FULL prompt text before they truncate first_prompt to 500 chars for
    display.
    """
    if not isinstance(text, str):
        return ""
    # \w keeps underscores, but "run_full_tests" and "run full tests" are
    # the same instruction under punctuation folding — fold "_" explicitly.
    t = _NORM_KEEP_RE.sub(" ", text.lower().replace("_", " "))
    return _NORM_WS_RE.sub(" ", t).strip()


def prompt_identity(text):
    """sha1 hexdigest of normalize_prompt(text) over the FULL (untruncated)
    prompt — an identity key for exact-match repetition grouping that
    survives adapters truncating first_prompt to 500 chars for display.

    Returns None for empty/falsy normalized text (nothing to key on)."""
    norm = normalize_prompt(text)
    if not norm:
        return None
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()


def parse_ts(s) -> Optional[datetime]:
    if not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_jsonl_object(line: str) -> Optional[dict]:
    """Parse one JSONL line, returning the dict or None if the line is
    malformed JSON OR syntactically valid JSON that isn't an object (a bare
    number/string/array). Shared by scan_codex.py, scan_grok.py, and
    aggregate.load_cross_llm_rows so "is this line a usable record" is
    defined in exactly one place instead of three matching isinstance
    checks."""
    try:
        rec = json.loads(line)
    except json.JSONDecodeError:
        return None
    return rec if isinstance(rec, dict) else None


def to_local_iso(dt: datetime) -> str:
    return dt.astimezone().isoformat()


def split_segments(timestamps, gap_minutes: int = SEGMENT_GAP_MINUTES):
    if not timestamps:
        return []
    gap = timedelta(minutes=gap_minutes)
    segs = []
    seg_start = prev = timestamps[0]
    for ts in timestamps[1:]:
        if ts - prev > gap:
            segs.append([seg_start, prev])
            seg_start = ts
        prev = ts
    segs.append([seg_start, prev])
    return segs


def segments_and_duration(timestamps, gap_minutes: int = SEGMENT_GAP_MINUTES):
    """Sort timestamps, split into idle-gap segments, and return
    (segments_as_local_iso_pairs, active_duration_minutes)."""
    ts = sorted(timestamps)
    segs = split_segments(ts, gap_minutes)
    duration = round(sum((e - s).total_seconds() for s, e in segs) / 60)
    return [[to_local_iso(s), to_local_iso(e)] for s, e in segs], duration


def write_rows(rows, output) -> None:
    write_private_text(
        (json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        output, encoding="utf-8")


# --- CLI launch detection and private working files (findings-first
# Phase 1) ---------------------------------------------------------------

# A shell command that mentions another AI CLI as a word of its own:
# `codex exec`, `/opt/bin/codex review`, `nohup codex ... &`, `bash -lc
# 'claude -p x'`, `codex.exe exec`. Deliberately loose. Parsing for
# "command position" would miss every wrapper nobody listed, and a miss
# loses the one record of who started that session (it is then reported
# as unknown instead of launched). The tight filter is elsewhere —
# origin.py only counts a mention when a session of that tool also starts
# while the call is running. A stray mention (`command -v codex`) can
# therefore mark an unrelated non-interactive session that happens to
# start in that window as launched instead of unknown; neither feeds the
# findings. Names inside a longer word or a path component do not match
# (`codex-notes.md`, `~/.claude/settings.json`, `C:\work\codex\src`).
_CLI_MENTION_RE = re.compile(
    r"(?<![\w.\-])(codex|grok|claude)(?:\.exe)?(?![\w.\-/\\])")

def check_distinct_outputs(parser, *paths):
    """Refuse two file flags that resolve to one file: a later write
    would silently replace the earlier file (an output, or an input the
    run has read)."""
    seen = set()
    for p in paths:
        if not p:
            continue
        path = Path(p).expanduser()
        resolved = path.resolve()
        try:
            st = path.stat()
            identity = (st.st_dev, st.st_ino)   # catches hard links too
        except OSError:
            identity = None
        # Most macOS and Windows volumes ignore case, and a file that does
        # not exist yet has no inode to compare: two spellings that differ
        # only in case are refused everywhere rather than probed for. The
        # same goes for two Unicode spellings of one name (composed and
        # decomposed accents), which macOS volumes also treat as one file.
        # Folding happens between two normalisations because case-folding
        # a composed letter can itself produce a decomposed one.
        folded = unicodedata.normalize("NFC", unicodedata.normalize(
            "NFD", str(resolved)).casefold())
        if resolved in seen or folded in seen \
                or (identity is not None and identity in seen):
            parser.error(f"two file flags point at the same file: {p}")
        seen.add(resolved)
        seen.add(folded)
        if identity is not None:
            seen.add(identity)


def cli_launch_targets(command):
    """Names of the AI CLIs a shell command mentions, in order of
    appearance, without duplicates."""
    if not isinstance(command, str) or not command:
        return []
    out = []
    for m in _CLI_MENTION_RE.finditer(command):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def make_cli_launch(target, ts, until=None):
    """One launch event. ts = when the call was requested; until = when
    its result came back (None if never recorded)."""
    return {"target": target, "ts": ts, "until": until}


def write_private_text(text, output, encoding=None) -> None:
    """Write a working file for the current user only: these files hold
    session ids, prompts and project paths. The content goes to a fresh
    0600 file beside the target, which then replaces the target in one
    step: an earlier file at that path — whatever its mode, whoever has
    it open, symlink or hard link — is swapped out, never written into.
    A pipe or a device there is refused: someone else may be reading it.
    The usual working directory is under /tmp, which other local accounts
    can list. A directory made here is private too, because Claude writes
    its own drafts into it; one that already exists keeps its mode.

    `text` is a string, or an iterable of strings that is written piece by
    piece. `encoding` means the same as in Path.write_text."""
    out = Path(output).expanduser()
    old_umask = os.umask(0)   # or it would cut the mode of a new folder
    try:
        # Not parents=True: that gives the mode to the last folder only.
        for folder in reversed([out.parent, *out.parent.parents]):
            folder.mkdir(mode=0o700, exist_ok=True)
    finally:
        os.umask(old_umask)
    # Only now: "new/../pipe" leads nowhere until "new" exists.
    # /dev: with "> file", /dev/stdout looks like an ordinary file, and root
    # would swap the name /dev/stdout itself out.
    if out.exists() and not out.is_file() or out.parent.resolve() == Path("/dev"):
        raise OSError(f"not an ordinary file, nothing was written: {out}")
    # resolve(): mkstemp would cut "link/.." short without following the link.
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=out.parent.resolve())
    try:
        try:
            os.fchmod(fd, 0o600)   # exactly 0600, whatever the umask
            # closefd=False: the descriptor is closed once, below, whether
            # or not the wrapper was ever built.
            with os.fdopen(fd, "w", encoding=encoding, closefd=False) as fh:
                fh.writelines([text] if isinstance(text, str) else text)
        finally:
            os.close(fd)
        os.replace(tmp, out)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
