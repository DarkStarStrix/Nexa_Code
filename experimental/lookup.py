"""Run discovery and a bounded source read in one local interaction."""

import argparse
import json
from nexa_code.evidence import result_size
from experimental.navigator.server import Navigator


def windows(rows, outline):
    """Prefer complete short definitions. Merge nearby matches inside the same reference."""
    options = []
    for pos, ref, a, b, name in outline:
        options.append((rows[pos][0], ref, a, b, name))
    groups = {}
    for path, ref, a, b, name, line, _, _ in rows:
        enclosing = [x for x in options if x[0] == path and x[2] <= line <= x[3]]
        if enclosing:
            path, ref, a, b, owner = min(enclosing, key=lambda x: x[3] - x[2])
        else:
            owner = name
        start, end = (
            (a, b)
            if owner and not owner.startswith("<") and b - a < 40
            else (max(a, line - 12), min(b, line + 12))
        )
        group = groups.setdefault(ref, dict(rows=[], named=False))
        group["named"] |= bool(name)
        group["rows"].append((start, end))
    requests = []
    for ref in sorted(groups, key=lambda k: not groups[k]["named"]):
        for a, b in sorted(groups[ref]["rows"]):
            if requests and requests[-1]["ref"] == ref and a <= requests[-1]["end"] + 1:
                requests[-1]["end"] = max(requests[-1]["end"], b)
            else:
                requests.append(dict(ref=ref, start=a, end=b))
    return requests


def lookup(server, question, *, max_bytes=8192, definitions=False, **pin):
    """Use only the public navigator interface. The two replies share a byte cap."""
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
        raise ValueError("Invalid byte cap")
    expand = not definitions and max_bytes >= 6144
    page = server.call(
        "discover",
        dict(
            pin,
            question=question,
            text=not definitions,
            compact=True,
            limit=12 if expand else 16,
            max_calls=3,
            max_bytes=max_bytes,
            reserve_bytes=max_bytes // 2 if expand else max_bytes * 2 // 3,
            budget=max_bytes // 3,
        ),
    )
    rows = page["items"]
    lookup_paths = {x[1]: x[0] for x in rows}
    spent = result_size(page)
    calls = 1
    outline = []
    if expand and rows:
        allowance = max_bytes - max_bytes // 2 - spent
        if allowance >= 384:
            extra = server.call(
                "follow",
                dict(
                    session=page["session"],
                    direction="outline",
                    compact=True,
                    limit=32,
                    refs=[x[1] for x in rows],
                    budget=min(allowance, 2400),
                ),
            )
            if any(extra[k] != page[k] for k in ("session", "sha", "scope", "repo")):
                raise ValueError("Outline changed source")
            spent += result_size(extra)
            calls += 1
            outline = extra["items"]
            for i, ref, *_ in outline:
                lookup_paths[ref] = rows[i][0]
    refs = windows(rows, outline)
    output = dict(
        repo=page["repo"],
        sha=page["sha"],
        scope=page["scope"],
        items=[],
        calls=calls,
        bytes=spent,
        more="next_offset" in page,
    )
    if not refs:
        return output
    read = server.call(
        "inspect", dict(session=page["session"], refs=refs, compact=True)
    )
    output.update(calls=calls + 1, bytes=output["bytes"] + result_size(read))
    if output["bytes"] > max_bytes or any(
        read[k] != page[k] for k in ("sha", "repo", "scope", "session")
    ):
        raise ValueError("Source or budget changed")
    output["more"] |= bool(read["omitted"] or "next_offset" in read)
    files = {}
    for i, a, b, text, encoding in read["items"]:
        path = lookup_paths[refs[i]["ref"]]
        lines = files.setdefault((path, encoding), {})
        for n, line in zip(range(a, b + 1), text.split("\n"), strict=True):
            lines[n] = line
    for (path, encoding), lines in files.items():
        start = end = None
        for n in sorted(lines):
            if end is None or n != end + 1:
                start = n
                block = []
                output["items"].append([path, start, encoding, block])
            block.append(lines[n])
            end = n
    return output


def printable(value):
    """Escape control characters in untrusted terminal output."""
    return "".join(
        ch if ch.isprintable() or ch == "\t" else ascii(ch)[1:-1] for ch in value
    )


def display(result):
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "items"}, separators=(",", ":")
        )
    )
    for path, start, encoding, lines in result["items"]:
        print(
            printable(path)
            if encoding == "utf-8"
            else f"{printable(path)} ({encoding})"
        )
        for n, line in enumerate(lines, start):
            print(n, printable(line))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--repo")
    parser.add_argument("--workspace")
    parser.add_argument("--sha")
    parser.add_argument("--scope")
    parser.add_argument("--max-bytes", type=int, default=8192)
    parser.add_argument("--definitions", action="store_true")
    display(
        lookup(
            Navigator(),
            **{k: v for k, v in vars(parser.parse_args()).items() if v is not None},
        )
    )
