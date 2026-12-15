#!/usr/bin/env bash
# Target directories contain skill folders, one per skill.
set -euo pipefail
source_dir="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
name=mouse-hematology-analysis
targets=()
if [[ $# == 2 && $1 == --target-dir && -n $2 ]]; then
    targets+=("$2")
elif [[ $# == 0 ]]; then
    for root in "$HOME/.codex/skills" "$HOME/.gemini/config/skills" "$HOME/.agents/skills" "$HOME/.claude/skills"; do
        if [[ -d "$root" ]]; then targets+=("$root"); fi
    done
else
    echo "Usage: bash scripts/install_skill.sh [--target-dir PATH]" >&2
    exit 2
fi
if [[ ${#targets[@]} == 0 ]]; then
    echo "No existing skills directory found. Specify --target-dir PATH." >&2
    exit 2
fi
for root in "${targets[@]}"; do
    mkdir -p -- "$root"
    dest="$(cd -- "$root" && pwd -P)/$name"
    if [[ "$dest" == "$source_dir" || "$dest" == "$source_dir/"* || -L "$dest" ]]; then
        echo "Choose a directory outside the source tree without a linked skill folder." >&2
        exit 2
    fi
    mkdir -p -- "$dest"
    (
        cd -- "$source_dir"
        find SKILL.md agents references scripts assets examples \
            \( -name .git -o -name .worktrees -o -name .test_tmp -o -name __pycache__ \
               -o -name .pytest_cache -o -name output -o -name outputs \
               -o -name '*.pyc' -o -name '*.tmp' -o -type l \) -prune -o -print0 |
        while IFS= read -r -d '' part; do
            if [[ -L "$dest/$part" ]]; then
                echo "Refusing to write through a link: $dest/$part" >&2
                exit 2
            elif [[ -d "$part" ]]; then
                mkdir -p -- "$dest/$part"
            elif [[ -f "$part" ]]; then
                cp -p -- "$part" "$dest/$part"
            fi
        done
    )
    printf 'Installed %s\n' "$dest"
done
