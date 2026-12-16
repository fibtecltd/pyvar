"""tests/test_no_cdk_import_in_tests.py — no test may import aws-cdk-lib (the pipeline's Synth build runs out of memory).

Reasoning:
- The pipeline runs the whole suite in one pytest process with `--cov=.` in the Synth CodeBuild project. It was SMALL (3 GB) until
  2026-12-01 and is MEDIUM (7 GB) now (`pyvar-cdk/stacks/pipeline_stack.py`, tests/test_cdk_pipeline_compute.py). Measured on
  2026-11-30 the suite peaks at about 2.3 GB of process memory in that command. aws-cdk-lib runs through the jsii kernel (a Node
  process that loads the whole library): one test that synthesized a three-resource stack added about 450 MB (2.3 to 2.8 GB) and
  the Synth build of the merge of #472 was killed with exit status 137, an out-of-memory kill on SMALL. GitHub's runners have
  16 GB, so the same test passed in CI. The rule stays after the larger project: the library adds memory and time for a check
  that the source tests and the CDK synth jobs already make.
- So the CDK tests READ the stack source (`ast`, regular expressions) and never import `aws_cdk`: tests/test_cdk_assistant_infra.py
  says so in its docstring, and this test pins it. The real synthesis is done by CI's "CDK synth check" job and by the
  pipeline's `cdk synth` step, in processes of their own. If the suite ever needs more than this, raise the compute size of the
  Synth project instead of loading the library in the test process.
"""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
FORBIDDEN = ("aws_cdk", "constructs")


def imported_modules(path: Path) -> list[str]:
    """Every module a test file imports, including `importorskip("x")` and `import_module("x")` calls."""
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in {"importorskip", "import_module", "__import__"} and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.append(arg.value)
    return found


def test_no_test_imports_the_cdk_library() -> None:
    offenders = {
        str(path.relative_to(TESTS)): [
            m for m in imported_modules(path) if m.split(".")[0] in FORBIDDEN
        ]
        for path in sorted(TESTS.rglob("*.py"))
        if path != Path(__file__).resolve()
    }
    offenders = {name: modules for name, modules in offenders.items() if modules}
    assert not offenders, (
        "a test imports aws-cdk-lib or constructs; the Synth build once ran out of memory on it (see this file's docstring) "
        f"(read the stack source instead, see this file's docstring): {offenders}"
    )


def test_the_detector_sees_every_form_of_import(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import aws_cdk as cdk\n"
        "from aws_cdk import assertions\n"
        "import pytest\n"
        "pytest.importorskip('aws_cdk')\n"
        "import importlib\n"
        "importlib.import_module('constructs')\n",
        encoding="utf-8",
    )
    forbidden = [m for m in imported_modules(sample) if m.split(".")[0] in FORBIDDEN]
    assert forbidden == ["aws_cdk", "aws_cdk", "aws_cdk", "constructs"]
