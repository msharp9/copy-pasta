# Copy Pasta

Project template using copier as the engine. Pick a project type when you copy it:

- `python`: uv, ruff, pytest (parallel, with pytest-xdist) with a 95% coverage floor. Two optional add-ons:
  - `backend: fastapi`: a FastAPI app in `src/api.py` with a tested `/health` route.
  - `frontend: nextjs`: a Next.js app in `frontend/` (React, Tailwind, shadcn/ui, ESLint, Prettier,
    Vitest with a 95% coverage floor, Playwright, npm) with its own CI jobs, Dependabot entry and Node version in `.nvmrc`. No lockfile is shipped, like
    `uv.lock`: run `npm install` in `frontend/` and commit `package-lock.json` before the first push.
  - `frontend: vite-react`: a Vite React SPA in `frontend/` with the same tooling, CI jobs, Dependabot
    entry and `.nvmrc`. With `backend: fastapi` the FastAPI app serves the built `frontend/dist` at `/`
    and the dev server proxies `/api` and `/health` to it; without a backend the build is a static site.
- `go`: a module (`go.mod` named by the `go_module` answer, default `github.com/msharp9/<name>`) with a
  tested `main.go`, Go-aware `.gitignore`, `go test -race` with a 95% coverage floor and golangci-lint in
  CI, gomod Dependabot.
- `generic`: no language scaffold.

Every project gets an `AGENTS.md` with shared agent conventions, SHA-pinned CI, zizmor, Dependabot and
the same git hooks locally and in CI. CI runs the hooks and each test suite as separate jobs, in
parallel, and prek runs its read-only hooks concurrently. Run `uvx copier update` to pull in later changes.


## Usage

### Setup

This project uses `uv` for dependency management.

