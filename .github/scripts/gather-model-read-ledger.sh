#!/usr/bin/env bash
# The ledger of the model reading (tools/modelreading.py): every run keeps its own ledger file as
# artifact model-read-ledger-<run>. This gathers them all into $1, next to the ones committed in
# referee/model-read-ledger/. An expired artifact that is not committed would make the ceiling count
# too little, so this stops if there is one. Needs GH_TOKEN and GITHUB_REPOSITORY.
set -euo pipefail
dest="$1"
mkdir -p "$dest"
if [ -d referee/model-read-ledger ]; then cp -R referee/model-read-ledger/. "$dest/"; fi
gh api --paginate "repos/${GITHUB_REPOSITORY}/actions/artifacts?per_page=100" \
  --jq '.artifacts[] | select(.name | startswith("model-read-ledger-")) | "\(.id) \(.expired) \(.name)"' |
while read -r id expired name; do
  dir="$dest/${name#model-read-ledger-}"
  if [ -e "$dir" ]; then continue; fi
  if [ "$expired" = "true" ]; then
    echo "::error::Ledger ${name} has expired and is not committed; what it spent cannot be counted"
    exit 1
  fi
  gh api "repos/${GITHUB_REPOSITORY}/actions/artifacts/${id}/zip" > "$RUNNER_TEMP/ledger.zip"
  mkdir -p "$dir"
  unzip -q -o "$RUNNER_TEMP/ledger.zip" -d "$dir"
done
find "$dest" -name '*.jsonl' | sort
