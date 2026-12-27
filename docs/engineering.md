# A manifest that changed as soon as it was written

An archive should describe files that are stable when a reader checks them. In the [earlier implementation](https://github.com/dassin-alan/research-workflow/blob/f36f10b157807aeccedee7da7d6ff300cac67c16/skills/research-workflow/scripts/research_workflow.py#L399), the controller compared the strings in the command line before resolving the selected files. Prefixing a name with `./` could get a changing record past that check.

## Reproduce it on disposable inputs

Run this from the repository root with Python 3.10 or later. The test suite creates temporary studies and invokes the CLI as a subprocess. No real research records or network access are needed.

```sh
python -m unittest discover -s tests -p test_workflow.py -k test_archive -v
```

| Selection passed to `snapshot --kind archive` | Expected outcome |
| --- | --- |
| `--path sample.txt --path ./sample.txt` | Exit 0 and one file in the manifest |
| `--path ./.research/archive/manifest.json` | Exit 1 and the original manifest bytes survive |
| `--path ./.research/state.json` or `--path .research//state.json` | Exit 1 and no rewrite of the manifest |

If the controller hashes its own output before replacing it, the new file immediately disagrees with the recorded hash. The state and review log have a different problem. They can change as the study advances.

[The controller](../skills/research-workflow/scripts/research_workflow.py) now resolves the project-relative paths before comparing them. It excludes its own output and the live records, removes duplicates and writes the remaining names in a stable order. File digests are streamed in 1 MiB blocks so the controller also works on Python 3.10.

## Limits of the check

The [regression tests](../tests/test_workflow.py) compare the manifest bytes before and after rejection. They also compare a multi-block input against a one-shot SHA-256 digest. Resolved paths do not detect every hard link or freeze files during a concurrent edit. Keep the source files stable while capturing the manifest. A matching digest cannot establish the origin of observations or the validity of a study.

AI assistance was used for the implementation, tests and documentation. All study inputs in this example are synthetic.
