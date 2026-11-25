"""Bind static witnesses to all consulted source bytes before publication."""

import ast
import hashlib
import io
import tokenize
from pathlib import PurePosixPath


def inert_setup_statement(statement):
    if isinstance(statement, ast.Pass):
        return True
    if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    # Pytest inspects hook names and fixture markers. Dunder names can also
    # change module attribute lookup independently of the body.
    if statement.name.startswith(("pytest", "__", "collect_", "setup_", "teardown_")):
        return False
    args = statement.args
    annotations = (
        arg.annotation
        for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg)
        if arg is not None
    )
    return (
        not statement.decorator_list
        and not getattr(statement, "type_params", ())
        and not (args.defaults or any(default is not None for default in args.kw_defaults))
        and statement.returns is None
        and all(annotation is None for annotation in annotations)
    )


def ancestor_setup_is_inert(sources, test_path):
    """Accept absent modules or declarations with no registration or evaluation."""
    for parent in PurePosixPath(test_path).parents:
        setup = sources.load(parent / "conftest.py")
        if setup is None:
            continue  # Git checks that a negative index lookup really is absent.
        tree = setup[2]
        body = tree.body[int(ast.get_docstring(tree) is not None):]
        if not all(inert_setup_statement(statement) for statement in body):
            return False
    return True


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
    # Even an inert conftest is a dependency. Bind its bytes when a compiler
    # declares only the causal path.
    ancestors = {parent / "conftest.py" for parent in PurePosixPath(proof["test_path"]).parents}
    setup_paths = {path for path in ancestors if sources.cache.get(path)}
    chosen.update(setup_paths)
    if declared and setup_paths:
        dependencies = {entry["path"]: entry["blob"] for entry in declared}
        for path in setup_paths:
            dependencies.setdefault(str(path), sources.cache[path][0])
        proof["dependencies"] = [dict(path=path, blob=blob)
                                 for path, blob in sorted(dependencies.items())]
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


def verify(revision, read, records, scope, verified_blob, *, retain=()):
    """Check index text, object identity, policy and negative path lookups."""
    if not records:
        raise ValueError("Missing proof dependency verification records")
    paths = [r["path"] for r in records]
    tree = dict(revision.tree_entries(revision.sha, *paths, exact=True))
    retained = {}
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
        if path in retain:
            retained[path] = (entry, data)
    return retained
