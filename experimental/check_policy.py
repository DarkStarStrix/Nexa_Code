"""Post-trial challenge. Reuse a process across two policies at the same SHA."""

from pathlib import Path
import sys
import tempfile


def check(fixture):
    sys.path.insert(0, str(fixture.resolve()))
    from experimental.trial import git
    from nexa_code import config
    from nexa_code.prepared_source import PreparedQuery

    if Path(config.__file__).resolve().parents[1] != fixture.resolve():
        raise ValueError("Expected the edited fixture in an isolated process")
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve()
        git(root, "init", "-b", "main")
        (root / "private.py").write_text("def example(): pass\n")
        git(root, "add", "private.py")
        git(root, "commit", "-m", "sample")
        sha = git(root, "rev-parse", "HEAD")
        for prefix, expected in [("other", True), ("priv", False), ("other", True)]:
            settings = root / "settings.toml"
            settings.write_text(
                f'ignore_prefixes=["{prefix}"]\n[repositories.sample]\npath="{root}"\n'
            )
            query = PreparedQuery(config.load_config(settings), "sample", sha, "", 8192)
            if (query.load("private.py") is not None) != expected:
                raise AssertionError("Incorrect membership after policy change")
    print("PASS")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
