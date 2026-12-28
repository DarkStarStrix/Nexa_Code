"""Complete local data and control paths from already inspected statements."""

from collections import defaultdict

from nexa_code.evidence import result_size
from nexa_code.retrieval import is_test_path

from .global_search import _FILLER, _variants
from .search import Location, QUESTION_FILLER, words
from .statement_index import lookup
from .passages import plan_passages
from .structural import Choice, _edges, relationships


def _groups(rows):
    """Collect lexical leads only. An earlier writer need not reach every branch."""
    parents = {}
    writers = {}
    for row in rows:
        parents[row.start] = row
        linked = []
        if row.parent in parents:
            linked.append(parents[row.parent])
        for name in row.reads:
            if name in writers:
                linked.append(writers[name])
        for name in row.writes:
            writers[name] = row
        yield row, linked


def _limits(loc, rows, constants, terms, source):
    """A named bound and the decision using it are separate evidence."""
    bounds = {
        "bound",
        "range",
        "limit",
        "maximum",
        "minimum",
        "threshold",
        "max",
        "min",
        "cap",
    }
    if not constants or not terms & bounds:
        return
    for row, links in _groups(rows):
        if row.kind not in ("raise", "return"):
            continue
        for guard in links:
            if guard.kind != "guard" or row.end - guard.start >= 10:
                continue
            for name in guard.reads:
                if (
                    not name.isupper()
                    or not words(name) & bounds
                    or not (words(name) & terms) - bounds
                ):
                    continue
                matches = [r for r in constants if name in r.writes]
                if len(matches) != 1 or any(name in r.writes for r in rows):
                    continue
                bound = matches[0]
                if bound.end - bound.start >= 10:
                    continue
                target = Location(loc.path, loc.blob, name, bound.start, bound.end)
                yield Choice(loc, guard.start, row.end, source, "bounded_decision", 20)
                yield Choice(target, bound.start, bound.end, source, "module_bound", 19)


def _helpers(facts, called, covered, terms, present):
    """Finish one short call, including an explicitly named delegated return."""
    for loc, rows in facts.items():
        leaf = loc.name.rsplit(".", 1)[-1]
        caller = called.get(leaf)
        if (
            not rows
            or not caller
            or caller[0] >= 3
            or loc.end - loc.start >= 16
            or is_test_path(loc.path)
        ):
            continue
        if any(i in covered.get(loc.path, {}) for i in range(loc.start, loc.end + 1)):
            continue
        source, _, call = caller
        body = terms & set().union(*(r.terms for r in rows))
        forwarded = (
            set(rows[0].calls) & terms
            if len(rows) == 1 and rows[0].kind == "return"
            else set()
        )
        direct = (
            call.kind == "return"
            and source == 0
            and len(rows) > 1
            and any(r.kind == "return" for r in rows)
        )
        fills_gap = call.kind == "bind" and source == 0 and bool(body - present)
        named_call = call.kind == "call" and bool(terms & words(leaf))
        specific = (
            len(body) >= 3 and (fills_gap or named_call) and not leaf[:1].isupper()
        )
        if not (forwarded or direct or specific):
            continue
        yield Choice(loc, loc.start, loc.end, source, "called_body", 10)
        for target in facts:
            if (
                target.path == loc.path
                and target.name in forwarded
                and target.end - target.start < 16
            ):
                yield Choice(
                    target, target.start, target.end, source, "delegated_return", 9
                )


def _blocks(loc, rows, terms, caller, origin, frequency, seen):
    test = is_test_path(loc.path)
    test_call = caller and is_test_path(caller[1].path)
    source = caller[0] if caller else origin or 0
    named = words(loc.name.rsplit(".", 1)[-1]) & terms
    seen_terms = set().union(*(r.terms for r in rows if r.start in seen))
    for effect, links in _groups(rows):
        if effect.kind == "guard" or (test and effect.kind != "assert"):
            continue
        if effect.end - effect.start >= 16:
            continue
        group = [effect] + [r for r in links if effect.end - r.start < 10]
        lo = min(r.start for r in group)
        hi = effect.end
        hit = terms & set().union(*(r.terms for r in group))
        if not hit:
            continue
        guard = any(r.kind == "guard" for r in group)
        if test:
            role = "statement_test"
        elif test_call and (guard or effect.kind == "return" or links):
            role = "test_target"
        elif (
            effect.kind == "raise"
            and guard
            and len(hit) >= 2
            and (origin is not None or len(hit) >= 3)
        ):
            role = "guard_effect"
        elif (
            origin is not None
            and links
            and (guard or hi - lo < 4)
            and (origin < 2 or len(hit) >= 3)
        ):
            role = "local_effect"
        else:
            continue
        # Prefer uncommon query terms, a nearby effect and evidence crossing
        # the edge of an existing read. Scores only order alternative leads.
        strength = sum(1 + 4 / (1 + frequency[w]) for w in sorted(hit))
        strength += len(named - hit) * 0.8 + (caller is not None) + (origin is not None)
        strength += (
            int(effect.kind in ("return", "raise", "assert")) + (hi - lo < 4) + guard
        )
        if test_call:
            strength += 2
        if not test:
            strength += 2 * len(hit - seen_terms) if origin is not None else 0
            if (
                any(i in seen for i in (lo - 1, lo, hi))
                and hi not in seen
                and len(hit) >= 2
            ):
                strength += 3
        yield Choice(loc, lo, hi, source, role, strength)


