# The product before step 0.1

A copy of the product as it was before groundwork step 0.1 (PLAN §25.6), made on 2026-12-05. Nothing in it is changed.

It holds the package (`development/dokimos/`: its Python, its Rust and its built core), the configs, the tests of the package, and the build files of `archive/infrastructure/`, laid out as the project is.

## What it is for

Step 0.1 writes the engine afresh. This copy keeps the engine as it was, so that:
- each new test of step 0.1 can be shown to fail on the product as it was;
- the cost of a run is measured against the core before (PLAN §25.2);
- each difference in fills is traced against it.

It goes when step 0.1 is done, at the owner's word.

## How it was checked

- Its core is the live core of that day, byte for byte: SHA-256 `47e3f201…aadfa44`.
- The package's tests of that day (`development/tests/dokimos/`), run against it: 163 passed, the two pinned results among them, `86c880cd8f05b469` and `250c51b9b9217b6e`.
- Its `lib.rs` was saved two days after the core was built. So its source was built again, in a folder outside the project: that core passes the same 163 tests, with the same two pinned results. The source here is the core here.

## How to run something against it

From the project's root, put this folder's `development/` first on Python's path. In PowerShell:

```powershell
$env:PYTHONPATH = "research\experiments\the_product_before_step_0_1\development"; archive\infrastructure\.venv\Scripts\python.exe -m pytest --noconftest development\tests\dokimos; Remove-Item Env:PYTHONPATH
```

- `--noconftest` is needed: `development/tests/conftest.py` puts the live `development/` first on the path, ahead of this copy.
- A script does the same with `sys.path.insert(0, ".../the_product_before_step_0_1/development")` before it imports `dokimos`.
- `import dokimos._core; print(dokimos._core.__file__)` says which core is loaded.

The copy's own tests, in `development/tests/` here, look for the real set inside this folder and do not find it, so their runs on the real set are skipped. Run the live tests against the copy instead, as above.
