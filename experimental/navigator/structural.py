"""Additional lexical leads anchored to code already returned to the caller.

The projection has lexical names, not a type checker. Uniqueness is local to
the shortlist. These links must never be used to certify runtime behavior.
"""

import ast
from collections import Counter
from dataclasses import dataclass

from nexa_code.retrieval import is_test_path

from .search import Location, words


@dataclass(frozen=True)
class Choice:
    loc: Location
    start: int
    end: int
    source: int
    link: str
    strength: float


def _edges(facts, covered, terms):
    names = Counter(n.name.rsplit(".", 1)[-1] for n in facts)
    called = {}
    frequency = Counter()
    referenced = set()
    present = set()
    for loc, rows in facts.items():
        seen = covered.get(loc.path, {})
        frequency.update(terms & set().union(*(r.terms for r in rows)))
        for row in rows:
            if row.start in seen and all(
                n in seen for n in range(row.start, row.end + 1)
            ):
                referenced.update(row.calls)
                present.update(row.terms)
                for fn in row.calls:
                    if names[fn] == 1 and len(fn) >= 3:
                        called.setdefault(fn, (seen[row.start], loc, row))
    return called, frequency, referenced, present


def _tested_terms(rows, site, covered, terms):
    """Require the visible check to consume this result before it is rebound."""
    names = set(site.writes)
    hits = set()
    for row in rows:
        if row.start <= site.end:
            continue
        if (
            row.kind == "assert"
            and names.intersection(row.reads)
            and all(i in covered for i in range(row.start, row.end + 1))
        ):
            hits.update(terms.intersection(row.terms))
        names.difference_update(row.writes)
        if not names:
            break
    return hits


def _outcomes(rows, terms, tested, constants, seen):
    """Walk lexical guard chains and local writes inside a called definition."""
    by_line = {row.start: row for row in rows}
    consumed = {name for row in rows if row.kind == "return" for name in row.reads}
    assigned = {name for row in rows for name in row.writes}
    for row in rows:
        hit = terms.intersection(row.terms)
        if row.kind == "raise":
            # A matching exception type alone says nothing about the condition.
            exception_terms = set().union(*(words(fn) for fn in row.calls))
            signal = hit - exception_terms - {"raise", "raised"}
            hit = set(signal)
            path = [row]
            parent = by_line.get(row.parent)
            while parent and parent.kind == "guard" and row.end - parent.start < 12:
                path.append(parent)
                hit.update(terms.intersection(parent.terms))
                parent = by_line.get(parent.parent)
            if (
                len(path) > 1
                and len(hit) >= 3
                and signal
                and any(terms.intersection(guard.terms) for guard in path[1:])
            ):
                yield path[-1].start, row.end, "called_guard", len(hit)
        elif row.kind == "bind" and len(hit) >= 2:
            if consumed.intersection(row.writes) and tested.intersection(hit):
                yield row.start, row.end, "tested_result", len(hit)
            if any(n in seen for n in range(row.start, row.end + 1)):
                continue
            for name in row.reads:
                if (
                    not name.isupper()
                    or name in assigned
                    or not terms.intersection(words(name))
                ):
                    continue
                matches = [v for v in constants if name in v.writes]
                if len(matches) == 1 and len(matches[0].writes) == 1:
                    yield row.start, row.end, "constant_use", len(hit)
                    bound = matches[0]
                    yield bound.start, bound.end, "constant_definition", len(hit)


def _assertions(rows, visible, terms, name):
    """An assertion must read a call result, or call a visible operation itself."""
    writers = {}
    links = {}
    for row in rows:
        if row.kind == "assert":
            for site in [row] + [writers[n] for n in row.reads if n in writers]:
                # Several calls in an assignment can be nested. The lexical
                # projection does not identify the result-producing receiver.
                if site is not row and len(site.calls) != 1:
                    continue
                for fn in site.calls:
                    if fn not in visible or row.end - site.start >= 12:
                        continue
                    if not (words(name) - words(fn)) & terms:
                        continue
                    matched = terms.intersection(
                        set(site.terms) | set(row.terms) | words(name)
                    )
                    if len(matched) < 2:
                        continue
                    previous = links.get(fn)
                    if previous and row.end - min(previous[0], site.start) < 12:
                        links[fn] = (
                            min(previous[0], site.start),
                            row.end,
                            max(previous[2], len(matched)),
                        )
                    elif not previous or previous[2] < len(matched):
                        links[fn] = (site.start, row.end, len(matched))
        for var in row.writes:
            writers[var] = row
    for fn, (start, end, hits) in links.items():
        yield start, end, visible[fn], hits


def _handlers(loc, rows, terms, source, read):
    """The statement projection stores the effect but omits exception headers."""
    raw = None
    for row in rows:
        if (
            row.kind not in {"raise", "return"}
            or row.start <= loc.start
            or len(terms.intersection(row.terms)) < 3
        ):
            continue
        if raw is None:
            raw = read(loc)
        header = raw[row.start - 2].strip()
        if (
            not header.startswith(b"except ")
            or not header.endswith(b":")
            or len(header) > 1024
        ):
            continue
        try:
            handler = ast.parse(b"try: pass\n" + header + b" pass").body[0]
        except (SyntaxError, ValueError, RecursionError):
            continue
        if isinstance(handler, ast.Try) and len(handler.handlers) == 1:
            yield Choice(
                loc,
                row.start - 1,
                row.end,
                source,
                "handled_effect",
                len(terms.intersection(row.terms)),
            )


