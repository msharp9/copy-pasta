import json
import os
import re
import shutil
import subprocess
import tomllib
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
PUSH_WORKFLOW = "example-owner/example-workflows/.github/workflows/push-image.yml@main"
SHARED_IMAGE_PUSH = {"self_hosted": True, "dockerfile": True, "image_push_workflow": PUSH_WORKFLOW}
RUNNER = "${{ vars.CI_RUNNER || 'ubuntu-latest' }}"
DOCKER_RUNNER = "${{ vars.CI_RUNNER_DOCKER || 'ubuntu-latest' }}"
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
    ("answers", "unpinned"),
    [
        ({"project_type": "python", "dockerfile": True}, []),
        ({"project_type": "go"}, []),
        ({"project_type": "generic"}, []),
        ({"project_type": "go", "self_hosted": True}, []),
        ({"project_type": "python", "frontend": "nextjs", **SHARED_IMAGE_PUSH}, [PUSH_WORKFLOW]),
    ],
)
def test_ci_pins_actions_by_sha(copie, answers, unpinned):
    paths = sorted((copie.copy(extra_answers=answers).project_dir / ".github/workflows").glob("*.yml"))
    assert paths
    not_by_sha = []
    for workflow in paths:
        text = workflow.read_text()
        uses = [line.split("uses:")[1].strip() for line in text.splitlines() if "uses:" in line]
        assert uses, workflow.name
        not_by_sha += [ref for ref in uses if not re.fullmatch(r"[0-9a-f]{40}", ref.split("@")[1].split()[0])]

    assert not_by_sha == unpinned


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

    run_update(dst, data=SHARED_IMAGE_PUSH, defaults=True, overwrite=True)

    assert RUNNER in (dst / ".github/workflows/ci.yml").read_text()
    image = (dst / ".github/workflows/image.yml").read_text()
    assert f"uses: {PUSH_WORKFLOW}\n" in image
    assert "ghcr.io" not in image
    assert "ref-pin" in (dst / ".github/zizmor.yml").read_text()
    assert (dst / "deploy/doorstep-app.yaml").exists()
    assert "Self-hosted platform" not in (dst / "README.md").read_text()


def test_update_message_repeats_the_self_hosted_warnings_the_existing_readme_lacks():
    copier_yml = yaml.safe_load((TEMPLATE / "copier.yml").read_text())
    env = Environment(**{key: value for key, value in copier_yml["_envops"].items() if key != "keep_trailing_newline"})
    template = env.from_string(copier_yml["_message_after_update"])
    fork_warning = "pull requests from forks would then run on your runners"
    ref_warning = "Whoever can change main in example-owner/example-workflows can publish images under your name"

    off = template.render(frontend="none", self_hosted=False, shared_image_push=False)
    runners = template.render(frontend="none", self_hosted=True, shared_image_push=False)
    images = template.render(
        frontend="none", self_hosted=True, shared_image_push=True, image_push_workflow=PUSH_WORKFLOW
    )

    assert "CI_RUNNER" not in off and fork_warning not in off
    assert "gh variable set CI_RUNNER --body" in runners
    assert "gh variable set CI_RUNNER_DOCKER --body" in runners
    assert fork_warning in runners and ref_warning not in runners
    assert "https://github.com/msharp9/copy-pasta#self-hosted-platform" in runners
    assert fork_warning in images and ref_warning in images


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
    off = copie.copy(extra_answers={**answers, "self_hosted": False, "image_push_workflow": PUSH_WORKFLOW})

    for result in (default, off):
        files = [path for path in result.project_dir.rglob("*") if path.is_file()]
        for path in files:
            if path.name != ".copier-answers.yml":
                assert "CI_RUNNER" not in path.read_text(), path
                assert PUSH_WORKFLOW not in path.read_text(), path
        assert result.answers["self_hosted"] is False
        assert "image_push_workflow" not in result.answers
        assert not (result.project_dir / "deploy").exists()
        assert read(result, ".github/zizmor.yml") == ZIZMOR_HASH_PIN_ONLY
        for workflow in workflows(result).values():
            assert {job["runs-on"] for job in workflow["jobs"].values()} == {"ubuntu-latest"}
    if answers.get("dockerfile"):
        assert "docker login ghcr.io" in read(default, ".github/workflows/image.yml")
    for path in [".github/workflows/ci.yml", ".github/workflows/image.yml", "README.md", "AGENTS.md", "prek.toml"]:
        if (default.project_dir / path).exists():
            assert read(off, path) == read(default, path), path


