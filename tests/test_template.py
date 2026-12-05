import json
from pathlib import Path

import pytest
from copier import run_copy

COMMON_FILES = [
    ".copier-answers.yml",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/dependabot.yml",
    ".github/workflows/ci.yml",
    ".github/zizmor.yml",
    ".gitignore",
    ".pre-commit-config.yml",
    "AGENTS.md",
    "README.md",
]
GO_GITIGNORE = ["/bin/", "coverage.out", "*.test", ".DS_Store"]
PYTHON_FILES = ["src/main.py", "pyproject.toml", "tests/test_main.py"]


def read(result, path):
    return (result.project_dir / path).read_text()


def test_template(copie):
    result = copie.copy()

    assert result.exit_code == 0
    assert result.exception is None
    assert result.project_dir.is_dir()
    assert result.answers["name"] == "default_name"
    assert result.answers["project_type"] == "python"


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_common_files(copie, project_type):
    result = copie.copy(extra_answers={"project_type": project_type})

    for file_path in COMMON_FILES:
        assert (result.project_dir / file_path).exists(), f"Template file {file_path} does not exist"


def test_python_files(copie):
    result = copie.copy()

    for file_path in PYTHON_FILES:
        assert (result.project_dir / file_path).exists(), f"Template file {file_path} does not exist"
    assert "fail_under = 95" in read(result, "pyproject.toml")


def test_generic_has_no_python_scaffold(copie):
    result = copie.copy(extra_answers={"project_type": "generic"})

    assert result.exit_code == 0
    for path in ["pyproject.toml", "src", "tests"]:
        assert not (result.project_dir / path).exists(), f"{path} should not exist in a generic project"
    for path in [".gitignore", ".pre-commit-config.yml", ".github/workflows/ci.yml", "README.md", "AGENTS.md"]:
        text = read(result, path)
        for python_only in ["uv ", "ruff", "pytest", "__pycache__"]:
            assert python_only not in text, f"{python_only!r} leaked into generic {path}"


def test_rejects_unknown_project_type(copie):
    result = copie.copy(extra_answers={"project_type": "cobol"})

    assert result.exit_code != 0


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_shared_conventions(copie, project_type):
    result = copie.copy(extra_answers={"project_type": project_type})
    agents = read(result, "AGENTS.md")

    for convention in ["commit SHA", ".worktrees/<branch>", "No comments in code", "write-adr", "95%", "review-pr"]:
        assert convention in agents
    assert ".DS_Store" in read(result, ".gitignore")
    assert ".worktrees/" in read(result, ".gitignore").splitlines()
    assert "zizmor" in read(result, ".pre-commit-config.yml")
    assert "hash-pin" in read(result, ".github/zizmor.yml")


def test_ci_pins_actions_by_sha(copie):
    for project_type in ["python", "go", "generic"]:
        ci = read(copie.copy(extra_answers={"project_type": project_type}), ".github/workflows/ci.yml")
        uses = [line.split("uses:")[1].strip() for line in ci.splitlines() if "uses:" in line]
        assert uses
        for ref in uses:
            sha = ref.split("@")[1].split()[0]
            assert len(sha) == 40, f"{ref} is not pinned by SHA"


def test_can_be_named_anything(copie):
    result = copie.copy(extra_answers={"name": "Named @nything-You_Want$"})

    assert result.exit_code == 0
    assert result.exception is None


def test_readme_beads_setup_only_when_used(copie):
    with_beads = copie.copy(extra_answers={"use_beads": True}).project_dir / "README.md"
    without = copie.copy().project_dir / "README.md"

    assert "bd hooks install" in with_beads.read_text()
    assert "bd bootstrap" in with_beads.read_text()
    assert "bd " not in without.read_text()


def test_agents_beads_section_only_when_used(copie):
    with_beads = read(copie.copy(extra_answers={"use_beads": True}), "AGENTS.md")
    without = read(copie.copy(), "AGENTS.md")

    assert "notes in beads" in with_beads
    assert "bd " not in without
    assert "issue tracker" in without


def test_gitignore_data_dirs_only_at_root(copie):
    gitignore = read(copie.copy(extra_answers={"project_type": "generic"}), ".gitignore").splitlines()

    for directory in ["output", "data", "datasets", "plan", "models"]:
        assert f"/{directory}/" in gitignore
        assert f"{directory}/" not in gitignore


def test_renovate_copier_config_only_when_opted_in(copie):
    opted_in = copie.copy(extra_answers={"auto_update": True})
    default = copie.copy()

    assert not (default.project_dir / "renovate.json").exists()
    config = json.loads(read(opted_in, "renovate.json"))
    assert config["enabledManagers"] == ["copier"]
    assert "Renovate" not in read(opted_in, "README.md")


def test_go_project(copie):
    result = copie.copy(extra_answers={"project_type": "go"})

    for path in ["pyproject.toml", "src", "tests"]:
        assert not (result.project_dir / path).exists()
    gitignore = read(result, ".gitignore").splitlines()
    for entry in GO_GITIGNORE:
        assert entry in gitignore
    assert "go test -race ./..." in read(result, "AGENTS.md")
    assert "golangci-lint run" in read(result, "AGENTS.md")
    ci = read(result, ".github/workflows/ci.yml")
    assert "go-version-file: go.mod" in ci
    assert "go test -race" in ci
    assert "golangci-lint-action" in ci
    assert "gomod" in read(result, ".github/dependabot.yml")
    assert "/bin/" not in read(copie.copy(extra_answers={"project_type": "generic"}), ".gitignore")


def test_gitignore_beads_entries_only_when_used(copie):
    with_beads = read(copie.copy(extra_answers={"use_beads": True}), ".gitignore").splitlines()
    without = read(copie.copy(), ".gitignore").splitlines()

    assert ".dolt/" in with_beads
    assert ".beads/proxieddb/" in with_beads
    assert ".dolt/" not in without


def test_existing_files_are_not_overwritten(copie, tmp_path):
    target = tmp_path / "existing"
    (target / ".github/workflows").mkdir(parents=True)
    existing = ["AGENTS.md", "README.md", ".github/workflows/ci.yml", ".github/dependabot.yml"]
    for path in existing:
        (target / path).write_text("mine\n")

    run_copy(str(Path(__file__).parent.parent), target, data={"project_type": "go"}, defaults=True, vcs_ref="HEAD")

    for path in existing:
        assert (target / path).read_text() == "mine\n"
