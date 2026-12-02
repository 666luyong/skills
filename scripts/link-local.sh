#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="${SKILLS_TARGET_DIR:-$HOME/.agents/skills}"

mkdir -p "$TARGET_DIR"

for skill_dir in "$REPO_ROOT"/skills/*; do
  [ -d "$skill_dir" ] || continue
  [ -f "$skill_dir/SKILL.md" ] || continue
  name="$(basename "$skill_dir")"
  dest="$TARGET_DIR/$name"

  if [ -e "$dest" ] && [ ! -L "$dest" ]; then
    backup_root="${SKILLS_BACKUP_DIR:-$HOME/.agents/.skill-backups}"
    mkdir -p "$backup_root"
    backup="$backup_root/${name}.bak.$(date +%Y%m%d%H%M%S)"
    echo "Backing up existing directory: $dest -> $backup"
    mv "$dest" "$backup"
  fi

  ln -sfn "$skill_dir" "$dest"
  echo "Linked: $dest -> $skill_dir"
done
