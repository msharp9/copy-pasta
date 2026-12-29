import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tomllib
import urllib.error
from collections import Counter
from pathlib import Path

import pytest
import yaml
from copier import run_copy, run_update
from jinja2 import Environment

COMMON_FILES = [
    ".copier-answers.yml",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/dependabot.yml",
    ".github/workflows/ci.yml",
    ".github/zizmor.yml",
    ".gitignore",
    "prek.toml",
    "AGENTS.md",
    "README.md",
]
GO_GITIGNORE = ["/bin/", "coverage.out", "*.test", ".DS_Store"]
PYTHON_FILES = ["src/main.py", "pyproject.toml", "tests/test_main.py"]
GO_FILES = ["go.mod", "main.go", "main_test.go"]
FASTAPI_FILES = ["src/api.py", "tests/test_api.py"]
SHARED_FRONTEND_FILES = [
    "frontend/.nvmrc",
    "frontend/.prettierignore",
    "frontend/.prettierrc.json",
    "frontend/components.json",
    "frontend/e2e/home.spec.ts",
    "frontend/lib/site.ts",
    "frontend/lib/utils.ts",
    "frontend/package.json",
    "frontend/playwright.config.ts",
    "frontend/test/setup.ts",
    "frontend/test/utils.test.ts",
    "frontend/tsconfig.json",
    "frontend/vitest.config.ts",
]
NEXTJS_FILES = [
    "frontend/AGENTS.md",
    "frontend/app/globals.css",
    "frontend/app/layout.tsx",
    "frontend/app/page.test.tsx",
    "frontend/app/page.tsx",
    "frontend/eslint.config.mjs",
    "frontend/next.config.ts",
    "frontend/postcss.config.mjs",
]
VITE_REACT_FILES = [
    "frontend/eslint.config.js",
    "frontend/index.html",
    "frontend/src/App.test.tsx",
    "frontend/src/App.tsx",
    "frontend/src/globals.css",
    "frontend/src/main.tsx",
    "frontend/vite.config.ts",
]
DOCKER_FILES = ["Dockerfile", ".dockerignore", ".github/workflows/image.yml", "scripts/image-src.sh"]
FRONTEND_FILES = {"none": [], "nextjs": NEXTJS_FILES, "vite-react": VITE_REACT_FILES}
TEMPLATE = Path(__file__).parent.parent
RUNNER_POOLS = "ci-arm64=3 ci-arm64-main=2 ci-amd64=4"
DOCKER_POOLS = "ci-docker-amd64=1 ci-docker-amd64-main=1 ci-docker-arm64=2"
SELF_HOSTED = {"self_hosted": True, "runner_pools": RUNNER_POOLS, "docker_pools": DOCKER_POOLS}
IMAGE_PUSH = {**SELF_HOSTED, "dockerfile": True, "image_platforms": "linux/amd64,linux/arm64"}
IMAGES = [
    {"name": "shop-api"},
    {
        "name": "shop-web",
        "context": "web",
        "dockerfile": "docker/web.Dockerfile",
        "platforms": "linux/amd64",
        "build_args": ["API_URL=/api", 'TITLE=The $HOME "shop" `x`', "EMPTY="],
    },
]
SEVERAL_IMAGES = {**SELF_HOSTED, "image_push": True, "image_platforms": "linux/amd64,linux/arm64", "images": IMAGES}
RUNNER = "${{ needs.runner.outputs.label }}"
DOCKER_RUNNER = "${{ needs.docker_runner.outputs.label }}"
CHOOSER = (
    "${{ !github.event.repository.private && 'ubuntu-24.04'"
    " || github.event_name == 'push' && 'ci-arm64-main' || 'ci-arm64' }}"
)
SELF_HOSTED_FILES = [
    ".github/actionlint.yaml",
    ".github/workflows/reruns.yml",
    ".github/workflows/runner.yml",
    "scripts/pick_runner.py",
]
IMAGE_PUSH_FILES = [".github/workflows/push-image.yml", "deploy/doorstep-app.yaml"]
PUSH_VARIABLES = ["IMAGE_PUSH_REGISTRY", "TS_IMAGE_PUSH_CLIENT_ID", "TS_IMAGE_PUSH_AUDIENCE", "TS_IMAGE_PUSH_TAG"]
ZIZMOR_HASH_PIN_ONLY = """---
rules:
  unpinned-uses:
    config:
      policies:
        "*": hash-pin
"""


def read(result, path):
    return (result.project_dir / path).read_text()


def workflows(result):
    return {
        path.name: yaml.safe_load(path.read_text())
        for path in sorted((result.project_dir / ".github/workflows").glob("*.yml"))
    }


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
    for path in [".gitignore", "prek.toml", ".github/workflows/ci.yml", "README.md", "AGENTS.md"]:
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

    for convention in ["commit SHA", ".worktrees/<branch>", "No comments in code", "write-adr", "review-pr"]:
        assert convention in agents
    rules = " ".join(agents.split())
    assert "Use “you” in chat" in rules
    assert "Keep the requester's name out of code, comments, docs, commits, PRs, and issues." in rules
    assert "Refer to them by role when needed and pass this preference on when delegating writing." in rules
    assert ".DS_Store" in read(result, ".gitignore")
    assert ".worktrees/" in read(result, ".gitignore").splitlines()
    assert "zizmor" in read(result, "prek.toml")
    assert "hash-pin" in read(result, ".github/zizmor.yml")


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_prek_config(copie, project_type):
    result = copie.copy(extra_answers={"project_type": project_type})
    config = tomllib.loads(read(result, "prek.toml"))
    repos = {repo["repo"]: repo for repo in config["repos"]}

    assert not (result.project_dir / ".pre-commit-config.yml").exists()
    for url in ["https://github.com/rhysd/actionlint", "https://github.com/gitleaks/gitleaks"]:
        assert len(repos[url]["rev"]) == 40, f"{url} is not pinned by SHA"
    hook_ids = {hook["id"] for repo in config["repos"] for hook in repo["hooks"]}
    assert {"actionlint", "gitleaks", "zizmor", "detect-private-key"} <= hook_ids
    assert ("ruff" in hook_ids) == (project_type == "python")
    assert "pre-commit" not in read(result, "AGENTS.md").replace("pre-commit hook", "")
    assert "pre-commit" not in read(result, "README.md")


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_prek_fixers_run_alone_before_checks_together(copie, project_type):
    config = tomllib.loads(read(copie.copy(extra_answers={"project_type": project_type}), "prek.toml"))
    priorities = {hook["id"]: hook["priority"] for repo in config["repos"] for hook in repo["hooks"]}
    fixers = {"end-of-file-fixer", "ruff-format"} & priorities.keys()

    assert sorted(priorities[fixer] for fixer in fixers) == list(range(len(fixers)))
    assert {priorities[hook] for hook in priorities.keys() - fixers} == {10}


@pytest.mark.parametrize(
    ("project_type", "jobs"),
    [
        ("python", {"prek", "pytest", "secrets"}),
        ("go", {"prek", "go-test", "go-lint", "secrets"}),
        ("generic", {"prek", "secrets"}),
    ],
)
def test_ci_runs_checks_as_parallel_jobs(copie, project_type, jobs):
    ci = yaml.safe_load(read(copie.copy(extra_answers={"project_type": project_type}), ".github/workflows/ci.yml"))

    assert ci["jobs"].keys() == jobs
    assert not any("needs" in job for job in ci["jobs"].values())
    prek_env = ci["jobs"]["prek"]["steps"][-1].get("env", {})
    assert prek_env == ({"SKIP": "pytest"} if project_type == "python" else {})


def test_python_tests_run_in_parallel(copie):
    pyproject = tomllib.loads(read(copie.copy(), "pyproject.toml"))

    assert any(dep.startswith("pytest-xdist") for dep in pyproject["dependency-groups"]["dev"])
    assert pyproject["tool"]["pytest"]["ini_options"]["addopts"].startswith("-n auto ")


def test_prek_skips_beads_only_when_used(copie):
    with_beads = tomllib.loads(read(copie.copy(extra_answers={"use_beads": True}), "prek.toml"))
    without = tomllib.loads(read(copie.copy(), "prek.toml"))

    assert with_beads["exclude"] == "^\\.beads/"
    assert "exclude" not in without


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_ci_scans_full_history_for_secrets(copie, project_type):
    ci = yaml.safe_load(read(copie.copy(extra_answers={"project_type": project_type}), ".github/workflows/ci.yml"))
    steps = ci["jobs"]["secrets"]["steps"]

    assert steps[0]["with"]["fetch-depth"] == 0
    scan = steps[1]["run"]
    assert "ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:" in scan
    assert " git /repo " in scan


