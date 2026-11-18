"""One-call retrieval with explicit snapshot identity and conservative evidence gates."""

import os
import re
import subprocess

from .config import find_source
from .evidence import read_revision_evidence, result_size
from .index import build_index
from .repository import Revision, valid_scope
from .retrieval import revision_snapshot
from .source_search import source_search


def retrieve(config, question, repo=None, sha=None, scope="", max_bytes=8192):
    if not isinstance(question, str) or not question.strip() or len(question) > 4096:
        raise ValueError("question must contain 1 to 4096 characters")
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
        raise ValueError("max_bytes must be an integer between 1024 and 65536")
    valid_scope(scope)
    if repo is None:
        repo = config.default_repo
        if repo is None and len(config.sources) == 1:
            repo = config.sources[0].name
        if repo is None:
            raise ValueError(
                "Select repo or configure default_repo; no unique repository is selected"
            )
    if not isinstance(repo, str) or not repo:
        raise ValueError("repo must be a registered repository name")
    source = find_source(config, repo)
    if sha is None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1"
        )
        sha = (
            subprocess.check_output(
                ["git", "rev-parse", "--verify", "HEAD^{commit}"],
                cwd=source.path,
                env=env,
                stderr=subprocess.PIPE,
            )
            .decode()
            .strip()
        )
    revision = Revision(config, repo, sha)
    # Probe only the snapshot metadata. A rebuildable local cache is the sole write.
    # Match only the explicit missing-snapshot error; corruption and other failures surface.
    try:
        with revision_snapshot(revision, scope, 1):
            pass
    except ValueError as exc:
        if not str(exc).startswith("No index for this snapshot and policy. Run:"):
            raise
        build_index(config, repo, revision.sha)
    # Requests for tests/proofs retain the conservative relationship publisher.
    # Ordinary source discovery never manufactures an implementation/test claim.
    proof_request = re.search(
        r"\b(?:tests?|tested|regressions?|assertions?|proof|proves?)\b", question, re.I
    )
    if proof_request:
        result = read_revision_evidence(revision, question, scope, max_bytes)
        if result.get("excerpts") and result.get("status") != "supported_relationship":
            result = dict(
                repo=repo,
                sha=revision.sha,
                scope=scope,
                status="insufficient_evidence",
                excerpts=[],
                link=None,
                reason="Source candidates do not establish the requested test/implementation proof.",
            )
        result.update(
            server_version="0.5.0",
            retrieval_route="strict_relationship",
            source_mode="committed_snapshot",
        )
        if result_size(result) > max_bytes:
            result = dict(
                repo=repo,
                sha=revision.sha,
                scope=scope,
                status="budget_exceeded",
                excerpts=[],
                link=None,
                server_version="0.5.0",
                retrieval_route="strict_relationship",
                source_mode="committed_snapshot",
                reason="Required evidence and metadata do not fit max_bytes.",
            )
        return result
    return source_search(revision, question, scope, max_bytes)