**Install `uv`**:
Follow the instructions at [docs.astral.sh/uv](https://docs.astral.sh/uv/getting-started/installation/).
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Create a new repo

To create a new repo:

Navigate to the directory you keep your projects in (e.g. `~/repos/`) then run the following command. 
```bash
uvx copier copy https://github.com/msharp9/copy-pasta.git $REPO_NAME
```
Update `$REPO_NAME`. Follow the prompts, answering questions to be used when filling out the template

### Migrate to Copy Pasta

Navigate to a current python project and run:
```bash
uvx copier copy https://github.com/msharp9/copy-pasta.git .
```
You will be prompted to ignore or replace any conflicting files; resolve them on this first copy.
`README.md` is project-owned: it is written once and never touched again, including by `copier update`.
Everything else keeps receiving template updates.

### Update your project

To update your project to get the latest updates from this template:

```bash
uvx copier update
```

Starter code and its tests are generated once: `src/main.py` and `tests/test_main.py`, the FastAPI
`src/api.py` and `tests/test_api.py`, the frontend's pages, components, `lib/` helpers and e2e test, and
a Go project's `go.mod`, `main.go` and `main_test.go`. `copier update` never touches them, so replace or
delete them freely; `go.mod` is yours once you add dependencies. Configuration such as
`pyproject.toml`, `package.json` and the lint, test and build configs keeps updating. `copier recopy`
regenerates the whole project, starter code included.

Starter code only arrives with the first copy. If you turn on `backend` or `frontend` later with
`copier update --data`, the config and CI arrive but the starter code doesn't, so the new CI job fails
until you write that code. Copy it from a fresh `uvx copier copy` into a scratch folder.

Answer yes to `auto_update` and the project gets a `renovate.json` that enables only Renovate's
[copier manager](https://docs.renovatebot.com/modules/manager/copier/): when this template has a new
release, the [Renovate GitHub App](https://github.com/apps/renovate) runs `copier update` and opens a
PR. Install the App once with access to all your repositories and there is no per-repo setup. It's off
by default, for projects that should manage their own updates.

- Copy from the full URL as shown above. Renovate doesn't understand copier's `gh:` shorthand
  ([renovate#39938](https://github.com/renovatebot/renovate/issues/39938)), and the answers file keeps
  whatever URL you copied from.
- Renovate only tracks a project whose `_commit` is a release tag, as a normal copy or update gives you,
  not a dev-branch copy like `v0.2.0-5-gabc1234`. Changes reach projects once they're released.
- To opt in an older project, set `_src_path` in `.copier-answers.yml` to the full URL, then run
  `uvx copier update --data auto_update=true`.

### Docker

For a python project, answer yes to `dockerfile` and the project gets a multi-stage `Dockerfile` that
installs dependencies with uv and runs the entry point as a non-root user, plus a `.dockerignore`. Every
base image is pinned by digest and the dependencies are pinned by `uv.lock` (the build uses `uv sync --frozen`,
so run `uv lock` and commit the lock first). Dependabot's `docker` ecosystem is enabled so the digests get
bumped. It's off by default.

The project also gets `.github/workflows/image.yml`, which publishes the image to
`ghcr.io/<owner>/<repo>` from main with the repository's own token, and avoids rebuilding an image
that hasn't changed. `scripts/image-src.sh` hashes the build inputs (the `Dockerfile`, `.dockerignore`,
`pyproject.toml`, `uv.lock`, `src/` and the script itself) from git into a `src-<hash>` tag. Main
pushes the commit tag and the src tag only when the registry lacks that src tag, so pushes that change
nothing the image uses, or that change only the workflow, build nothing. That check also catches up a
run GitHub dropped. A PR builds without pushing, and only when its src tag differs from the main it
was merged with (the merge commit's first parent, not the PR event's stale `base.sha`) or when it
changes the workflow.

### Self-hosted platform

Answer yes to `self_hosted` and every CI job's `runs-on` reads a repository variable, falling back
to `ubuntu-latest` while it is unset: `CI_RUNNER` for ordinary jobs, `CI_RUNNER_DOCKER` for jobs
that need a Docker daemon or root (the secret scan, image builds, Playwright's browser install).
A new project therefore starts on GitHub's runners, and moves when you set a variable:

```bash
gh variable set CI_RUNNER --body <runner label>
gh variable set CI_RUNNER_DOCKER --body <runner label>
```

The fallback applies only while a variable is unset: one that names runners which are offline, or
which refuse the repository, leaves jobs queued or failing. Deleting the variable returns new runs
to GitHub's runners. It's off by default, and the generated files are unchanged when it is off.

**On a public repository, pull requests from forks would run on your runners.** Set a variable
there only if the runners refuse fork pull requests, or the repository requires approval for all
outside collaborators' workflow runs and you read each change before approving.

With `dockerfile` as well, the project asks for `image_push_workflow`: your own reusable workflow
that builds and pushes an image, as `owner/repo/.github/workflows/file.yml@ref`. `image.yml` then
replaces its ghcr publish job with a call to that workflow on every push to main, with
`contents: read` and `id-token: write` and no secrets, so the registry login stays in the shared
workflow. The call passes `image` (the project name, lowercased, with other characters as `-`),
`context`, `dockerfile` and `platforms` (`linux/amd64,linux/arm64`); the shared workflow is
expected to tag the image with the full commit SHA. Every push publishes, with no path filter, so
that a deploy tool can resolve `<image>:<commit sha>` for any commit. Pull requests still build
only when the image's inputs change.

That call is the one `uses:` the template does not pin by commit SHA. The generated
`.github/zizmor.yml` allows a branch or tag reference for that one `owner/repo` and keeps
`hash-pin` for everything else. Whoever can change that ref can publish images under your name,
so protect it.

The project also gets `deploy/doorstep-app.yaml`: one `apps` entry for doorstep, a deployment
engine for Argo CD, with placeholders in capitals, to paste into your GitOps repository's doorstep
configuration. Go projects get the runner variables only;
they have no Dockerfile yet.

To opt in an existing project, run `uvx copier update --data self_hosted=true`, adding
`--data image_push_workflow=...` when it has a Dockerfile. An update leaves the project's existing
`README.md` alone, so it gains no "Self-hosted platform" section; the update prints the runner
commands and the warnings above instead.

## Development

### Starter code versus configuration

`_exclude` in `copier.yml` skips starter code on `copier update`: `src/main.py`, `src/api.py`, their
tests, `frontend/app/**`, `frontend/src/**`, `frontend/lib/**`, `frontend/e2e/**`,
`frontend/index.html`, and Go's `go.mod`, `main.go` and `main_test.go`. Updates never reach files there, so put new configuration files outside those
paths, and add a new starter file to `_exclude` when you add it.

### Test your changes

You can test your template locally:
```bash
uv run copier copy . template_copy
```

Or if you push it, you can reference your dev branch name by specifying the --vcs-ref option like so:
```bash
uv run copier copy --vcs-ref $DEV_BRANCH https://github.com/msharp9/copy-pasta.git path/to/template_copy
```


## Contributing

### Setup Pre-Commit (Optional)

All linting and testing is done in CI, however, if you want to run them locally, you can use prek (preferred) or pre-commit as documented below.

```bash
uvx prek install
```

### Running Tests
Run the test suite using `pytest`. This will also check that code coverage is at least 80%.
```bash
uv run pytest
```

### Linting and Formatting
Check for linting errors using `ruff`:
```bash
uv run ruff check
```

Format code:
```bash
uv run ruff format
```

We have additional linting in this repo to cover the template files.

```bash
uv run j2lint . --ignore S6
uv run yamllint .
```
