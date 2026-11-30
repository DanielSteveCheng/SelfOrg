# Locked dependencies

`pyproject.toml` lists what SelfOrg needs (lower bounds). These files pin the **exact versions and
hashes** used for release builds and CI, so a build never silently picks up a new (or tampered)
package:

| File | What | Install |
|---|---|---|
| `app.lock` | the engine the desktop app runs (shipped in the installer) | `pip install --require-hashes -r requirements/app.lock` |
| `dev.lock` | the engine + tests and lint tools | `pip install --require-hashes -r requirements/dev.lock` then `pip install --no-deps -e .` |

Speech-to-text (`.[transcribe]`) isn't locked: it's an optional add-on installed on the user's computer.

To update after changing `pyproject.toml` (or to take new versions):

```
pip-compile --generate-hashes --strip-extras -o requirements/app.lock pyproject.toml
pip-compile --generate-hashes --strip-extras --allow-unsafe --extra dev -o requirements/dev.lock pyproject.toml
```

Add `--upgrade` to move everything to the newest versions, then run the tests.
