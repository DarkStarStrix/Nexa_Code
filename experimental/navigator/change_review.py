"""Read-only, two-pin review. Diff verified source, never the working tree."""

from difflib import SequenceMatcher
from io import BytesIO
import os
import subprocess

from nexa_code.evidence import result_size, verified_blob
from nexa_code.repository import Revision, valid_scope
from nexa_code.workspace import workspace_revision

from .review_callers import callers

MAX_FILES = 32
MAX_SOURCE_BYTES = 128 * 1024
MAX_INPUT_BYTES = 1024 * 1024
MAX_LINE_PAIRS = 1024 * 1024


def _before(base, head, result):
    if result["comparison"] == "direct":
        return base
    # A shallow boundary can hide another equally good common ancestor.
    if head.git("rev-parse", "--is-shallow-repository").strip() != b"false":
        result["gaps"].append("shallow_history")
        return None
    try:
        roots = head.git("merge-base", "--all", base.sha, head.sha).splitlines()
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        roots = []
    if len(roots) != 1:
        result["gaps"].append("ambiguous_merge_base" if roots else "no_merge_base")
        return None
    return Revision(head.config, head.repo, roots[0].decode("ascii"))


def _changed(before, head, result):
    # Git membership only. No textconv, external diffs, or rename inference.
    prefix = result["scope"] + "/" if result["scope"] else ""
    paths = []
    for path in head.changed_paths(before.sha):
        if not path.startswith(prefix):
            continue
        if len(paths) == MAX_FILES:
            result["gaps"].append("file_limit")
            result["truncated"] = True
            break
        if len(os.fsencode(path)) > 2048:
            result["gaps"].append("unsupported_path")
            continue
        paths.append(path)
    if not paths:
        return
    old = dict(before.tree_entries(before.sha, *paths, exact=True))
    new = dict(head.tree_entries(head.sha, *paths, exact=True))
    remaining = MAX_INPUT_BYTES
    for path in paths:
        # A rejected entry is distinct from a missing side. Never disclose
        # either the name or the other side of a path rejected by policy.
        if (path in old and old[path] is None) or (path in new and new[path] is None):
            result["gaps"].append("excluded_or_unsupported")
            continue
        a, b = old.get(path), new.get(path)
        if not (a or b):
            result["gaps"].append("missing_tree_entry")
            continue
        sizes = [e.size for e in (a, b) if e]
        if max(sizes) > MAX_SOURCE_BYTES or sum(sizes) > remaining:
            result["gaps"].append("source_limit")
            result["truncated"] = True
            continue
        remaining -= sum(sizes)
        yield path, a, b


def _hunks(old, new):
    # Retain LF bytes so even a change to the final newline has a citation.
    a, b = BytesIO(old).readlines(), BytesIO(new).readlines()
    # Bound quadratic matching on the changed region, not the whole file.
    offset = 0
    while offset < min(len(a), len(b)) and a[offset] == b[offset]:
        offset += 1
    a, b = a[offset:], b[offset:]
    while a and b and a[-1] == b[-1]:
        a.pop()
        b.pop()
    if len(a) * len(b) > MAX_LINE_PAIRS:
        return None
    hunks = []
    for op, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        hunk = {}
        for side, lines, start, stop in (("before", a, i, j), ("head", b, k, m)):
            if start < stop:
                hunk[side] = dict(
                    start_line=offset + start + 1,
                    end_line=offset + stop,
                    text=b"".join(lines[start:stop]).decode("utf-8"),
                )
        hunks.append(hunk)
    return hunks