@pytest.mark.parametrize(
    "answers",
    [
        {"project_type": "python", "dockerfile": True},
        {"project_type": "go"},
        {"project_type": "generic"},
        {"project_type": "go", **SELF_HOSTED, "image_push": True},
        {"project_type": "python", "frontend": "nextjs", **IMAGE_PUSH},
    ],
)
def test_ci_pins_actions_by_sha(copie, answers):
    paths = sorted((copie.copy(extra_answers=answers).project_dir / ".github/workflows").glob("*.yml"))
    assert paths
    for workflow in paths:
        uses = [line.split("uses:")[1].strip() for line in workflow.read_text().splitlines() if "uses:" in line]
        for ref in uses:
            if not ref.startswith("./"):
                assert re.fullmatch(r"[0-9a-f]{40}", ref.split("@")[1].split()[0]), f"{workflow.name}: {ref}"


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
    assert "go test -race ./..." in read(result, "README.md")
    assert "golangci-lint run" in read(result, "README.md")
    ci = read(result, ".github/workflows/ci.yml")
    assert "go-version-file: go.mod" in ci
    assert "go test -race" in ci
    assert "golangci-lint-action" in ci
    assert "gomod" in read(result, ".github/dependabot.yml")
    assert "/bin/" not in read(copie.copy(extra_answers={"project_type": "generic"}), ".gitignore")


def test_go_starter_code(copie):
    result = copie.copy(extra_answers={"project_type": "go"})

    for path in GO_FILES:
        assert (result.project_dir / path).exists(), path
    assert read(result, "go.mod") == "module github.com/msharp9/default_name\n\ngo 1.27\n"
    assert "package main" in read(result, "main.go")
    assert "// Output: Hello, Gopher!" in read(result, "main_test.go")
    assert result.answers["go_module"] == "github.com/msharp9/default_name"
    for doc in ["README.md", "AGENTS.md"]:
        assert "go mod init" not in read(result, doc)
    assert "go run ." in read(result, "README.md")


@pytest.mark.parametrize(
    ("name", "module"),
    [
        ("My App", "github.com/msharp9/my-app"),
        ("Named @nything-You_Want$", "github.com/msharp9/named--nything-you_want"),
        ("(beta) tool", "github.com/msharp9/beta--tool"),
        ("-app-", "github.com/msharp9/app"),
        ("app.", "github.com/msharp9/app"),
        ("app~1", "github.com/msharp9/app-1"),
        ("!!!", "github.com/msharp9/app"),
        ("名前", "github.com/msharp9/app"),
        ("my.app", "github.com/msharp9/my.app"),
    ],
)
def test_go_module_default_is_a_valid_path(copie, name, module):
    result = copie.copy(extra_answers={"project_type": "go", "name": name})

    assert result.answers["go_module"] == module
    assert read(result, "go.mod").startswith(f"module {module}\n")


def test_go_module_answer_flows_through(copie):
    result = copie.copy(extra_answers={"project_type": "go", "go_module": "example.com/team/tool"})

    assert read(result, "go.mod").startswith("module example.com/team/tool\n")
    assert "go_module: example.com/team/tool" in read(result, ".copier-answers.yml")


@pytest.mark.parametrize(
    ("go_module", "error"),
    [
        ("", "go_module path elements must not be empty"),
        (" ", "go_module must be a module path with no whitespace"),
        ("example.com/my tool", "go_module must be a module path with no whitespace"),
        (" example.com/tool", "go_module must be a module path with no whitespace"),
        ("example.com/tool\n", "go_module must be a module path with no whitespace"),
        ("example.com//tool", "go_module path elements must not be empty"),
        ("example.com/tool/", "go_module path elements must not be empty"),
        ("-tool", "start with '-' or '.'"),
        ("example.com/.tool", "start with '-' or '.'"),
        ("example.com/tool.", "or end with '.'"),
    ],
)
def test_go_module_rejects_invalid_paths(tmp_path, go_module, error):
    with pytest.raises(ValueError, match=re.escape(error)):
        run_copy(
            str(TEMPLATE),
            tmp_path / "project",
            data={"project_type": "go", "go_module": go_module},
            defaults=True,
            vcs_ref="HEAD",
        )


@pytest.mark.parametrize("project_type", ["python", "generic"])
def test_go_starter_code_only_for_go(copie, project_type):
    result = copie.copy(extra_answers={"project_type": project_type})

    assert result.exit_code == 0
    assert "go_module" not in result.answers
    assert "go_module" not in read(result, ".copier-answers.yml")
    for path in GO_FILES:
        assert not (result.project_dir / path).exists(), path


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

    run_copy(str(TEMPLATE), target, data={"project_type": "go"}, defaults=True, vcs_ref="HEAD")

    assert (target / "README.md").read_text() == "mine\n"


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def commit_all(message, cwd):
    git("add", "-A", cwd=cwd)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message, cwd=cwd)


def generated_project(tmp_path, data, v1_copier_yml=None):
    src = tmp_path / "src"
    shutil.copytree(TEMPLATE, src, ignore=shutil.ignore_patterns(".git", ".venv"))
    released = (src / "copier.yml").read_text()
    if v1_copier_yml:
        (src / "copier.yml").write_text(v1_copier_yml(released))
    git("init", "-q", cwd=src)
    commit_all("v1", cwd=src)
    git("tag", "v1.0.0", cwd=src)
    dst = tmp_path / "dst"
    run_copy(str(src), dst, data=data, defaults=True)
    git("init", "-q", cwd=dst)
    commit_all("gen", cwd=dst)
    return src, dst


def release_template_change(src, copier_yml=None):
    agents = src / "template" / "AGENTS.md.jinja"
    agents.write_text(agents.read_text() + "\n- **New convention.**\n")
    if copier_yml:
        (src / "copier.yml").write_text(copier_yml)
    commit_all("v2", cwd=src)
    git("tag", "v2.0.0", cwd=src)


def test_update_delivers_template_changes(tmp_path):
    src, dst = generated_project(tmp_path, {"project_type": "go"})

    release_template_change(src)
    run_update(dst, defaults=True, overwrite=True)

    assert "New convention" in (dst / "AGENTS.md").read_text()


def test_update_turns_on_the_self_hosted_platform(tmp_path):
    _, dst = generated_project(tmp_path, {"dockerfile": True})
    assert "ghcr.io" in (dst / ".github/workflows/image.yml").read_text()

    run_update(dst, data=IMAGE_PUSH, defaults=True, overwrite=True)

    assert RUNNER in (dst / ".github/workflows/ci.yml").read_text()
    assert "ghcr.io" not in (dst / ".github/workflows/image.yml").read_text()
    for path in SELF_HOSTED_FILES + IMAGE_PUSH_FILES:
        assert (dst / path).exists(), path
    assert "Self-hosted platform" not in (dst / "README.md").read_text()


