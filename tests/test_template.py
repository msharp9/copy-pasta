import json
import shutil
import subprocess
from pathlib import Path

import pytest
from copier import run_copy, run_update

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
FASTAPI_FILES = ["src/api.py", "tests/test_api.py"]
NEXTJS_FILES = [
    "frontend/.nvmrc",
    "frontend/AGENTS.md",
    "frontend/app/globals.css",
    "frontend/app/layout.tsx",
    "frontend/app/page.test.tsx",
    "frontend/app/page.tsx",
    "frontend/components.json",
    "frontend/e2e/home.spec.ts",
    "frontend/eslint.config.mjs",
    "frontend/lib/site.ts",
    "frontend/lib/utils.ts",
    "frontend/package.json",
    "frontend/playwright.config.ts",
    "frontend/tsconfig.json",
    "frontend/vitest.config.ts",
]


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


def test_existing_readme_is_not_overwritten(copie, tmp_path):
    target = tmp_path / "existing"
    target.mkdir()
    (target / "README.md").write_text("mine\n")

    run_copy(str(Path(__file__).parent.parent), target, data={"project_type": "go"}, defaults=True, vcs_ref="HEAD")

    assert (target / "README.md").read_text() == "mine\n"


def test_update_delivers_template_changes(tmp_path):
    def git(*args, cwd):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    src = tmp_path / "src"
    shutil.copytree(Path(__file__).parent.parent, src, ignore=shutil.ignore_patterns(".git", ".venv"))
    git("init", "-q", cwd=src)
    git("add", "-A", cwd=src)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "v1", cwd=src)
    git("tag", "v1.0.0", cwd=src)
    dst = tmp_path / "dst"
    run_copy(str(src), dst, data={"project_type": "go"}, defaults=True)
    git("init", "-q", cwd=dst)
    git("add", "-A", cwd=dst)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "gen", cwd=dst)

    agents = src / "template" / "AGENTS.md.jinja"
    agents.write_text(agents.read_text() + "\n- **New convention.**\n")
    git("add", "-A", cwd=src)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "v2", cwd=src)
    git("tag", "v2.0.0", cwd=src)
    run_update(dst, defaults=True, overwrite=True)

    assert "New convention" in (dst / "AGENTS.md").read_text()


@pytest.mark.parametrize(
    ("backend", "frontend"),
    [("none", "none"), ("fastapi", "none"), ("none", "nextjs"), ("fastapi", "nextjs")],
)
def test_backend_and_frontend_combinations(copie, backend, frontend):
    result = copie.copy(extra_answers={"backend": backend, "frontend": frontend})

    assert result.exit_code == 0
    for path in FASTAPI_FILES:
        assert (result.project_dir / path).exists() == (backend == "fastapi"), path
    for path in NEXTJS_FILES:
        assert (result.project_dir / path).exists() == (frontend == "nextjs"), path
    assert ("fastapi" in read(result, "pyproject.toml")) == (backend == "fastapi")
    assert ("frontend:" in read(result, ".github/workflows/ci.yml")) == (frontend == "nextjs")
    assert ('"npm"' in read(result, ".github/dependabot.yml")) == (frontend == "nextjs")
    assert ('"eslint-config-next"' in read(result, ".github/dependabot.yml")) == (frontend == "nextjs")
    assert ("/frontend/node_modules/" in read(result, ".gitignore")) == (frontend == "nextjs")
    for doc in ["AGENTS.md", "README.md"]:
        assert ("fastapi dev src/api.py" in read(result, doc)) == (backend == "fastapi")
        assert ("npm run dev" in read(result, doc)) == (frontend == "nextjs")
    assert not (result.project_dir / "frontend" / "package-lock.json").exists()


def test_fastapi_app_title_survives_any_name(copie):
    result = copie.copy(extra_answers={"name": 'My "quoted" <app>', "backend": "fastapi", "frontend": "nextjs"})

    assert result.exit_code == 0
    assert json.loads(read(result, "frontend/lib/site.ts").removeprefix("export const siteName = ").rstrip(";\n")) == (
        'My "quoted" <app>'
    )
    compile(read(result, "src/api.py"), "api.py", "exec")


def test_python_ignores_do_not_hide_frontend_dirs(copie):
    project = copie.copy(extra_answers={"backend": "fastapi", "frontend": "nextjs"}).project_dir
    paths = [f"frontend/app/{name}/x" for name in ["build", "dist", "lib", "downloads", "var", "parts", "env"]]
    paths.append("frontend/lib/utils.ts")

    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    ignored = subprocess.run(["git", "check-ignore", *paths], cwd=project, capture_output=True, text=True, check=False)
    assert ignored.stdout == ""
    assert ignored.returncode == 1


def test_python_build_output_is_still_ignored(copie):
    project = copie.copy().project_dir

    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    for path in ["build/x", "dist/x", ".venv/x", "src/__pycache__/x.pyc"]:
        subprocess.run(["git", "check-ignore", "-q", path], cwd=project, check=True)


@pytest.mark.parametrize("project_type", ["go", "generic"])
@pytest.mark.parametrize("answer", [{"backend": "fastapi"}, {"frontend": "nextjs"}])
def test_backend_and_frontend_need_python(tmp_path, project_type, answer):
    with pytest.raises(ValueError, match="needs project_type python"):
        run_copy(
            str(Path(__file__).parent.parent),
            tmp_path / "project",
            data={"project_type": project_type, **answer},
            defaults=True,
            vcs_ref="HEAD",
        )


@pytest.mark.parametrize("project_type", ["go", "generic"])
def test_backend_and_frontend_not_recorded_for_other_types(copie, project_type):
    answers = read(copie.copy(extra_answers={"project_type": project_type}), ".copier-answers.yml")

    assert "backend" not in answers
    assert "frontend" not in answers
