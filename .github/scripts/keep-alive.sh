#!/usr/bin/env bash
# Update a single-file activity branch, never the checkout or default branch.
set -euo pipefail
ref=refs/heads/automation/keep-alive
file=last-active.txt
month=${1:?expected a UTC month}
if [[ ! $month =~ ^[0-9]{4}-(0[1-9]|1[0-2])$ ]]; then
    echo "Expected YYYY-MM" >&2
    exit 2
fi
export GIT_AUTHOR_NAME='github-actions[bot]' GIT_COMMITTER_NAME='github-actions[bot]'
export GIT_AUTHOR_EMAIL='41898282+github-actions[bot]@users.noreply.github.com'
export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

# An absent ref (exit 2) permits first-time creation. Other errors must stop.
parent=()
if git ls-remote --exit-code --heads origin "$ref" > /dev/null; then
    git fetch --no-tags origin "$ref"
    previous=$(git rev-parse 'FETCH_HEAD^{commit}')
    if [[ $(git ls-tree "$previous" | cut -f1 | cut -d' ' -f1,2) != "100644 blob" ||
          $(git ls-tree --name-only "$previous") != "$file" ]]; then
        echo "Unexpected files or mode on $ref; leaving it untouched." >&2
        exit 1
    fi
    record=$(git show "$previous:$file")
    if [[ ! $record =~ ^UTC\ month:\ ([0-9]{4}-(0[1-9]|1[0-2]))$ ]]; then
        echo "Unrecognized activity record on $ref; leaving it untouched." >&2
        exit 1
    fi
    recorded_month=${BASH_REMATCH[1]}
    if [[ $recorded_month > $month ]]; then
        echo "Refusing to replace a newer activity record." >&2
        exit 1
    elif [[ $recorded_month == "$month" ]]; then
        echo "Already recorded $month on $ref."
        exit 0
    fi
    parent=(-p "$previous")
else
    status=$?
    if (( status != 2 )); then exit "$status"; fi
fi

# Build an independent one-file tree without switching branches or staging files.
blob=$(printf 'UTC month: %s\n' "$month" | git hash-object -w --stdin)
tree=$(printf '100644 blob %s\t%s\n' "$blob" "$file" | git mktree)
commit=$(git commit-tree "$tree" "${parent[@]}" -m "Record repository activity for $month")
git push origin "$commit:$ref"
echo "Recorded $month on $ref."