def test_update_takes_over_files_added_by_hand(tmp_path):
    """A project can carry the files before the release that adds them: the same content is no conflict."""
    src, dst = generated_project(tmp_path, {})
    answers = {**SELF_HOSTED, "image_push": True, "image_push_needs": "docs"}
    run_copy(str(src), tmp_path / "preview", data=answers, defaults=True, vcs_ref="HEAD", quiet=True)
    for path in SELF_HOSTED_FILES + IMAGE_PUSH_FILES + [".github/workflows/ci.yml"]:
        (dst / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(tmp_path / "preview" / path, dst / path)
    with (dst / ".github/workflows/ci.yml").open("a") as ci:
        ci.write("\n  docs:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make docs\n")
    commit_all("add the platform by hand", dst)

    run_update(dst, data=answers, defaults=True, overwrite=True)

    changed = subprocess.run(["git", "status", "--porcelain"], cwd=dst, capture_output=True, text=True, check=True)
    assert changed.stdout.split() == ["M", ".copier-answers.yml"]


@pytest.mark.parametrize("message", ["_message_after_copy", "_message_after_update"])
def test_messages_name_the_runner_and_the_variables(message):
    copier_yml = yaml.safe_load((TEMPLATE / "copier.yml").read_text())
    env = Environment(**{key: value for key, value in copier_yml["_envops"].items() if key != "keep_trailing_newline"})
    template = env.from_string(copier_yml[message])
    answers = {"frontend": "none", "auto_update": False, "project_type": "generic", "dockerfile": False}

    off = template.render(**answers, self_hosted=False, image_push=False)
    runners = template.render(**answers, **SELF_HOSTED, image_push=False)
    images = template.render(**answers, **SELF_HOSTED, image_push=True)

    assert "self-hosted" not in off and "gh variable" not in off
    assert "ci-arm64 is" in " ".join(runners.split()) and "gh variable" not in runners
    assert "https://github.com/msharp9/copy-pasta#self-hosted-platform" in runners
    for name in PUSH_VARIABLES:
        assert f"gh variable set {name} --body" in images


def without_update_excludes(copier_yml):
    kept = [line for line in copier_yml.splitlines() if "_copier_operation" not in line and line != "_exclude:"]
    return "\n".join(kept) + "\n"


STARTER_CODE = {
    "go": GO_FILES,
    "python": ["src/main.py", "tests/test_main.py"],
    "fastapi": ["src/api.py", "tests/test_api.py"],
    "frontend": ["frontend/e2e/home.spec.ts", "frontend/lib/site.ts", "frontend/lib/utils.ts"],
    "nextjs": [
        "frontend/app/layout.tsx",
        "frontend/app/page.tsx",
        "frontend/app/page.test.tsx",
        "frontend/app/globals.css",
    ],
    "vite-react": [
        "frontend/index.html",
        "frontend/src/App.tsx",
        "frontend/src/App.test.tsx",
        "frontend/src/main.tsx",
        "frontend/src/globals.css",
    ],
}


@pytest.mark.parametrize(
    ("data", "groups"),
    [
        ({"project_type": "python"}, ["python"]),
        (
            {"project_type": "python", "backend": "fastapi", "frontend": "nextjs"},
            ["python", "fastapi", "frontend", "nextjs"],
        ),
        ({"project_type": "python", "frontend": "vite-react"}, ["python", "frontend", "vite-react"]),
        ({"project_type": "go"}, ["go"]),
    ],
)
def test_update_leaves_starter_code_alone(tmp_path, data, groups):
    released = (TEMPLATE / "copier.yml").read_text()
    src, dst = generated_project(tmp_path, data, v1_copier_yml=without_update_excludes)
    starters = [path for group in groups for path in STARTER_CODE[group]]
    deleted, rewritten = starters[::2], starters[1::2]
    for path in deleted:
        (dst / path).unlink()
    for path in rewritten:
        (dst / path).write_text("mine\n")
    commit_all("replace the starter code", cwd=dst)

    if "frontend" in groups:
        nvmrc = next(src.glob("template/*frontend*/.nvmrc"))
        nvmrc.write_text("99\n")
    if "go" in groups:
        for starter in src.glob("template/*project_type == 'go'*"):
            starter.write_text(starter.read_text() + "\n// changed\n")
    release_template_change(src, copier_yml=released)
    run_update(dst, defaults=True, overwrite=True)

    assert "New convention" in (dst / "AGENTS.md").read_text()
    for path in deleted:
        assert not (dst / path).exists(), path
    for path in rewritten:
        assert (dst / path).read_text() == "mine\n", path
    if "frontend" in groups:
        assert (dst / "frontend" / ".nvmrc").read_text() == "99\n"


@pytest.mark.parametrize("backend", ["none", "fastapi"])
@pytest.mark.parametrize("frontend", ["none", "nextjs", "vite-react"])
def test_backend_and_frontend_combinations(copie, backend, frontend):
    result = copie.copy(extra_answers={"backend": backend, "frontend": frontend})
    has_frontend = frontend != "none"

    assert result.exit_code == 0
    for path in FASTAPI_FILES:
        assert (result.project_dir / path).exists() == (backend == "fastapi"), path
    for path in SHARED_FRONTEND_FILES:
        assert (result.project_dir / path).exists() == has_frontend, path
    for choice, paths in FRONTEND_FILES.items():
        for path in paths:
            assert (result.project_dir / path).exists() == (frontend == choice), path
    assert ("fastapi" in read(result, "pyproject.toml")) == (backend == "fastapi")
    jobs = yaml.safe_load(read(result, ".github/workflows/ci.yml"))["jobs"]
    assert ({"frontend-check", "frontend-test", "frontend-e2e"} <= jobs.keys()) == has_frontend
    assert ('"npm"' in read(result, ".github/dependabot.yml")) == has_frontend
    assert ('"eslint-config-next"' in read(result, ".github/dependabot.yml")) == (frontend == "nextjs")
    assert ('"@vitejs/plugin-react"' in read(result, ".github/dependabot.yml")) == (frontend == "vite-react")
    assert ("/frontend/node_modules/" in read(result, ".gitignore")) == has_frontend
    assert ("fastapi dev src/api.py" in read(result, "README.md")) == (backend == "fastapi")
    assert ("npm run dev" in read(result, "README.md")) == has_frontend
    assert ("npx shadcn add <name>" in read(result, "README.md")) == has_frontend
    assert ("API routes under `/api`" in read(result, "AGENTS.md")) == (
        frontend == "vite-react" and backend == "fastapi"
    )
    assert ("frontend/AGENTS.md" in read(result, "AGENTS.md")) == (frontend == "nextjs")
    assert not (result.project_dir / "frontend" / "package-lock.json").exists()


def test_fastapi_app_title_survives_any_name(copie):
    result = copie.copy(extra_answers={"name": 'My "quoted" <app>', "backend": "fastapi", "frontend": "nextjs"})

    assert result.exit_code == 0
    assert json.loads(read(result, "frontend/lib/site.ts").removeprefix("export const siteName = ").rstrip(";\n")) == (
        'My "quoted" <app>'
    )
    compile(read(result, "src/api.py"), "api.py", "exec")


@pytest.mark.parametrize(("frontend", "app_dir"), [("nextjs", "app"), ("vite-react", "src")])
def test_python_ignores_do_not_hide_frontend_dirs(copie, frontend, app_dir):
    project = copie.copy(extra_answers={"backend": "fastapi", "frontend": frontend}).project_dir
    paths = [f"frontend/{app_dir}/{name}/x" for name in ["build", "dist", "lib", "downloads", "var", "parts", "env"]]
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


def test_vite_react_shares_the_nextjs_tooling(copie):
    nextjs = copie.copy(extra_answers={"frontend": "nextjs"})
    vite = copie.copy(extra_answers={"frontend": "vite-react"})

    for path in [
        "frontend/.prettierrc.json",
        "frontend/lib/utils.ts",
        "frontend/test/setup.ts",
        "frontend/vitest.config.ts",
    ]:
        assert read(vite, path) == read(nextjs, path), path
    assert read(vite, "frontend/src/globals.css") == read(nextjs, "frontend/app/globals.css")
    assert read(vite, ".github/workflows/ci.yml") == read(nextjs, ".github/workflows/ci.yml")
    assert read(vite, "frontend/.nvmrc") == read(nextjs, "frontend/.nvmrc")
    nextjs_scripts = json.loads(read(nextjs, "frontend/package.json"))["scripts"]
    vite_scripts = json.loads(read(vite, "frontend/package.json"))["scripts"]
    for script in ["lint", "typecheck", "format:check", "test", "build", "test:e2e"]:
        assert script in vite_scripts and script in nextjs_scripts


def test_vite_react_files(copie):
    result = copie.copy(extra_answers={"name": 'My "quoted" <app>', "backend": "fastapi", "frontend": "vite-react"})

    components = json.loads(read(result, "frontend/components.json"))
    assert components["rsc"] is False
    assert components["tailwind"]["css"] == "src/globals.css"
    assert "<title>My &#34;quoted&#34; &lt;app&gt;</title>" in read(result, "frontend/index.html")
    assert "npm run preview" in read(result, "frontend/playwright.config.ts")
    assert "dist/" in read(result, "frontend/.prettierignore").splitlines()
    assert ".next/" not in read(result, "frontend/.prettierignore")
    gitignore = read(result, ".gitignore").splitlines()
    assert "/frontend/dist/" in gitignore
    assert "/frontend/.next/" not in gitignore
    assert "serve_frontend(app, FRONTEND_DIST)" in read(result, "src/api.py")
    compile(read(result, "src/api.py"), "api.py", "exec")
    compile(read(result, "tests/test_api.py"), "test_api.py", "exec")


def test_nextjs_keeps_its_own_settings(copie):
    result = copie.copy(extra_answers={"backend": "fastapi", "frontend": "nextjs"})

    components = json.loads(read(result, "frontend/components.json"))
    assert components["rsc"] is True
    assert components["tailwind"]["css"] == "app/globals.css"
    assert "npm run start" in read(result, "frontend/playwright.config.ts")
    assert "/frontend/.next/" in read(result, ".gitignore").splitlines()
    assert "StaticFiles" not in read(result, "src/api.py")


def test_vite_react_without_backend_is_a_static_site(copie):
    result = copie.copy(extra_answers={"frontend": "vite-react"})

    assert result.exit_code == 0
    assert not (result.project_dir / "src" / "api.py").exists()
    assert "static site" in read(result, "README.md")


@pytest.mark.parametrize("project_type", ["go", "generic"])
@pytest.mark.parametrize("answer", [{"backend": "fastapi"}, {"frontend": "nextjs"}, {"frontend": "vite-react"}])
def test_backend_and_frontend_need_python(tmp_path, project_type, answer):
    with pytest.raises(ValueError, match="needs project_type python"):
        run_copy(
            str(TEMPLATE),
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


def test_python_version_is_the_template_s_current_stable(copie):
    result = copie.copy()

    assert "python_version" not in result.answers
    assert read(result, ".python-version") == "3.14\n"
    pyproject = read(result, "pyproject.toml")
    assert 'requires-python = ">=3.14"' in pyproject
    assert 'target-version = "py314"' in pyproject
    assert 'python-version: "3.14"' in read(result, ".github/workflows/ci.yml")


@pytest.mark.parametrize("project_type", ["go", "generic"])
def test_python_version_only_for_python(copie, project_type):
    result = copie.copy(extra_answers={"project_type": project_type})

    assert result.exit_code == 0
    assert "python_version" not in result.answers
    assert not (result.project_dir / ".python-version").exists()
    assert "python-version" not in read(result, ".github/workflows/ci.yml")


@pytest.mark.parametrize(
    "answers",
    [
        {},
        {"name": "my-app", "description": "A hyphenated app"},
        {"name": "x", "description": "It's a thing", "use_beads": True, "auto_update": True},
    ],
)
def test_python_project_passes_its_own_lint(copie, answers):
    result = copie.copy(extra_answers=answers)

    lint = read(result, "pyproject.toml")
    assert 'extend-select = ["I", "UP", "B", "SIM"]' in lint
    for command in (["check"], ["format", "--check"]):
        run = subprocess.run(
            ["uv", "run", "--project", ".", "--only-group", "dev", "ruff", *command, "."],
            check=False,
            cwd=result.project_dir,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert run.returncode == 0, run.stdout + run.stderr


def test_dockerfile_only_when_opted_in(copie):
    default = copie.copy()
    opted_in = copie.copy(extra_answers={"dockerfile": True})

    for path in DOCKER_FILES:
        assert not (default.project_dir / path).exists()
        assert (opted_in.project_dir / path).exists()
    assert os.access(opted_in.project_dir / "scripts/image-src.sh", os.X_OK)
    assert "shellcheck" not in read(default, "prek.toml")
    assert "shellcheck" in read(opted_in, "prek.toml")
    assert "docker" not in read(default, ".github/dependabot.yml")
    assert 'package-ecosystem: "docker"' in read(opted_in, ".github/dependabot.yml")


def test_dockerfile_pins_every_image_by_digest_and_runs_as_non_root(copie):
    dockerfile = read(copie.copy(extra_answers={"dockerfile": True}), "Dockerfile")
    images = [line.split()[1] for line in dockerfile.splitlines() if line.startswith("FROM ")]

    assert len(images) == 3
    for image in images:
        assert re.search(r"@sha256:[0-9a-f]{64}$", image), f"{image} is not pinned by digest"
    assert "uv sync --frozen --no-dev" in dockerfile
    assert "COPY pyproject.toml uv.lock ./" in dockerfile
    assert "\nUSER app\n" in dockerfile
    assert "#" not in dockerfile


@pytest.mark.parametrize("project_type", ["go", "generic"])
def test_dockerfile_question_is_python_only(copie, project_type):
    result = copie.copy(extra_answers={"project_type": project_type, "dockerfile": True})

    assert result.exit_code == 0
    assert "dockerfile" not in result.answers
    for path in DOCKER_FILES:
        assert not (result.project_dir / path).exists()
    assert "docker" not in read(result, ".github/dependabot.yml")


def test_dockerfile_docs_tell_the_user_to_lock(copie):
    result = copie.copy(extra_answers={"dockerfile": True})

    assert "uv lock" in read(result, "README.md")
    assert "uv.lock" not in read(result, ".gitignore")
    assert "uv lock" not in read(copie.copy(), "README.md")


def test_image_workflow_is_documented_in_the_readme_only(copie):
    opted_in = copie.copy(extra_answers={"dockerfile": True})
    default = copie.copy()

    assert "ghcr.io/<owner>/<repo>" in read(opted_in, "README.md")
    assert "ghcr.io" not in read(default, "README.md")
    assert read(opted_in, "AGENTS.md") == read(default, "AGENTS.md")


@pytest.mark.parametrize(
    ("answers", "expected", "absent"),
    [
        ({"project_type": "python"}, "Docstrings are documentation", "TSDoc"),
        (
            {"project_type": "python", "frontend": "nextjs"},
            "document exported components and functions with TSDoc",
            "rustdoc",
        ),
        ({"project_type": "go"}, "Doc comments are documentation", "Sphinx"),
        ({"project_type": "generic"}, "API docs in the language's own format", "Sphinx"),
    ],
)
def test_agents_md_treats_api_docs_as_documentation(copie, answers, expected, absent):
    agents = read(copie.copy(extra_answers=answers), "AGENTS.md")

    assert expected in agents
    assert absent not in agents
    assert "No comments in code" in agents


@pytest.mark.parametrize(
    "answers",
    [
        {"project_type": "python", "backend": "fastapi", "frontend": "vite-react", "dockerfile": True},
        {"project_type": "python", "frontend": "nextjs", "use_beads": True},
        {"project_type": "go"},
        {"project_type": "generic"},
    ],
)
def test_agents_md_holds_only_rules_not_the_readme(copie, answers):
    agents = read(copie.copy(extra_answers=answers), "AGENTS.md")

    assert "```" not in agents
    assert "## Commands" not in agents
    assert len(agents.splitlines()) <= 25


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_agents_md_leaves_coverage_to_ci(copie, project_type):
    assert "coverage" not in read(copie.copy(extra_answers={"project_type": project_type}), "AGENTS.md")


def test_agents_md_says_how_to_run_doctests(copie):
    assert "uv run pytest --doctest-modules src" in read(copie.copy(), "AGENTS.md")


def image_inputs(project):
    script = (project / "scripts/image-src.sh").read_text()
    return re.search(r"^INPUTS=\((.*)\)$", script, re.MULTILINE).group(1).split()


def image_src(project, rev="HEAD"):
    return subprocess.run(
        ["scripts/image-src.sh", rev], cwd=project, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.mark.parametrize("answers", [{}, {"backend": "fastapi", "frontend": "vite-react"}])
def test_image_src_hashes_every_dockerfile_copy(copie, answers):
    result = copie.copy(extra_answers={"dockerfile": True, **answers})
    inputs = image_inputs(result.project_dir)

    copies = [line.split()[1:] for line in read(result, "Dockerfile").splitlines() if line.startswith("COPY ")]
    sources = [src for args in copies if not args[0].startswith("--from=") for src in args[:-1] if src[:2] != "--"]
    assert sources
    for source in sources:
        assert source in inputs, f"the Dockerfile copies {source}, which scripts/image-src.sh doesn't hash"
    assert {"Dockerfile", ".dockerignore", "scripts/image-src.sh"} <= set(inputs)


def test_image_workflow_triggers_on_exactly_the_inputs(copie):
    result = copie.copy(extra_answers={"dockerfile": True})
    triggers = yaml.safe_load(read(result, ".github/workflows/image.yml"))["on"]

    inputs = [
        f"{path}/**" if (result.project_dir / path).is_dir() else path for path in image_inputs(result.project_dir)
    ]
    assert triggers["pull_request"]["paths"] == [*inputs, ".github/workflows/image.yml"]
    assert triggers["push"]["paths"] == triggers["pull_request"]["paths"]


def test_image_workflow_pushes_only_from_main(copie):
    workflow = yaml.safe_load(read(copie.copy(extra_answers={"dockerfile": True}), ".github/workflows/image.yml"))
    jobs = workflow["jobs"]

    assert workflow["permissions"] == {"contents": "read"}
    assert "permissions" not in jobs["build"]
    assert jobs["build"]["if"] == "github.event_name == 'pull_request'"
    assert "docker push" not in str(jobs["build"])
    assert jobs["publish"]["permissions"] == {"contents": "read", "packages": "write"}
    assert jobs["publish"]["if"] == "github.event_name != 'pull_request' && github.ref == 'refs/heads/main'"
    plan = jobs["build"]["steps"][1]["run"]
    assert "HEAD^1" in plan
    assert "::warning::" in plan


def test_image_src_changes_only_with_inputs(copie):
    project = copie.copy(extra_answers={"dockerfile": True}).project_dir
    git("init", "-q", cwd=project)
    commit_all("copy", cwd=project)
    without_lock = image_src(project)
    (project / "uv.lock").write_text("version = 1\n")
    commit_all("lock", cwd=project)
    locked = image_src(project)

    assert re.fullmatch(r"src-[0-9a-f]{12}", locked)
    assert locked != without_lock
    assert image_src(project, "HEAD~1") == without_lock

    (project / "README.md").write_text("changed\n")
    (project / "tests/test_main.py").write_text("changed\n")
    commit_all("docs and tests", cwd=project)
    assert image_src(project) == locked

    (project / "src/main.py").write_text("changed\n")
    assert image_src(project) == locked, "the working tree isn't committed"
    commit_all("src", cwd=project)
    assert image_src(project) != locked

    invalid = subprocess.run(["scripts/image-src.sh", "nope"], check=False, cwd=project, capture_output=True, text=True)
    assert invalid.returncode != 0
    assert invalid.stdout == ""


def test_go_ci_enforces_the_coverage_floor(copie):
    ci = yaml.safe_load(read(copie.copy(extra_answers={"project_type": "go"}), ".github/workflows/ci.yml"))
    test = next(step["run"] for step in ci["jobs"]["go-test"]["steps"] if "go test" in step.get("run", ""))

    assert "-coverprofile=coverage.out" in test
    gate = next(line.strip() for line in test.splitlines() if line.strip().startswith("go tool cover"))
    own_ci = (TEMPLATE / ".github/workflows/ci.yml").read_text()
    assert gate in own_ci, "the template's own go job must run the same coverage gate"
    awk = gate.split("awk ", 1)[1].strip("'")
    for total, passes in [("100.0%", True), ("95.0%", True), ("94.9%", False), ("80.0%", False)]:
        out = subprocess.run(
            ["awk", awk], input=f"total:\t(statements)\t{total}\n", capture_output=True, text=True, check=False
        )
        assert (out.returncode == 0) == passes, total
    assert subprocess.run(["awk", awk], input="", capture_output=True, text=True, check=False).returncode != 0


@pytest.mark.parametrize("frontend", ["nextjs", "vite-react"])
def test_frontend_tests_enforce_the_coverage_floor(copie, frontend):
    result = copie.copy(extra_answers={"frontend": frontend})
    package = json.loads(read(result, "frontend/package.json"))
    config = read(result, "frontend/vitest.config.ts")

    assert package["scripts"]["test"] == "vitest run --coverage"
    assert package["devDependencies"]["@vitest/coverage-v8"] == package["devDependencies"]["vitest"]
    assert "thresholds: { lines: 95, functions: 95, branches: 95, statements: 95 }" in config
    assert 'include: ["**/*.{ts,tsx}"]' in config
    assert '"components/ui/**"' in config
    assert "lib/utils" not in config
    assert (result.project_dir / "frontend/test/utils.test.ts").exists()
    assert 'patterns: ["vitest", "@vitest/*"]' in read(result, ".github/dependabot.yml")
    assert "coverage/" in read(result, "frontend/.prettierignore").splitlines()
    assert "/frontend/coverage/" in read(result, ".gitignore").splitlines()


@pytest.mark.parametrize("frontend", ["none", "nextjs"])
def test_update_message_asks_for_a_fresh_lockfile_only_with_a_frontend(frontend):
    copier_yml = yaml.safe_load((TEMPLATE / "copier.yml").read_text())
    env = Environment(**{key: value for key, value in copier_yml["_envops"].items() if key != "keep_trailing_newline"})

    message = env.from_string(copier_yml["_message_after_update"]).render(frontend=frontend)

    assert ("cd frontend && npm install" in message) == (frontend != "none")


@pytest.mark.parametrize(
    "answers",
    [
        {"project_type": "python"},
        {"project_type": "python", "dockerfile": True},
        {"project_type": "python", "frontend": "nextjs"},
        {"project_type": "go"},
        {"project_type": "generic"},
    ],
)
def test_self_hosted_off_changes_nothing(copie, answers):
    default = copie.copy(extra_answers=answers)
    off = copie.copy(extra_answers={**IMAGE_PUSH, **answers, "self_hosted": False, "image_push": True})

    def contents(result):
        paths = [path for path in result.project_dir.rglob("*") if path.is_file()]
        return {str(path.relative_to(result.project_dir)): path.read_text() for path in paths}

    files = contents(default)
    for text in files.values():
        assert "ci-arm64" not in text and "pick_runner" not in text
    for path in SELF_HOSTED_FILES + IMAGE_PUSH_FILES:
        assert path not in files
    if "dockerfile" in answers:
        assert "docker login ghcr.io" in files[".github/workflows/image.yml"]
    if "dockerfile" in answers or answers["project_type"] != "python":
        same = contents(off)
        for result in (files, same):
            del result[".copier-answers.yml"]
        assert same == files
    assert files[".github/zizmor.yml"] == ZIZMOR_HASH_PIN_ONLY
    for workflow in workflows(default).values():
        assert {job["runs-on"] for job in workflow["jobs"].values()} == {"ubuntu-latest"}


def choosers(workflow):
    return {name: job["with"]["pool"] for name, job in workflow["jobs"].items() if "runner.yml" in job.get("uses", "")}


@pytest.mark.parametrize(
    ("answers", "docker_jobs"),
    [
        ({"project_type": "python"}, {"secrets"}),
        ({"project_type": "python", "frontend": "vite-react"}, {"secrets", "frontend-e2e"}),
        ({"project_type": "go"}, {"secrets"}),
        ({"project_type": "generic"}, {"secrets"}),
    ],
)
def test_self_hosted_jobs_ask_for_a_runner_first(copie, answers, docker_jobs):
    result = copie.copy(extra_answers={**answers, **SELF_HOSTED})
    ci = workflows(result)["ci.yml"]
    default = workflows(copie.copy(extra_answers=answers))["ci.yml"]

    assert choosers(ci) == {"runner": "ci-arm64", "docker_runner": "ci-docker-amd64"}
    jobs = {name: job for name, job in ci["jobs"].items() if name not in choosers(ci)}
    for name, job in jobs.items():
        chooser = "docker_runner" if name in docker_jobs else "runner"
        assert job.pop("needs") == chooser, name
        assert job.pop("runs-on") == f"${{{{ needs.{chooser}.outputs.label }}}}", name
        assert job.pop("timeout-minutes") == 30, name
        assert default["jobs"][name].pop("runs-on") == "ubuntu-latest"
    assert jobs == default["jobs"]
    assert ci["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    for path in SELF_HOSTED_FILES:
        assert (result.project_dir / path).exists(), path
    for path in IMAGE_PUSH_FILES:
        assert not (result.project_dir / path).exists(), path


def test_a_public_repository_never_reaches_the_runners(copie):
    result = workflows(copie.copy(extra_answers=IMAGE_PUSH))

    assert result["runner.yml"]["jobs"]["pick"]["runs-on"] == CHOOSER
    assert result["push-image.yml"]["jobs"]["plan"]["runs-on"] == CHOOSER
    assert result["reruns.yml"]["jobs"]["check"]["if"].startswith("github.event.repository.private && ")
    for name in ("used-up", "bumped"):
        assert result["reruns.yml"]["jobs"][name]["needs"] == "check"


@pytest.mark.parametrize("runner_pools", ["ci-amd64=4", "ci-amd64=4 big-ci-amd64=1 big-ci-amd64-main=1"])
def test_a_pool_without_a_twin_also_takes_pushes_to_main(copie, runner_pools):
    result = copie.copy(extra_answers={**SELF_HOSTED, "runner_pools": runner_pools})

    chooser = "${{ !github.event.repository.private && 'ubuntu-24.04' || 'ci-amd64' }}"
    assert workflows(result)["runner.yml"]["jobs"]["pick"]["runs-on"] == chooser


@pytest.mark.parametrize("answers", [SELF_HOSTED, IMAGE_PUSH])
def test_reruns_watches_every_workflow_that_chooses_a_runner(copie, answers):
    result = workflows(copie.copy(extra_answers=answers))

    callers = [workflow["name"] for workflow in result.values() if choosers(workflow)]
    assert result["reruns.yml"]["on"]["workflow_run"]["workflows"] == sorted(callers)


def test_actionlint_knows_every_pool(copie):
    config = yaml.safe_load(read(copie.copy(extra_answers=SELF_HOSTED), ".github/actionlint.yaml"))

    labels = [pool.split("=")[0] for pool in f"{RUNNER_POOLS} {DOCKER_POOLS}".split()]
    assert config == {"self-hosted-runner": {"labels": labels}}


@pytest.mark.parametrize(
    ("answers", "error"),
    [
        ({"self_hosted": True}, "runner_pools must look like"),
        ({**SELF_HOSTED, "docker_pools": ""}, "docker_pools must look like"),
        ({**SELF_HOSTED, "runner_pools": "ci=4"}, "runner_pools must look like"),
        ({**SELF_HOSTED, "runner_pools": "ci-amd64"}, "runner_pools must look like"),
        ({**SELF_HOSTED, "runner_pools": "ci-amd64=0"}, "runner_pools must look like"),
        ({**SELF_HOSTED, "runner_pools": "ci-amd64=4\n"}, "runner_pools must look like"),
        ({**SELF_HOSTED, "runner_pools": 'ci-amd64=4 "x-amd64=1'}, "runner_pools must look like"),
        ({**SELF_HOSTED, "runner_pools": "ci-amd64=4 ci-arm64-main=2"}, "ci-arm64-main needs ci-arm64 too"),
        ({**SELF_HOSTED, "docker_pools": "ci-amd64=1"}, "ci-amd64 is in runner_pools already"),
        ({**IMAGE_PUSH, "docker_pools": "ci-docker-amd64=1"}, "linux/arm64 needs a pool of its architecture"),
        ({**IMAGE_PUSH, "image_push_needs": "docs, e2e"}, "image_push_needs must be"),
        ({**IMAGE_PUSH, "image_name": "x; evil: y"}, "image_name must be"),
        ({**IMAGE_PUSH, "images": {"name": "api"}}, "images must be a list"),
        ({**IMAGE_PUSH, "images": ["api"]}, "each needs a name"),
        ({**IMAGE_PUSH, "images": [{"context": "web"}]}, "each needs a name"),
        ({**IMAGE_PUSH, "images": [{"name": "Api"}]}, "each needs a name"),
        ({**IMAGE_PUSH, "images": [{"name": "api"}, {"name": "api"}]}, "two have the same name"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "file": "x"}]}, "api has an unknown key file"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "context": "../x"}]}, "api needs a context path inside"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "context": "a/.."}]}, "api needs a context path inside"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "context": "/x"}]}, "api needs a context path inside"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "context": ""}]}, "api needs a context path inside"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "dockerfile": "x; y"}]}, "api needs a dockerfile path inside"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "platforms": "linux/386"}]}, "api needs platforms to be"),
        (
            {**SEVERAL_IMAGES, "docker_pools": "ci-docker-amd64=1", "image_platforms": "linux/amd64"}
            | {"images": [{"name": "api", "platforms": "linux/arm64"}]},
            "api for linux/arm64 needs a pool of its architecture",
        ),
        ({**IMAGE_PUSH, "images": [{"name": "api", "build_args": {"A": "b"}}]}, "api needs build_args to be a list"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "build_args": ["A"]}]}, "each build argument to be NAME=value"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "build_args": ["A=b'c"]}]}, "each build argument to be NAME=value"),
        ({**IMAGE_PUSH, "images": [{"name": "api", "build_args": ["A=b\nc"]}]}, "each build argument to be NAME=value"),
        (
            {**IMAGE_PUSH, "images": [{"name": "api", "build_args": ["A=${{ secrets.A }}"]}]},
            "each build argument to be NAME=value",
        ),
    ],
)
def test_self_hosted_answers_are_checked(tmp_path, answers, error):
    with pytest.raises(ValueError, match=error):
        run_copy(str(TEMPLATE), tmp_path / "dst", data=answers, defaults=True, vcs_ref="HEAD")