def _opens_gap(x, rows, seen, terms, referenced):
    """A topic can have many branches. Prefer a missing outcome over a sibling."""
    leaf = x.loc.name.rsplit(".", 1)[-1]
    earlier = [r for r in rows if r.start in seen]
    new = [r for r in rows if x.start <= r.start <= x.end]
    nearby = any(i in seen for i in (x.start - 1, x.start - 2, x.end + 1, x.end + 2))
    topics = terms & set().union(*(r.terms for r in new))
    if x.link == "statement_test":
        # Avoid entering unrelated fixture helpers or repeating a test.
        return (
            not earlier
            and leaf.startswith("test")
            and (len(topics) >= 4 or len(words(leaf) & terms) >= 2)
        )
    if x.link == "guard_effect":
        return nearby and leaf in referenced
    missing = topics - set().union(*(r.terms for r in earlier))
    if x.link == "local_effect":
        return len(missing) >= 2
    if not earlier:
        # A call name alone does not warrant another implementation.
        return len(topics) >= 3 and any(
            {effect.kind, dependency.kind} == {"guard", "bind"}
            for effect, links in _groups(new)
            for dependency in links
        )
    if nearby and any(r.kind in ("raise", "return", "call") for r in new):
        return True
    return len(missing) >= 2 and any(r.kind == "raise" for r in new)


def _choices(nodes, index, covered, terms, tests, *, edges=None):
    facts = {loc: index.get((loc.blob, loc.start), ()) for loc in nodes}
    called, frequency, referenced, present = edges or _edges(facts, covered, terms)
    yield from _helpers(facts, called, covered, terms, present)
    # Let already delivered blocks compete too. Do not promote a weaker
    # alternative simply because the strongest one is already on screen.
    best = {}
    for loc, rows in facts.items():
        if not rows or is_test_path(loc.path) and not tests:
            continue
        caller = called.get(loc.name.rsplit(".", 1)[-1])
        seen = covered.get(loc.path, {})
        origin = next((seen[r.start] for r in rows if r.start in seen), None)
        if not is_test_path(loc.path):
            yield from _limits(loc, rows, index.get((loc.blob, 0)), terms, origin or 0)
        for x in _blocks(loc, rows, terms, caller, origin, frequency, seen):
            if x.link not in best or best[x.link].strength < x.strength:
                best[x.link] = x
    # Purely local links are plentiful. Require a stronger signal than a
    # test or a named call and avoid opening a second unrelated file.
    for x in best.values():
        if x.strength < 7:
            continue
        if x.link == "guard_effect" and not covered.get(x.loc.path):
            continue
        if x.link == "local_effect" and not any(
            n in covered.get(x.loc.path, {}) for n in range(x.start - 1, x.end + 1)
        ):
            continue
        if x.link in ("local_effect", "guard_effect") and x.strength < 10:
            continue
        seen = covered.get(x.loc.path, {})
        if all(n in seen for n in range(x.start, x.end + 1)):
            continue
        if x.loc.end - x.loc.start < 16:
            lo, hi = x.loc.start, x.loc.end
        else:
            lo = max(x.loc.start, x.start - 3)
            hi = min(x.loc.end, x.end + 4)
        while lo <= hi and lo in seen:
            lo += 1
        while lo <= hi and hi in seen:
            hi -= 1
        if lo <= hi and not any(n in seen for n in range(lo, hi + 1)):
            candidate = Choice(x.loc, lo, hi, x.source, x.link, x.strength)
            if _opens_gap(candidate, facts[x.loc], seen, terms, referenced):
                yield candidate


