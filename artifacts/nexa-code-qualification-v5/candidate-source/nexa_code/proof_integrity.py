"""Bind static witnesses to all consulted source bytes before publication."""

import hashlib
import io
import tokenize
from pathlib import PurePosixPath


def fingerprint(sources, result):
    """Keep verification records internal; public proof dependencies stay compact.

    A failed lookup is evidence too: an excluded/unindexed package initializer
    must never be treated as an absent initializer. Existing proof compilers
    without explicit causal records conservatively verify every loaded source.
    """
    proof = result["behavior_proof"]
    declared = proof.get("dependencies")
    chosen = (
        {PurePosixPath(d["path"]) for d in declared}
        if declared
        else {PurePosixPath(p) for p, src in sources.cache.items() if src}
    )
    chosen.update(PurePosixPath(proof[k]) for k in ("test_path", "target_path"))
    # Include every loaded package initializer: these execute even when no
    # definition from them appears in a returned passage.
    chosen.update(
        PurePosixPath(p)
        for p, src in sources.cache.items()
        if src and PurePosixPath(p).name == "__init__.py"
    )
    records = []
    for path in sorted(chosen):
        source = sources.load(path)
        if not source:
            raise ValueError("Proof dependency is missing from the index")
        expected = next(
            (d["blob"] for d in declared or [] if d["path"] == str(path)), source[0]
        )
        if source[0] != expected:
            raise ValueError("Proof dependency identity disagrees with the index")
        records.append(
            dict(
                path=str(path),
                blob=source[0],
                text_sha256=hashlib.sha256("\n".join(source[1]).encode()).hexdigest(),
            )
        )
    records.extend(
        dict(path=str(path), absent=True)
        for path, source in sources.cache.items()
        if source is None
    )
    if len(records) > 512:
        raise ValueError("Static proof dependency bound exceeded")
    result["proof_verification"] = records
    return result


def verify(revision, read, records, scope, verified_blob):
    """Check index text, object identity, policy and negative path lookups."""
    if not records:
        raise ValueError("Missing proof dependency verification records")
    paths = [r["path"] for r in records]
    tree = dict(revision.tree_entries(revision.sha, *paths, exact=True))
    for record in records:
        path = record["path"]
        if record.get("absent"):
            if path in tree:
                raise ValueError("A missing indexed dependency exists in the Git tree")
            continue
        if scope and not path.startswith(scope + "/"):
            raise ValueError("Proof dependency is outside the selected scope")
        entry = tree.get(path)
        if entry is None or entry.oid != record["blob"]:
            raise ValueError("Proof dependency disagrees with the eligible Git tree")
        data = verified_blob(read, entry)
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        text = data.decode(encoding)
        canonical = text.removesuffix("\n")
        if hashlib.sha256(canonical.encode()).hexdigest() != record["text_sha256"]:
            raise ValueError("Proof dependency index text disagrees with Git source")