@pytest.mark.parametrize(
    "answers", [{"dockerfile": True}, {"project_type": "go"}, {"project_type": "generic"}, {"frontend": "nextjs"}]
)
def test_image_push_waits_for_every_check_on_main(copie, answers):
    ci = workflows(copie.copy(extra_answers={**SELF_HOSTED, "image_push": True, **answers}))["ci.yml"]
    push = ci["jobs"].pop("push-image")

    assert ci["on"]["push"] == {"branches": ["main"]}, "a deploy tool needs an image for every commit"
    assert push == {
        "if": "github.event_name == 'push' && github.ref == 'refs/heads/main'",
        "needs": [name for name in ci["jobs"] if name not in choosers(ci)],
        "permissions": {"actions": "read", "contents": "read", "id-token": "write"},
        "uses": "./.github/workflows/push-image.yml",
    }
    assert ci["permissions"] == {"contents": "read"}
    assert not [name for name, job in ci["jobs"].items() if "id-token" in job.get("permissions", {})]


def test_image_push_also_waits_for_the_projects_own_jobs(copie):
    ci = workflows(copie.copy(extra_answers={**IMAGE_PUSH, "image_push_needs": "docs e2e-tests"}))["ci.yml"]

    assert ci["jobs"]["push-image"]["needs"] == ["prek", "pytest", "secrets", "docs", "e2e-tests"]