@pytest.mark.parametrize(
    ("answers", "docker_jobs"),
    [
        ({"project_type": "python"}, {"secrets"}),
        ({"project_type": "python", "frontend": "vite-react"}, {"secrets", "frontend-e2e"}),
        ({"project_type": "go"}, {"secrets"}),
        ({"project_type": "generic"}, {"secrets"}),
    ],
)
def test_self_hosted_runs_each_job_on_a_repository_variable(copie, answers, docker_jobs):
    result = copie.copy(extra_answers={**answers, "self_hosted": True})
    default = copie.copy(extra_answers=answers)
    ci = read(result, ".github/workflows/ci.yml")

    jobs = yaml.safe_load(ci)["jobs"]
    assert {name: job["runs-on"] for name, job in jobs.items()} == {
        name: DOCKER_RUNNER if name in docker_jobs else RUNNER for name in jobs
    }
    assert ci.replace(DOCKER_RUNNER, "ubuntu-latest").replace(RUNNER, "ubuntu-latest") == read(
        default, ".github/workflows/ci.yml"
    )
    assert read(result, ".github/zizmor.yml") == ZIZMOR_HASH_PIN_ONLY
    assert not (result.project_dir / "deploy").exists()
    assert read(result, "AGENTS.md") == read(default, "AGENTS.md")


@pytest.mark.parametrize("project_type", ["python", "go", "generic"])
def test_self_hosted_readme_says_when_runs_leave_github_runners(copie, project_type):
    readme = " ".join(
        read(copie.copy(extra_answers={"project_type": project_type, "self_hosted": True}), "README.md").split()
    )

    for command in ["gh variable set CI_RUNNER ", "gh variable set CI_RUNNER_DOCKER ", "gh variable delete CI_RUNNER"]:
        assert command in readme
    assert "The fallback applies only while the variable is unset." in readme
    assert "On a public repository, a pull request from a fork runs its code on your runners." in readme
    assert "Image publishing" not in readme
    assert "doorstep" not in readme


def test_shared_image_push_calls_only_the_shared_workflow(copie):
    result = copie.copy(extra_answers=SHARED_IMAGE_PUSH)
    workflow = workflows(result)["image.yml"]
    publish = workflow["jobs"]["publish"]

    assert workflow["permissions"] == {"contents": "read"}
    assert publish == {
        "name": "Publish",
        "if": "github.event_name == 'push' && github.ref == 'refs/heads/main'",
        "permissions": {"contents": "read", "id-token": "write"},
        "uses": PUSH_WORKFLOW,
        "with": {
            "image": "default-name",
            "context": ".",
            "dockerfile": "Dockerfile",
            "platforms": "linux/amd64,linux/arm64",
        },
    }
    text = read(result, ".github/workflows/image.yml")
    for absent in ["docker login", "docker push", "packages", "secrets", "ghcr.io", "workflow_dispatch"]:
        assert absent not in text, absent
    for path in DOCKER_FILES:
        assert (result.project_dir / path).exists(), path


def test_shared_image_push_builds_pull_requests_like_the_ghcr_workflow(copie):
    shared = copie.copy(extra_answers=SHARED_IMAGE_PUSH)
    ghcr = copie.copy(extra_answers={"dockerfile": True})
    workflow, ghcr_workflow = (workflows(result)["image.yml"] for result in (shared, ghcr))

    build = workflow["jobs"]["build"]
    assert build.pop("runs-on") == DOCKER_RUNNER
    assert ghcr_workflow["jobs"]["build"].pop("runs-on") == "ubuntu-latest"
    assert build == ghcr_workflow["jobs"]["build"]
    assert "permissions" not in build
    assert workflow["on"]["pull_request"] == ghcr_workflow["on"]["pull_request"]
    assert workflow["on"]["push"] == {"branches": ["main"]}
    assert workflow["concurrency"]["group"] == "image-${{ github.event.pull_request.number || github.sha }}"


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
def test_shared_image_push_names_the_image_after_the_project(copie, name, image):
    result = copie.copy(extra_answers={**SHARED_IMAGE_PUSH, "name": name})

    assert workflows(result)["image.yml"]["jobs"]["publish"]["with"]["image"] == image
    assert yaml.safe_load(read(result, "deploy/doorstep-app.yaml"))["apps"][0]["name"] == image
    assert "image_name" not in result.answers


def test_shared_image_push_allows_a_ref_for_the_one_repository(copie):
    result = copie.copy(extra_answers=SHARED_IMAGE_PUSH)

    policies = yaml.safe_load(read(result, ".github/zizmor.yml"))["rules"]["unpinned-uses"]["config"]["policies"]
    assert policies == {"*": "hash-pin", "example-owner/example-workflows/*": "ref-pin"}
    readme = " ".join(read(result, "README.md").split())
    assert f"`{PUSH_WORKFLOW}`" in readme
    assert "Whoever can change `main` in that repository can publish images under your name, so protect it" in readme
    assert "ghcr.io" not in readme
    assert read(result, "AGENTS.md") == read(copie.copy(), "AGENTS.md")


