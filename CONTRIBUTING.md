## Contributing

Contributions are welcome, and they are greatly appreciated! Every little bit
helps, and credit will always be given.

You can contribute in many ways:

### Translating PID Tune

Use the English message as the source key in `i18n.text("Language")`. Add the
same key to each JSON file under `src/pid_tune/locales/` (de, es, fr, it, ja, ko, pl, pt-BR, ru, zh-CN).
Keep keys sorted and save the files as UTF-8. Select the language before
importing desktop panels because some labels are built at import time.

If a word has different meanings or grammatical forms, give it a context.
For example, `i18n.text("Unknown", context="profiles")` uses the catalog key
`profiles | Unknown`. Its French translation is `Inconnue`. The English
interface displays only `Unknown`.

For non-negative integer counts use `i18n.counted(count, "file", "files")`.
All catalogs need the singular and plural keys. Polish and Russian also need
a `few | files` entry for counts such as 2, 3 and 24. Check 11–14 and 21
separately because Russian and Polish do not use the same singular rule.

Translate the whole sentence before inserting measurements with `.format()`.
Keep numbered fields, units, comparison signs, formulas, HTML and Betaflight
parameter names intact. Review the rendered result with `./run.sh --gui --lang fr`
or another supported language. Run `pytest -q tests/test_i18n.py` to check all
catalogs. Review the meaning of tuning advice and warnings in context as well.

### Types of Contributions

#### Report Bugs

Report bugs at https://github.com/stefapi/PID_tune/issues.

If you are reporting a bug, please include:

* Your operating system name and version.
* Any details about your local setup that might be helpful in troubleshooting.
* Detailed steps to reproduce the bug.

#### Fix Bugs

Look through the GitHub issues for bugs. Anything tagged with "bug" and "help
wanted" is open to whoever wants to implement it.

#### Implement Features

Look through the GitHub issues for features. Anything tagged with "enhancement"
and "help wanted" is open to whoever wants to implement it.

#### Write Documentation

pid_tune could always use more documentation, whether as part of the
official pid_tune docs, in docstrings, or even on the web in blog posts,
articles, and such.

#### Submit Feedback

The best way to send feedback is to file an issue at  https://github.com/stefapi/PID_tune/issues.

If you are proposing a feature:

* Explain in detail how it would work.
* Keep the scope as narrow as possible, to make it easier to implement.
* Remember that this is a volunteer-driven project, and that contributions
  are welcome :)

#### Local development

Install [uv](https://docs.astral.sh/uv/) and run these commands from the repository root.

```bash
./run.sh --help
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check src tests scripts
uv run --locked ruff format --check src tests scripts
uv run --locked mypy src scripts
```

For changes to decoding, units or timing, replay all nine logs with
`PIDCORE_CORPUS=1 uv run --locked pytest -q` from the repository root.
The [reference data](data/reference/) provides regression baselines. To compare
against the C decoder, install `blackbox_decode` on your PATH and set
`PIDCORE_AUDIT=1` alongside `PIDCORE_CORPUS=1` when running `tests/test_import.py`.

Include regression tests and update the documentation for changes in behavior.
Keep original flight files unchanged and generated reports out of commits.
