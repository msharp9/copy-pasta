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

Answer yes to `self_hosted` and a private repository's CI runs on your own runners first, with
GitHub's as overflow. It's off by default, and the generated files are unchanged when it is off.

**Never register your runners for a public repository.** The generated workflows ask only for GitHub's
runners there, but a fork's pull request can change the workflows and ask for yours. What stops that is
that the repository has no access to them.

| Question | Answer |
| --- | --- |
| `runner_pools` | your runner labels and how many jobs each runs at once, such as `ci-amd64=4 ci-amd64-main=2`; the first runs the ordinary jobs |
| `docker_pools` | the same for runners with a Docker daemon and root, such as `ci-docker-amd64=1`; the first runs the secret scan, the pull request image build and Playwright |
| `image_push` | publish the root `Dockerfile`'s image to your private registry (default: yes with `dockerfile`) |
| `image_push_needs` | the ids of CI jobs you added yourself that must pass before the push |
| `image_platforms` | `linux/amd64`, `linux/arm64` or both; each needs a Docker pool of its architecture |
| `images` | every image, for a project with several ([below](#several-images)); `[]`, the default, is the root `Dockerfile`'s |

A label ends in `-amd64` or `-arm64`, which decides GitHub's runner for the overflow. A pool may have a
twin named after it with `-main` at the end: it takes pushes to main, so they don't queue behind pull
requests. The runners need `python3`, `gh` and `jq`, and the Docker ones `docker` with buildx and `sudo`.
Use a fresh runner per job, above all for the Docker pools: the push job joins the tailnet and leaves a
short-lived registry login behind.

The project gets:

- `runner.yml` and `scripts/pick_runner.py`, which choose the runners: the pool while it has room for
  this repository's jobs, else GitHub. A run chooses once for all its ordinary jobs and once for those
  that need Docker, so with little room left some of them wait in the pool instead of overflowing.
- `reruns.yml`, which runs a workflow again on your runners when GitHub refuses it because the month's
  included minutes are used up, and retries jobs whose runner was stopped under them.
- With `image_push`, `push-image.yml`: once every other CI job has passed on main, it builds each platform
  on a runner of that architecture and pushes `<registry>/<owner>/<name>:<commit SHA>`. There is no path
  filter, so a deploy tool finds an image for any commit, and a commit's tag never moves. With
  `dockerfile`, `image.yml` then only builds pull requests. `image_push` also works without the
  template's Dockerfile, for a project that has its own.
- With `image_push`, `deploy/doorstep-app.yaml`: one `apps` entry for doorstep, a deployment engine for
  Argo CD, with placeholders in capitals, to paste into your GitOps repository.

`push-image.yml` is written for [Artifact Keeper](https://github.com/artifact-keeper/artifact-keeper)
reached over Tailscale. It reads four repository variables and fails with their names when one is
missing: `IMAGE_PUSH_REGISTRY` (the registry's host name), `TS_IMAGE_PUSH_CLIENT_ID` and
`TS_IMAGE_PUSH_AUDIENCE` (the Tailscale federated identity) and `TS_IMAGE_PUSH_TAG` (the tailnet tag
the job gets). No credential is stored: both services check GitHub's ID token, so they must trust
pushes to main of the repository, or of every repository its owner has. The registry's OIDC audience
is `https://<registry>`.

To opt in an existing project:

```bash
uvx copier update --data self_hosted=true --data 'runner_pools=...' --data 'docker_pools=...'
```

An update leaves the project's `README.md` alone, so it gains no "Self-hosted platform" section; the
update prints the variables to set instead.

#### Several images

A project that builds more than its root `Dockerfile` lists all its images in `images`, as YAML:

```yaml
- name: shop-api
- name: shop-web
  context: web
  build_args: ["NEXT_PUBLIC_API_URL=/api"]
```

| Key | Value |
| --- | --- |
| `name` | the image's name in the registry: `<registry>/<owner>/<name>` |
| `context` | the build context, relative to the project's root (default: `.`) |
| `dockerfile` | the Dockerfile, relative to the project's root (default: `Dockerfile` in the context) |
| `platforms` | as `image_platforms`, which is the default |
| `build_args` | a list of `NAME=value`; they are committed and end up in the image, so never a secret |

On the command line, pass it in one piece:
`uvx copier update --data 'images=[{name: shop-api}, {name: shop-web, context: web}]'`.

Every push to main builds every image. The checks are `push-image / <name> (<platform>)`, one per image
and platform, and one `push-image / merge`, which gives the images their commit tags after all builds
have passed. Require all of them where you deploy: a merge skipped after a failed build counts as passed.
`deploy/doorstep-app.yaml` lists them, and names the images in doorstep's form for several.

Pull requests don't build these images: `image.yml` only covers the template's own `Dockerfile`. Add a CI
job that builds them and name it in `image_push_needs`, or a broken Dockerfile first fails on main.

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