def test_image_push_defaults_to_projects_with_the_templates_dockerfile(copie):
    assert copie.copy(extra_answers={**SELF_HOSTED, "dockerfile": True}).answers["image_push"] is True
    assert copie.copy(extra_answers=SELF_HOSTED).answers["image_push"] is False
    without = copie.copy(extra_answers={**SELF_HOSTED, "dockerfile": True, "image_push": False})
    assert "docker login ghcr.io" in read(without, ".github/workflows/image.yml")
    assert not (without.project_dir / ".github/workflows/push-image.yml").exists()


def step(job, name):
    return next(step for step in job["steps"] if step.get("name") == name)


@pytest.mark.parametrize("answers", [IMAGE_PUSH, SEVERAL_IMAGES])
def test_push_image_builds_before_any_token_exists(copie, answers):
    workflow = workflows(copie.copy(extra_answers=answers))["push-image.yml"]
    jobs = workflow["jobs"]

    assert workflow["on"] == {"workflow_call": None}
    assert [step.get("name", "checkout") for step in jobs["build"]["steps"]] == [
        "checkout",
        "Build",
        "Join the tailnet",
        "Log in to the registry",
        "Push",
    ]
    assert jobs["merge"]["steps"][:2] == jobs["build"]["steps"][2:4]
    assert workflow["permissions"] == {"contents": "read"}
    assert {name for name, job in jobs.items() if "id-token" in job["permissions"]} == {"build", "merge"}
    assert "secrets." not in str(workflow)


