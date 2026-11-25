# Projection definition context: Nexa_Code 0.5.6

This directory preserves the tested 0.5.6 source snapshot and regression evidence. The archive root package remains historical. The source snapshot is self-contained; it does not require the ignored local release directories to run fixture tests.

The selector previously returned a complete projection method while omitting the record declaration needed to interpret omitted constructor arguments. The fix reuses the existing static projection validator to retain the related same-file dataclass field declarations and defaults. It does not infer runtime behavior, grant test-backed proof, or claim general dependency expansion. Required projection context exceeding the response budget returns `budget_exceeded`.

`fix-from-0.5.5.patch` isolates the implementation and version changes against the installed 0.5.5 baseline. `source/` contains the complete 0.5.6 package so that the fix is reproducible independently of older archive packages.

Run the 73 selected fixture regressions from this directory using Python 3.11 or newer:

```sh
PYTHONPATH=source python3 -m unittest discover -s tests -v
```

`verification.log` records the passing run. `baseline-regression.log` records the new tests failing against unmodified 0.5.5. The real committed-code replays and installed stdio MCP exchange are retained in `replay-result.json` and `installed-stdio-result.json`. Those replays depend on the separately registered Nexa_Compute repository and its pinned commit; they are not generic fixture tests. Receipt paths describe the original local execution environment.

The checked case returned `LockedProtocol.acquisition_view` at lines 59-71 and `Protocol` fields at lines 15-26 of `nexa_evals/core/protocol.py`, commit `c5f2c31f70b754d02bdd2b0e257477e90018c90e`. This establishes source context for the omitted `references` and `acceptance` defaults. Broader retrieval-quality and performance qualification remain open.
