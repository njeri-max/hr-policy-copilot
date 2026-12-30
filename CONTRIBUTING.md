# Contributing

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/) and make.

```bash
make setup    # dependencies and git hooks
make run      # http://127.0.0.1:8000
make check    # lint, types, tests and answer quality, as in CI
```

## Changing a policy

Edit the file in `data/policies/`. Each clause is a `### LV-2.1 Title` heading. If a calculator uses a number, that number is also listed under `facts` in the file's header. Change both: the app refuses to start if they disagree.

Keep clause IDs stable, because people quote them. Give a new clause a new number instead of reusing an old one.

## Changing how questions are answered

Add the question to `evals/questions.jsonl` first. `expect` lists the acceptable clauses, `[]` means no clause covers it, and `"sensitive"` means it must go straight to a person. For a sum, add `"tool"` with the calculator that should be used; these run only with a model. Then run `make eval`.

The gates in `evals/run.py` stop quality from slipping. Raise them when a change improves the score. Lowering one needs a reason in the pull request.

## Adding a calculator

Add an input model, a function and a `TOOLS` entry in `app/tools.py`. The API, the calculator page and the AI model all pick it up from there. Take policy numbers from `facts`, never from a constant in code.

## Adding a model provider

If the service speaks OpenAI's chat format, add one line to `PROVIDERS` in `app/models.py`. Otherwise write an adapter there with `say` and `give_results`, and add a fake for it in `tests/test_assistant.py` so that it passes the same tests as the others.

## Keeping the browser demo working

The demo loads `app/browser.py` and everything it imports, with only pydantic installed. Import other packages inside the function that needs them. `tests/test_browser.py` checks this.

## What happens after a merge

Merging to `main` updates the [browser demo](https://njeri-max.github.io/hr-policy-copilot/). Render updates the [AI version](https://hr-policy-copilot.onrender.com) once CI passes. To see which commit it is running, check `version` on its [health page](https://hr-policy-copilot.onrender.com/healthz).

## Releasing

Update `version` in `pyproject.toml`, merge, then push a matching tag such as `v0.1.0`. The release workflow tests it, publishes the container to GHCR and creates a GitHub release.
