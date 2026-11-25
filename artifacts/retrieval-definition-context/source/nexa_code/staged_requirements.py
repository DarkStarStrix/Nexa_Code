"""Bounds and complete evidence assembly for committed source requests."""

from collections import defaultdict
import json


# Every successful witness for a listed obligation contains these AST
# tokens in its own definition. A bound only screens a shortlist and
# can never produce either source evidence or a behavior proof.
_REQUIRED_SYNTAX = {
    "missing_key_response": frozenset({"false", "in", "return"}),
    "default_membership": frozenset({"default", "in", "return"}),
    "delete_and_return_presence": frozenset({"del", "in", "return"}),
    "reverse_normalized_comparison": frozenset({"reversed", "return"}),
    "checked_block_copy": frozenset({"divmod", "range", "read", "len", "raise", "write"}),
    "optional_heading_and_indentation": frozenset({"write", "replace"}),
}


def potential_witnesses(rows, facts, obligations):
    """Keep every possible witness, including entries with incomplete facts."""
    if not obligations or not obligations <= _REQUIRED_SYNTAX.keys():
        return rows
    required = set().union(*(_REQUIRED_SYNTAX[kind] for kind in obligations))
    surviving = []
    for row in rows:
        raw = facts.get((row[0], row[1], row[3]))
        if raw is not None:
            try:
                terms, operations = json.loads(raw)
                if (isinstance(terms, list) and terms and all(isinstance(t, str) for t in terms)
                        and isinstance(operations, list) and not required.issubset(terms)):
                    continue
            except (TypeError, ValueError):
                pass
        surviving.append(row)
    return surviving


def complete_owner_group(verified, count):
    """Assemble independent, grounded code witnesses for one owner."""
    groups = defaultdict(list)
    for (path, name), (scores, *entry) in verified.items():
        groups[path, name.rpartition(".")[0]].append((scores, tuple(entry)))
    complete = []
    for entries in groups.values():
        chosen = {}
        for index in range(count):
            scored = sorted(((scores[index], entry) for scores, entry in entries
                             if scores.get(index, 0) > 1), key=lambda pair:-pair[0])
            if not scored or len(scored) > 1 and scored[0][0] == scored[1][0]:
                break
            entry = scored[0][1]
            chosen[entry[0]] = entry
        else:
            if len(chosen) >= 2:
                complete.append(tuple(chosen.values()))
    return complete[0] if len(complete) == 1 else ()