def test_push_image_takes_its_settings_from_repository_variables(copie):
    text = read(copie.copy(extra_answers=IMAGE_PUSH), ".github/workflows/push-image.yml")

    assert set(re.findall(r"vars\.(\w+)", text)) == set(PUSH_VARIABLES)


@pytest.mark.parametrize(
    ("settings", "error"),
    [
        ({}, None),
        ({"IMAGE_PUSH_REGISTRY": ""}, "IMAGE_PUSH_REGISTRY"),
        ({"TS_IMAGE_PUSH_TAG": "", "TS_IMAGE_PUSH_AUDIENCE": ""}, "TS_IMAGE_PUSH_AUDIENCE TS_IMAGE_PUSH_TAG"),
        ({"IMAGE_PUSH_REGISTRY": "https://registry.example"}, "must be a host name"),
        ({"IMAGE_PUSH_REGISTRY": "registry.example/x"}, "must be a host name"),
    ],
)
def test_push_image_says_which_variable_is_missing(copie, settings, error):
    plan = workflows(copie.copy(extra_answers=IMAGE_PUSH))["push-image.yml"]["jobs"]["plan"]
    script = step(plan, "Check the repository variables")["run"]
    env = {**dict.fromkeys(PUSH_VARIABLES, "x"), "IMAGE_PUSH_REGISTRY": "registry.example:5000", **settings}

    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == (1 if error else 0)
    assert (error or "") in result.stdout


@pytest.mark.parametrize(
    ("platforms", "pools"),
    [
        ("linux/amd64", ["ci-docker-amd64"]),
        ("linux/arm64", ["ci-docker-arm64"]),
        ("linux/amd64,linux/arm64", ["ci-docker-amd64", "ci-docker-arm64"]),
    ],
)
def test_push_image_builds_each_platform_on_its_own_pool(copie, tmp_path, platforms, pools):
    result = copie.copy(extra_answers={**IMAGE_PUSH, "image_platforms": platforms})
    jobs = workflows(result)["push-image.yml"]["jobs"]
    output = tmp_path / "output"
    env = {**os.environ, "PRIVATE": "false", "GITHUB_OUTPUT": str(output)}
    script = step(jobs["plan"], "Pick the runners")["run"]

    subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=result.project_dir, env=env, check=True)

    assert f"builds=$(python3 -I scripts/pick_runner.py {' '.join(pools)})" in script
    assert "merge=$(python3 -I scripts/pick_runner.py ci-docker-amd64)" in script
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    github = {"amd64": "ubuntu-24.04", "arm64": "ubuntu-24.04-arm"}
    arches = [platform.split("/")[1] for platform in platforms.split(",")]
    assert json.loads(values["builds"]) == [{"arch": arch, "runner": github[arch]} for arch in arches]
    assert values["merge"] == "ubuntu-24.04"
    merge = step(jobs["merge"], "Merge the platforms into one tag")["run"]
    assert 'imagetools create -t "$ref" ' + " ".join(f'"$ref-{arch}"' for arch in arches) + "\n" in merge