def _mutations(loc, rows, terms, source, read):
    """Check only gaps after a relevant binding. The v4 facts omit subscript stores."""
    raw = None
    for row, following in zip(rows, rows[1:]):
        if (
            row.kind != "bind"
            or len(row.writes) != 1
            or not row.calls
            or not terms.intersection(row.terms)
        ):
            continue
        if (
            not row.end + 1 < following.start <= min(row.end + 4, loc.end)
            or following.start - row.start > 12
        ):
            continue
        # Parse a small slice of pinned source. A blank or comment is not an effect.
        if raw is None:
            raw = read(loc)
        text = raw[row.end].strip()
        if not text.startswith(row.writes[0].encode()) or len(text) > 4096:
            continue
        try:
            tree = ast.parse(text.decode("utf8"))
        except (SyntaxError, UnicodeError, ValueError, RecursionError):
            continue
        if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Assign):
            continue
        target = tree.body[0].targets[0]
        if not isinstance(target, ast.Subscript):
            continue
        while isinstance(target, ast.Subscript):
            target = target.value
        if isinstance(target, ast.Name) and target.id == row.writes[0]:
            hit = terms.intersection(words(text.decode()) | set(row.terms))
            if len(hit) >= 2 and _producer_matches(raw, row, terms):
                yield Choice(
                    loc, row.start, row.end + 1, source, "bound_mutation", len(hit)
                )


def _producer_matches(raw, row, terms):
    """Distinguish the producer from incidental nouns in its arguments."""
    binding = b"\n".join(raw[row.start - 1 : row.end]).strip()
    if len(binding) > 4096:
        return False
    try:
        statements = ast.parse(binding.decode("utf-8")).body
    except (SyntaxError, UnicodeError, ValueError, RecursionError):
        return False
    if len(statements) != 1 or not isinstance(
        statements[0], (ast.Assign, ast.AnnAssign)
    ):
        return False
    call = statements[0].value
    if not isinstance(call, ast.Call):
        return False
    producer = call.func
    while isinstance(producer, ast.Attribute):
        if terms.intersection(words(producer.attr)):
            return True
        producer = producer.value
    return isinstance(producer, ast.Name) and bool(
        terms.intersection(words(producer.id))
    )


def relationships(
    nodes, index, covered, terms, tests, *, origins=None, read=None, calls=None
):
    facts = {v: index.get((v.blob, v.start), ()) for v in nodes}
    if calls is None:
        calls, *_ = _edges(facts, covered, terms)
    leaves = {v: v.name.rsplit(".", 1)[-1] for v in facts}
    counts = Counter(leaves.values())
    anchors = set(nodes[:2] if origins is None else origins[:2])
    visible = {}
    for loc, rows in facts.items():
        name = leaves[loc]
        if (
            loc not in anchors
            or counts[name] != 1
            or is_test_path(loc.path)
            or len(name) < 3
            or name.startswith("__")
        ):
            continue
        seen = covered.get(loc.path, {})
        for row in rows:
            if (
                row.start in seen
                and seen[row.start] < 3
                and all(n in seen for n in range(row.start, row.end + 1))
            ):
                visible[name] = seen[row.start]
                break

    # A visible assertion on this exact result has already established
    # the test link. Do not introduce a competing scenario for the same API.
    for fn in tuple(visible):
        call = calls.get(fn)
        if call and call[1] in anchors and is_test_path(call[1].path):
            seen = covered.get(call[1].path, {})
            if _tested_terms(facts[call[1]], call[2], seen, terms):
                del visible[fn]

    def candidates():
        assertions = []
        for loc, rows in facts.items():
            name = leaves[loc]
            if is_test_path(loc.path):
                if (
                    tests
                    and name.startswith("test")
                    and visible
                    and (words(name) & terms)
                ):
                    for a, b, source, hits in _assertions(rows, visible, terms, name):
                        if not any(
                            i in covered.get(loc.path, {}) for i in range(a, b + 1)
                        ):
                            assertions.append(
                                Choice(loc, a, b, source, "result_assertion", hits)
                            )
                continue
            call = calls.get(name)
            if not call and name == "__post_init__" and "." in loc.name:
                owner = loc.name.rsplit(".", 1)[0]
                if any(n.name == owner and n.path == loc.path for n in facts):
                    call = calls.get(owner.split(".")[-1])
            if not call or call[0] != 0 or call[1] == loc or call[1] not in anchors:
                continue
            if read and rows:
                yield from _mutations(loc, rows, terms, call[0], read)
                yield from _handlers(loc, rows, terms, call[0], read)
            constants = index.get((loc.blob, 0), ())
            tested = set()
            if is_test_path(call[1].path):
                tested = _tested_terms(
                    facts[call[1]], call[2], covered.get(call[1].path, {}), terms
                )
            for a, b, kind, hits in _outcomes(
                rows, terms, tested, constants, covered.get(loc.path, {})
            ):
                target = loc
                if kind == "constant_definition":
                    target = Location(
                        loc.path,
                        loc.blob,
                        next(v.writes[0] for v in constants if v.start == a),
                        a,
                        b,
                    )
                yield Choice(target, a, b, call[0], kind, hits)

        # Avoid showing several unrelated tests of the same entry point.
        if assertions:
            yield max(assertions, key=lambda x: (x.strength, -x.source))

    for x in candidates():
        if x.end - x.start < 12 and not any(
            n in covered.get(x.loc.path, {}) for n in range(x.start, x.end + 1)
        ):
            yield x
