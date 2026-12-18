# An experiment, not the product. The product's own tests, run against the model in the place of the product's core.
# From the project's root, with the built model's path in DOKIMOS_MODEL and this folder on PYTHONPATH:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 -m pytest development/tests -q -p no:cacheprovider -p the_model_in_the_tests
#
# pytest loads this file before it gathers any test. It puts the model where `from dokimos import _core` finds the core,
# so every test, and every part of the product that calls the core, calls the model. Nothing of the product is changed.
#
# With DOKIMOS_MODEL_IS_TOLD=what_each_dataset_states, the model's own engine/run.py also takes the place of the
# product's: it tells the core when the prices of the bars are known, as each dataset's description states it. Without
# it the product's file runs, which tells the core nothing of that, and the model takes what its switch says
# (the_model.py).
import os
import sys

import the_model

import dokimos  # noqa: E402

model = the_model.model_loaded_from(os.environ["DOKIMOS_MODEL"])
dokimos._core = model
sys.modules["dokimos._core"] = model
if os.environ.get("DOKIMOS_MODEL_IS_TOLD") == "what_each_dataset_states":
    import dokimos.engine  # noqa: E402

    dokimos.engine.run = the_model.the_model_s_run("dokimos.engine.run")
