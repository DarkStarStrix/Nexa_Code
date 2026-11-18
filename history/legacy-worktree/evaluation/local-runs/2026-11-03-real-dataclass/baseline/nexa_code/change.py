"""Find one same-path, first-parent change to a pinned line using local Git objects."""

import re
import subprocess

from .extract import Definitions
from .navigation import Query, Stop

HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)


def explain_change(config, repo, sha, path, line=None, symbol="", scope="", max_bytes=8192):
    q = Query(config, repo, sha, scope, max_bytes)
    if (line is None) == (not symbol):
        raise ValueError("Provide exactly one of line or symbol")
    try:
        src = q.origin(path, 1 if line is None else line, python=bool(symbol))
        if symbol:
            visitor = Definitions([line.decode("utf-8", "replace") for line in src.lines])
            visitor.visit(src.tree)
            hits = [s.start for s in visitor.spans if s.kind == "definition"
                    and (s.name == symbol or s.name.split(".")[-1] == symbol)]
            if len(hits) != 1:
                raise Stop("No unique Python definition for this symbol in the selected file.")
            line = hits[0]
        q.add(src, line, "requested_line")
        rev = q.rev
        # Limit commits and bound wall time even for unusually deep or incomplete clones.
        commits = git(rev, "--literal-pathspecs", "log", "--no-notes", "--no-show-signature", "--first-parent", "--no-renames",
                      "--format=%H", "-n", "33", rev.sha, "--", path).decode().splitlines()
        for commit in commits[:32]:
            header = git(rev, "cat-file", "-p", commit).split(b"\n\n", 1)[0].splitlines()
            parent = next((s[7:].decode() for s in header if s.startswith(b"parent ")), None)
            current = Query(config, repo, commit, scope, max_bytes)
            cur = current.origin(path, line, python=False)
            old = None
            if parent:
                prior = Query(config, repo, parent, scope, max_bytes)
                old = prior.load(path)
                if not old and git(prior.rev, "--literal-pathspecs", "ls-tree", "-z", parent, "--", path):
                    raise Stop("Parent version is ineligible for source reads.")
            if not old:
                q.excerpts.append(cur.cite(line, "introduced_line") | {"commit": commit})
                return q.finish("path_introduction", "First-parent introduction at this path. Earlier names are unverified.",
                                commit=commit, parent=parent)
            delta = git(rev, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text", "--unified=0",
                        old.entry.oid, cur.entry.oid)
            offset = 0
            for h in HUNK.finditer(delta):
                left, removed, right, added = (int(x) if x is not None else 1 for x in h.groups())
                if added and right <= line < right + added:
                    q.excerpts.append(cur.cite(right, "added_lines", right + added - 1) | {"commit": commit})
                    if removed:
                        q.excerpts.append(old.cite(left, "removed_lines", left + removed - 1) | {"commit": parent})
                    return q.finish("line_change", "One same-path first-parent diff hunk affecting the requested line.",
                                    commit=commit, parent=parent)
                if (right + added <= line if added else right < line):
                    offset += removed - added
            line += offset
        raise Stop("No attributable change within 32 same-path commits.")
    except (Stop, subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError) as exc:
        if isinstance(exc, ValueError) and not q.excerpts:
            raise
        reason = str(exc) if isinstance(exc, Stop) else "Required eligible history or local Git object is unavailable."
        return q.finish("history_gap", reason)


def git(rev, *args):
    return subprocess.run(["git", *args], cwd=rev.root, env=rev.env, check=True, capture_output=True, timeout=3).stdout