@pytest.mark.parametrize(
    ("frontend", "checks"),
    [
        ("none", ["prek", "pytest", "secrets"]),
        ("nextjs", ["prek", "pytest", "secrets", "frontend-check", "frontend-test", "frontend-e2e"]),
    ],
)
def test_doorstep_stub_is_one_app_with_placeholders(copie, frontend, checks):
    result = copie.copy(extra_answers={**SHARED_IMAGE_PUSH, "name": "My App", "frontend": frontend})

    config = yaml.safe_load(read(result, "deploy/doorstep-app.yaml"))
    assert config == {
        "apps": [
            {
                "name": "my-app",
                "source": {"repo": "OWNER/my-app", "required_checks": checks},
                "image": {"repository": "REGISTRY/my-app"},
                "gitops": {"repo": "OWNER/GITOPS_REPOSITORY", "path": "PATH/TO/my-app"},
                "pin": {"kustomize": {"image": "REGISTRY/my-app"}},
            }
        ]
    }
    assert checks == list(workflows(result)["ci.yml"]["jobs"])
    assert "deploy/doorstep-app.yaml" in read(result, "README.md")


@pytest.mark.parametrize(
    "image_push_workflow",
    [
        "",
        "example-owner/example-workflows/.github/workflows/push-image.yml",
        "example-owner/example-workflows/.github/workflows/push-image.yml@",
        "example-owner/example-workflows@main",
        "example-owner/example-workflows/push-image.yml@main",
        "example-owner/.github/workflows/push-image.yml@main",
        "./.github/workflows/push-image.yml",
        f"{PUSH_WORKFLOW}\n",
        f"{PUSH_WORKFLOW} # comment",
        f'{PUSH_WORKFLOW}"',
        "example-owner/*/.github/workflows/push-image.yml@main",
    ],
)
def test_image_push_workflow_rejects_anything_but_a_reusable_workflow_ref(tmp_path, image_push_workflow):
    with pytest.raises(ValueError, match="image_push_workflow must look like"):
        run_copy(
            str(TEMPLATE),
            tmp_path / "project",
            data={**SHARED_IMAGE_PUSH, "image_push_workflow": image_push_workflow},
            defaults=True,
            vcs_ref="HEAD",
        )


def test_image_push_workflow_is_required_with_a_dockerfile(tmp_path):
    with pytest.raises(ValueError, match="image_push_workflow must look like"):
        run_copy(
            str(TEMPLATE),
            tmp_path / "project",
            data={"self_hosted": True, "dockerfile": True},
            defaults=True,
            vcs_ref="HEAD",
        )


@pytest.mark.parametrize(
    "answers", [{"project_type": "go"}, {"project_type": "generic"}, {"project_type": "python", "dockerfile": False}]
)
def test_image_push_only_for_python_with_a_dockerfile(copie, answers):
    result = copie.copy(extra_answers={**SHARED_IMAGE_PUSH, **answers, "image_push_workflow": "not a workflow"})

    assert result.exit_code == 0
    assert result.answers["self_hosted"] is True
    assert "image_push_workflow" not in read(result, ".copier-answers.yml")
    assert "shared_image_push" not in read(result, ".copier-answers.yml")
    assert not (result.project_dir / "deploy").exists()
    assert not (result.project_dir / ".github/workflows/image.yml").exists()
    assert read(result, ".github/zizmor.yml") == ZIZMOR_HASH_PIN_ONLY


@pytest.mark.parametrize(
    ("answers", "error"),
    [
        ({"project_type": "go", "self_hosted": True, "shared_image_push": True}, "shared_image_push is derived"),
        ({**SHARED_IMAGE_PUSH, "shared_image_push": False}, "shared_image_push is derived"),
        ({**SHARED_IMAGE_PUSH, "image_name": "x; evil: y"}, "image_name must be"),
        ({**SHARED_IMAGE_PUSH, "image_name": 'x"'}, "image_name must be"),
    ],
)
def test_derived_answers_cannot_be_forced(tmp_path, answers, error):
    with pytest.raises(ValueError, match=error):
        run_copy(str(TEMPLATE), tmp_path / "dst", data=answers, defaults=True, vcs_ref="HEAD")


def test_copy_message_warns_about_fork_pull_requests_only_when_self_hosted():
    copier_yml = yaml.safe_load((TEMPLATE / "copier.yml").read_text())
    env = Environment(**{key: value for key, value in copier_yml["_envops"].items() if key != "keep_trailing_newline"})
    template = env.from_string(copier_yml["_message_after_copy"])
    answers = {"frontend": "none", "auto_update": False, "project_type": "generic", "dockerfile": False}

    message = template.render(**answers, self_hosted=True)
    assert "gh variable set CI_RUNNER --body" in message
    assert "pull requests from forks would then run on your runners" in message
    assert "can publish images" not in message
    assert template.render(**answers, self_hosted=False).strip() == ""