FAKE_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$CALLS"
case "$*" in
  *create*) touch "$TAGGED" ;;
  *json*) echo '{"digest": "sha256:%s"}' ;;
  *) [ -e "$TAGGED" ] || { echo "$MISSING" >&2; exit 1; } ;;
esac
""" % ("a" * 64)


@pytest.mark.parametrize(
    ("tagged", "missing", "creates", "code"),
    [
        (False, "ERROR: registry.example/owner/default-name:abc: not found", True, 0),
        (True, "", False, 0),
        (False, "ERROR: 503 Service Unavailable", False, 1),
    ],
)
def test_push_image_never_moves_a_commits_tag(copie, tmp_path, tagged, missing, creates, code):
    merge = workflows(copie.copy(extra_answers=IMAGE_PUSH))["push-image.yml"]["jobs"]["merge"]
    docker = tmp_path / "bin/docker"
    docker.parent.mkdir()
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    calls = tmp_path / "calls"
    if tagged:
        (tmp_path / "tagged").touch()
    env = {
        "PATH": f"{docker.parent}:{os.environ['PATH']}",
        "CALLS": str(calls),
        "TAGGED": str(tmp_path / "tagged"),
        "MISSING": missing,
        "REGISTRY": "registry.example",
        "IMAGE": "default-name",
        "GITHUB_REPOSITORY_OWNER": "Owner",
        "GITHUB_SHA": "abc",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    script = step(merge, "Merge the platforms into one tag")["run"]

    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == code, result.stderr
    assert ("imagetools create" in calls.read_text()) == creates
    assert (f"Pin: registry.example/owner/default-name:abc@sha256:{'a' * 64}" in result.stdout) == (code == 0)


def run_push_script(result, job, name, tmp_path, docker, **env):
    fake = tmp_path / "bin/docker"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text(docker)
    fake.chmod(0o755)
    calls = tmp_path / "calls"
    calls.unlink(missing_ok=True)
    env = {
        "PATH": f"{fake.parent}:{os.environ['PATH']}",
        "CALLS": str(calls),
        "REGISTRY": "registry.example",
        "GITHUB_REPOSITORY_OWNER": "Owner",
        "GITHUB_SHA": "abc",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        **env,
    }
    script = step(workflows(result)["push-image.yml"]["jobs"][job], name)["run"]
    done = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script], env=env, capture_output=True, text=True, check=False
    )
    return done, calls.read_text().splitlines()


def test_several_images_build_one_job_each_per_platform(copie, tmp_path):
    result = copie.copy(extra_answers=SEVERAL_IMAGES)
    jobs = workflows(result)["push-image.yml"]["jobs"]
    output = tmp_path / "output"
    env = {**os.environ, "PRIVATE": "false", "GITHUB_OUTPUT": str(output)}
    script = step(jobs["plan"], "Pick the runners")["run"]

    subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=result.project_dir, env=env, check=True)

    assert "pick_runner.py ci-docker-amd64 ci-docker-arm64 ci-docker-amd64)" in script
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert json.loads(values["builds"]) == [
        {"image": "shop-api", "arch": "amd64", "runner": "ubuntu-24.04"},
        {"image": "shop-api", "arch": "arm64", "runner": "ubuntu-24.04-arm"},
        {"image": "shop-web", "arch": "amd64", "runner": "ubuntu-24.04"},
    ]
    assert jobs["build"]["name"] == "${{ matrix.build.image }} (linux/${{ matrix.build.arch }})"
    assert jobs["build"]["env"]["IMAGE"] == "${{ matrix.build.image }}"
    assert set(jobs) == {"plan", "build", "merge"}
    assert jobs["merge"]["needs"] == ["plan", "build"], "no commit tag before every build has passed"


@pytest.mark.parametrize(
    ("image", "options"),
    [
        ("shop-api", ["--file", "Dockerfile", "."]),
        (
            "shop-web",
            ["--file", "docker/web.Dockerfile", "--build-arg", "API_URL=/api"]
            + ["--build-arg", 'TITLE=The $HOME "shop" `x`', "--build-arg", "EMPTY=", "web"],
        ),
    ],
)
def test_several_images_build_from_their_own_inputs(copie, tmp_path, image, options):
    docker = '#!/usr/bin/env bash\nprintf \'%s\\n\' "$@" >> "$CALLS"\n'

    result, calls = run_push_script(
        copie.copy(extra_answers=SEVERAL_IMAGES), "build", "Build", tmp_path, docker, IMAGE=image, ARCH="arm64"
    )

    assert result.returncode == 0, result.stderr
    assert calls == ["build", "--platform", "linux/arm64", "--tag", f"{image}:abc-arm64", *options]


def test_an_image_s_dockerfile_is_in_its_context_by_default(copie):
    images = [{"name": "api"}, {"name": "esac", "context": "apps/web"}]
    result = copie.copy(extra_answers={**SEVERAL_IMAGES, "images": images})
    text = read(result, ".github/workflows/push-image.yml")

    assert "options=(--file Dockerfile)" in text and "options=(--file apps/web/Dockerfile)" in text
    script = step(workflows(result)["push-image.yml"]["jobs"]["build"], "Build")["run"]
    subprocess.run(["bash", "-n", "-c", script], check=True)


FAKE_REGISTRY = """#!/usr/bin/env bash
echo "$*" >> "$CALLS"
for last; do :; done
case "$*" in
  *create*) touch "$TAGS/$(basename "$5")" ;;
  *json*) echo '{"digest": "sha256:%s"}' ;;
  *$BROKEN*) echo "ERROR: 503 Service Unavailable" >&2; exit 1 ;;
  *) [ -e "$TAGS/$(basename "$last")" ] || { echo "ERROR: $last: not found" >&2; exit 1; } ;;
