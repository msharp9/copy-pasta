#!/usr/bin/env bash
# Prints the image's src tag at REV (default HEAD): src-<hash of every build input's git object>.
# The image workflow publishes each image under this tag and skips the build when the registry
# already has it. A pull request builds only when its tag differs from its base's. Everything is
# read from git, never the working tree, so any commit's tag can be computed. An input absent at
# REV hashes as "missing", so a commit that adds one differs from its parent instead of failing.
# A new COPY source in the Dockerfile must be added to INPUTS (a template test checks).
set -euo pipefail

INPUTS=(Dockerfile .dockerignore pyproject.toml uv.lock src scripts/image-src.sh)

rev=${1:-HEAD}
commit=$(git rev-parse --verify --quiet "$rev^{commit}") || {
  echo "image-src.sh: $rev is not a commit" >&2
  exit 1
}
for path in "${INPUTS[@]}"; do
  object=$(git rev-parse --verify --quiet "$commit:$path") || object=missing
  printf '%s %s\n' "$object" "$path"
done | git hash-object --stdin | cut -c1-12 | sed 's/^/src-/'