def _diff(before, head, result):
    with before.reader() as read_old, head.reader() as read_new:
        for path, a, b in _changed(before, head, result):
            item = dict(
                path=path,
                status="M" if a and b else "A" if b else "D",
                before_blob=a.oid if a else None,
                head_blob=b.oid if b else None,
                hunks=[],
            )
            if a and b and a.oid == b.oid:
                result["gaps"].append("mode_only")
            else:
                try:
                    hunks = _hunks(
                        verified_blob(read_old, a) if a else b"",
                        verified_blob(read_new, b) if b else b"",
                    )
                except ValueError:
                    result["gaps"].append("unsupported_or_invalid_blob")
                    continue
                if hunks is None:
                    result["gaps"].append("diff_work_limit")
                    result["truncated"] = True
                else:
                    item["hunks"] = hunks
            result["changes"].append(item)


def _pack(result, limit):
    result["gaps"] = list(dict.fromkeys(result["gaps"]))
    if result_size(result) <= limit:
        return result
    if "byte_limit" not in result["gaps"]:
        result["gaps"].append("byte_limit")
    result["truncated"] = True
    # Preserve paired hunks. A consumer is useful only with its source change.
    changes, edges = result["changes"], result["callers"]
    result["changes"], result["callers"] = [], []
    if result_size(result) > limit:
        raise ValueError("Review identity and gaps exceed max_bytes")
    for item in changes:
        rows = item["hunks"]
        item["hunks"] = []
        result["changes"].append(item)
        if result_size(result) > limit:
            result["changes"].pop()
            return result
        for row in rows:
            item["hunks"].append(row)
            if result_size(result) > limit:
                item["hunks"].pop()
                return result
    for edge in edges:
        result["callers"].append(edge)
        if result_size(result) > limit:
            result["callers"].pop()
            break
    return result


def review_change(
    config, *, repo, base, head, comparison, scope="", max_bytes=16384, workspace=None
):
    if not isinstance(repo, str) or not repo or comparison not in ("direct", "pr"):
        raise ValueError("Expected a repository name and direct or pr comparison")
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
        raise ValueError("Expected max_bytes from 1024 to 65536")
    valid_scope(scope)
    if "\0" in scope:
        raise ValueError("Invalid scope")
    if workspace is not None:
        workspace_revision(config, repo, workspace)
    result = dict(
        repo=repo,
        base=base,
        head=head,
        comparison=comparison,
        scope=scope,
        changes=[],
        callers=[],
        coverage="static_calls_only",
        tests_executed=False,
        gaps=[],
        truncated=False,
    )
    revisions = {}
    for name in ("base", "head"):
        try:
            revisions[name] = Revision(config, repo, result[name])
            result[name] = revisions[name].sha
        except ValueError as exc:
            if not isinstance(exc.__cause__, subprocess.CalledProcessError):
                raise
            result["gaps"].append(f"{name}:commit_unavailable")
    if result["gaps"]:
        return _pack(result, max_bytes)
    head_rev = revisions["head"]
    try:
        before = _before(revisions["base"], head_rev, result)
    except (subprocess.CalledProcessError, ValueError):
        result["gaps"].append("history_unavailable")
        return _pack(result, max_bytes)
    if before is not None:
        result["before"] = before.sha
        try:
            _diff(before, head_rev, result)
        except (OSError, subprocess.CalledProcessError, ValueError):
            result["gaps"].append("source_unavailable")
        if result["changes"]:
            for side, rev in (("before", before), ("head", head_rev)):
                callers(rev, side, result)
            # An unchanged consumer of a deleted file merits review, even
            # when the new index has no definition from which to find it.
            deleted = {
                item["path"] for item in result["changes"] if item["status"] == "D"
            }
            old_calls = [
                c
                for c in result["callers"]
                if c["side"] == "before" and c["target"][0] in deleted
            ]
            if old_calls:
                paths = sorted({c["path"] for c in old_calls})
                old = dict(before.tree_entries(before.sha, *paths, exact=True))
                new = dict(head_rev.tree_entries(head_rev.sha, *paths, exact=True))
                for c in old_calls:
                    path = c["path"]
                    if old.get(path) and old[path] == new.get(path):
                        c["unchanged_in_head"] = True
                        result["gaps"].append("head:check_deleted_target")
    return _pack(result, max_bytes)