def append_connected(
    session, result, refs, budget, *, planned=False, suggestions=None, response_cap=None
):
    """Spend only spare bytes after the caller's inspection and recovery leads."""
    if (
        not session.catalog
        or not session.catalog.prepared
        or budget - result_size(result) < 256
    ):
        return
    handles = [r if isinstance(r, str) else r["ref"] for r in refs]
    if not handles:
        return
    plan = session.global_candidates.get(handles[0])
    if (
        len(set(handles)) != len(handles)
        or not plan
        or any(session.global_candidates.get(r) is not plan for r in handles)
    ):
        return
    origins = [session._dereference(r) for r in handles]
    covered = defaultdict(dict)
    for i, a, b, *_ in result["items"]:
        covered[origins[i].path].update(dict.fromkeys(range(a, b + 1), i))
    for x in result.get("expansion", {}).get("items", []):
        covered[x["path"]].update(
            dict.fromkeys(range(x["start"], x["end"] + 1), x["input"])
        )
    _, queue = plan.ranked(session)
    pool = dict.fromkeys((*origins, *session.alternatives.get(handles[0], ()), *queue))
    prefix = session.scope + "/" if session.scope else ""
    nodes = [
        n
        for n in pool
        if n.path.startswith(prefix)
        and n.path.endswith(".py")
        and n.end - n.start < 512
    ]
    session.check_time()
    index = lookup(session.catalog.prepared, nodes)
    terms = _variants(
        plan.terms
        - _FILLER
        - QUESTION_FILLER
        - {"assert", "asserted", "where", "which", "what", "how"}
    )
    tests = plan.seeks_tests or bool(plan.terms & {"assert", "asserted"})
    facts = {loc: index.get((loc.blob, loc.start), ()) for loc in nodes}
    edges = _edges(facts, covered, terms)
    choices = sorted(
        _choices(nodes, index, covered, terms, tests, edges=edges),
        key=lambda x: -x.strength,
    )

    used = set()

    # Keep the complete original ordering, including overflow behavior.
    def ordered():
        yield from choices
        # Stop after the first successful route. A second plausible branch
        # is often a competing answer to a different question.
        if not used and budget - result_size(result) >= 256:
            yield from sorted(
                relationships(
                    nodes,
                    index,
                    covered,
                    terms,
                    tests,
                    origins=origins,
                    read=session._lines,
                    calls=edges[0],
                ),
                # A concrete receiver write is more specific than a sibling
                # guard sharing vocabulary with the same request.
                key=lambda x: (x.link != "bound_mutation", -x.strength),
            )

    _pack(session, result, budget, covered, ordered(), used)
    if (planned or suggestions is not None) and budget - result_size(result) >= 256:
        session.check_time()
        # The graph uses all original owners, including deferred ones. A
        # successful legacy route cannot close an unrelated missing path.
        passages = plan_passages(facts, covered, terms, tests, origins, queue)
        if suggestions is None:
            _pack(session, result, budget, covered, passages, set())
        else:
            _suggest(session, result, response_cap or budget, passages, suggestions)


def _suggest(session, result, budget, passages, available):
    """Publish candidate addresses only if one more compact read can fit.

    Reserve room for the largest individual suggestion, not for reading
    all of them. Bind new handles only on successful session publication.
    """
    needed = 256  # Minimum session budget for another call.
    offers = []
    for x in passages:
        session.check_time()
        ref = session._handle(x.loc)
        if ref in available:
            continue
        request = dict(ref=ref, start=x.start, end=x.end)
        offer = dict(
            input=x.source,
            match=x.link,
            path=x.loc.path,
            name=x.loc.name,
            request=request,
        )
        proposed = result_size(dict(result, suggestions=offers + [offer]))
        if proposed > budget:
            continue
        excerpt = session._excerpt(session._lines(x.loc), x.start, x.end)
        # Copy only the envelope shared by two compact inspect responses.
        single = {k: v for k, v in result.items() if k not in ("expansion", "items")}
        single["items"] = [
            [0, x.start, x.end, excerpt["text"], excerpt.get("encoding", "utf-8")]
        ]
        cost = max(needed, result_size(single) + 32)
        if proposed + cost > session.remaining:
            continue
        needed = cost
        offers.append(offer)
        available[ref] = x.loc
        if len(offers) == 2:
            break
    if offers:
        result["suggestions"] = offers


def _pack(session, result, budget, covered, choices, used):
    for x in choices:
        session.check_time()
        loc = x.loc
        if loc in used or not loc.start <= x.start <= x.end <= loc.end:
            continue
        if any(n in covered[loc.path] for n in range(x.start, x.end + 1)):
            continue
        if len(used) >= 2:
            result["expansion"]["truncated"] = True
            return
        row = dict(
            input=x.source,
            match=x.link,
            path=loc.path,
            name=loc.name,
            span=[loc.start, loc.end],
            start=x.start,
            end=x.end,
            **session._excerpt(session._lines(loc), x.start, x.end),
        )
        prior = "expansion" in result
        extra = result.setdefault(
            "expansion",
            dict(coverage="lexical_candidates_only", items=[], truncated=False),
        )
        extra["items"].append(row)
        if result_size(result) > budget:
            extra["items"].pop()
            extra["truncated"] = True
            if not extra["items"] and not prior:
                del result["expansion"]
            continue
        covered[loc.path].update(dict.fromkeys(range(x.start, x.end + 1), x.source))
        used.add(loc)