esac
""" % ("a" * 64)


@pytest.mark.parametrize(
    ("tagged", "broken", "created", "code"),
    [
        ([], "none", ["shop-api", "shop-web"], 0),
        (["shop-api"], "none", ["shop-web"], 0),
        (["shop-api", "shop-web"], "none", [], 0),
        ([], "shop-web", ["shop-api"], 1),
    ],
)
def test_several_images_never_move_a_commits_tag(copie, tmp_path, tagged, broken, created, code):
    tags = tmp_path / "tags"
    tags.mkdir()
    for image in tagged:
        (tags / f"{image}:abc").touch()

    result, calls = run_push_script(
        copie.copy(extra_answers=SEVERAL_IMAGES),
        "merge",
        "Merge the platforms into one tag per image",
        tmp_path,
        FAKE_REGISTRY,
        TAGS=str(tags),
        BROKEN=broken,
    )

    sources = {"shop-api": ["amd64", "arm64"], "shop-web": ["amd64"]}
    refs = {image: f"registry.example/owner/{image}:abc" for image in sources}
    assert result.returncode == code, result.stderr
    assert [call for call in calls if " create " in call] == [
        " ".join(["buildx imagetools create -t", refs[image], *(f"{refs[image]}-{arch}" for arch in sources[image])])
        for image in created
    ]
    for image, ref in refs.items():
        assert (f"Pin: {ref}@sha256:{'a' * 64}" in result.stdout) == (image != broken)


def test_image_workflow_only_builds_pull_requests_when_push_image_publishes(copie):
    build = workflows(copie.copy(extra_answers=IMAGE_PUSH))["image.yml"]
    ghcr = workflows(copie.copy(extra_answers={"dockerfile": True}))["image.yml"]

    assert set(build["jobs"]) == {"docker_runner", "build"}
    assert build["on"] == {"pull_request": ghcr["on"]["pull_request"]}
    assert build["jobs"]["build"]["steps"] == ghcr["jobs"]["build"]["steps"]


@pytest.mark.parametrize(
    ("name", "image"),
    [
        ("My App", "my-app"),
        ("Named @nything-You_Want$", "named-nything-you-want"),
        ("my.app", "my-app"),
        ("!!!", "app"),
        ("123", "123"),
        ("True", "true"),
    ],
)
def test_the_image_is_named_after_the_project(copie, name, image):
    result = copie.copy(extra_answers={**IMAGE_PUSH, "name": name})

    assert workflows(result)["push-image.yml"]["env"]["IMAGE"] == image
    assert yaml.safe_load(read(result, "deploy/doorstep-app.yaml"))["apps"][0]["name"] == image
    assert "image_name" not in result.answers


@pytest.mark.parametrize("answers", [{"dockerfile": True}, {"frontend": "nextjs"}, {"project_type": "go"}])
def test_doorstep_stub_requires_every_check_and_the_image(copie, answers):
    result = copie.copy(
        extra_answers={**IMAGE_PUSH, "dockerfile": False, "image_push": True, "name": "My App", **answers}
    )
    ci, push = (workflows(result)[name] for name in ("ci.yml", "push-image.yml"))

    [app] = yaml.safe_load(read(result, "deploy/doorstep-app.yaml"))["apps"]
    checks = app["source"].pop("required_checks")
    build = push["jobs"]["build"]["name"].replace("${{ matrix.build.arch }}", "{}")
    assert checks == ci["jobs"]["push-image"]["needs"] + [
        f"push-image / {build.format('amd64')}",
        f"push-image / {build.format('arm64')}",
        "push-image / merge",
    ]
    assert app == {
        "name": "my-app",
        "source": {"repo": "OWNER/my-app"},
        "image": {"repository": "REGISTRY/OWNER/my-app"},
        "gitops": {"repo": "OWNER/GITOPS_REPOSITORY", "path": "PATH/TO/my-app"},
        "pin": {"kustomize": {"image": "REGISTRY/OWNER/my-app"}},
    }


def test_doorstep_stub_lists_several_images_and_all_their_checks(copie):
    result = copie.copy(extra_answers={**SEVERAL_IMAGES, "name": "shop"})

    [app] = yaml.safe_load(read(result, "deploy/doorstep-app.yaml"))["apps"]
    assert app == {
        "name": "shop",
        "source": {
            "repo": "OWNER/shop",
            "required_checks": [
                *("prek", "pytest", "secrets"),
                "push-image / shop-api (linux/amd64)",
                "push-image / shop-api (linux/arm64)",
                "push-image / shop-web (linux/amd64)",
                "push-image / merge",
            ],
        },
        "images": [{"repository": "REGISTRY/OWNER/shop-api"}, {"repository": "REGISTRY/OWNER/shop-web"}],
        "gitops": {"repo": "OWNER/GITOPS_REPOSITORY", "path": "PATH/TO/shop"},
    }
    readme = read(result, "README.md")
    assert "- `shop-api`\n- `shop-web`\n" in readme


def test_doorstep_stub_describes_a_list_of_one_as_one_image(copie):
    result = copie.copy(extra_answers={**SEVERAL_IMAGES, "images": [{"name": "api", "context": "server"}]})

    [app] = yaml.safe_load(read(result, "deploy/doorstep-app.yaml"))["apps"]
    assert app["image"] == {"repository": "REGISTRY/OWNER/api"}
    assert app["pin"] == {"kustomize": {"image": "REGISTRY/OWNER/api"}}


def test_an_update_keeps_the_images(tmp_path):
    src, dst = generated_project(tmp_path, SEVERAL_IMAGES)
    before = (dst / ".github/workflows/push-image.yml").read_text()

    release_template_change(src)
    run_update(dst, defaults=True, overwrite=True)

    assert (dst / ".github/workflows/push-image.yml").read_text() == before
    assert yaml.safe_load((dst / ".copier-answers.yml").read_text())["images"] == IMAGES


def test_readmes_explain_the_platform_only_when_it_is_on(copie):
    runners = " ".join(read(copie.copy(extra_answers=SELF_HOSTED), "README.md").split())
    images = " ".join(read(copie.copy(extra_answers=IMAGE_PUSH), "README.md").split())

    assert "Self-hosted platform" not in read(copie.copy(), "README.md")
    assert "Self-hosted platform" in runners and "IMAGE_PUSH_REGISTRY" not in runners
    own = " ".join((TEMPLATE / "README.md").read_text().split())
    for name in PUSH_VARIABLES:
        assert f"`{name}`" in images and f"`{name}`" in own, name


@pytest.fixture
def pick_runner(copie):
    path = copie.copy(extra_answers=SELF_HOSTED).project_dir / "scripts/pick_runner.py"
    spec = importlib.util.spec_from_file_location("pick_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeGitHub:
    def __init__(self, responses):
        self.responses = responses
        self.paths = []

    def get(self, path):
        self.paths.append(path)
        response = next(value for prefix, value in self.responses.items() if path.startswith(prefix))
        if isinstance(response, Exception):
            raise response
        return response


@pytest.mark.parametrize(
    ("pools", "main", "used_up", "load", "runners"),
    [
        (["ci-docker-amd64"] * 2, False, False, {}, ["ci-docker-amd64", "ubuntu-24.04"]),
        (["ci-arm64"] * 2, False, False, {"ci-arm64": 2}, ["ci-arm64", "ubuntu-24.04-arm"]),
        (["ci-docker-amd64"], True, False, {"ci-docker-amd64": 1}, ["ci-docker-amd64-main"]),
        (["ci-amd64"], True, False, {}, ["ci-amd64"]),
        (["ci-arm64"], False, True, {"ci-arm64": 50}, ["ci-arm64"]),
    ],
)
def test_jobs_fill_a_pool_then_overflow_to_github(pick_runner, pools, main, used_up, load, runners):
    assert pick_runner.pick(pools, main, used_up, Counter(load)) == runners


@pytest.mark.parametrize("pool", ["other", "ci-arm64-main", "ubuntu-24.04"])
def test_unknown_pools_are_refused(pick_runner, pool):
    with pytest.raises(SystemExit):
        pick_runner.pick([pool], False, False, Counter())


@pytest.mark.parametrize(
    ("reruns", "previous", "attempt", "used_up"),
    [
        ([{"name": "minutes used up", "conclusion": "failure"}], [], 1, True),
        ([{"name": "check", "conclusion": "failure"}], [], 1, False),
        ([], [{"conclusion": "failure", "runner_name": "", "steps": []}], 2, True),
        ([], [{"conclusion": "failure", "runner_name": "r", "steps": [{}]}], 2, False),
    ],
)
def test_a_refused_job_means_the_minutes_are_used_up(pick_runner, reruns, previous, attempt, used_up):
    github = FakeGitHub(
        {
            "actions/workflows/reruns.yml/runs": {"workflow_runs": [{"id": 3}]},
            "actions/runs/3/jobs": {"jobs": reruns},
            "actions/runs/7/attempts/1/jobs": {"jobs": previous},
        }
    )

    assert pick_runner.minutes_used_up(github, "7", attempt, datetime.date(2030, 5, 9)) is used_up
    assert "created=%3E%3D2030-05-01" in github.paths[0]


def test_busy_counts_other_runs_active_jobs_but_not_their_choosers(pick_runner):
    def job(status, label, name="job"):
        return {"status": status, "labels": [label], "name": name}

    github = FakeGitHub(
        {
            "actions/runs?status=queued": {"workflow_runs": [{"id": 1}]},
            "actions/runs?status=in_progress": {"workflow_runs": [{"id": 2}, {"id": 7}]},
            "actions/runs?status=waiting": {"workflow_runs": [{"id": 1}]},
            "actions/runs/1/jobs": {"jobs": [job("queued", "team-ci-docker-amd64")]},
            "actions/runs/2/jobs": {
                "jobs": [
                    job("in_progress", "ci-docker-amd64"),
                    job("completed", "ci-arm64"),
                    job("in_progress", "ci-arm64-main", "runner / choose runner"),
                ]
            },
        }
    )

    assert pick_runner.busy(github, "7") == Counter({"ci-docker-amd64": 2})


@pytest.mark.parametrize(
    ("private", "label"), [("true", "ci-arm64"), ("false", "ubuntu-24.04-arm"), ("", "ubuntu-24.04-arm")]
)
def test_an_api_failure_keeps_a_private_repository_on_its_pool(pick_runner, monkeypatch, capsys, private, label):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("PRIVATE", private)

    def fail(self, path):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(pick_runner.GitHub, "get", fail)

    assert pick_runner.main(["pick_runner.py", "ci-arm64"]) == 0
    assert capsys.readouterr().out.split() == [label]


def test_pick_runner_finds_its_jobs_by_name(copie, pick_runner):
    result = workflows(copie.copy(extra_answers=SELF_HOSTED))

    assert result["reruns.yml"]["jobs"]["used-up"]["name"] == pick_runner.MARK_JOB
    assert f"runner / {result['runner.yml']['jobs']['pick']['name']}".endswith(pick_runner.CHOOSER_SUFFIX)
