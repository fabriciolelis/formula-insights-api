"""Every workflow runs its steps with pipefail, so a failed command in a pipeline
fails its step (issue #82). GitHub's default for run steps is `bash -e {0}`,
without pipefail; an explicit `shell: bash` runs `bash --noprofile --norc -eo
pipefail {0}`."""

import re
from pathlib import Path

import pytest

WORKFLOWS = sorted((Path(__file__).parents[1] / ".github/workflows").glob("*.yml"))


def test_there_are_workflows_to_check():
    assert WORKFLOWS


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_every_workflow_runs_its_steps_with_pipefail(workflow):
    text = workflow.read_text(encoding="utf-8")
    assert "\ndefaults:\n  run:\n    shell: bash\n" in text
    assert re.findall(r"^\s+shell: (.*)$", text, re.MULTILINE) == ["bash"]
