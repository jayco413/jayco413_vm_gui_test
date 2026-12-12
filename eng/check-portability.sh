#!/usr/bin/env bash
# Fails when files in the repository contain machine-specific values: a user's profile path, a host drive other than
# the guest system drive C:, internal host names or private network addresses, or Hyper-V Default Switch host names.
# The repository must work, read and test the same on anyone's computer; machine values are settings.
#
#   bash eng/check-portability.sh        (CI runs it on every push and pull request)
#
# Checks tracked files plus new, not yet ignored files; binary files are skipped. Lines that must spell a pattern
# (for example a guest-side path) are listed in .portability-allow as "<path>:<regex of the line>".
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

PATTERNS=(
  '[a-z]:[\\/]+users[\\/]+[a-z0-9._-]+'        # a user profile path (C:\Users\name)
  '/(mnt/)?[a-z]/users/'                        # the same through Git Bash or WSL
  '/home/[a-z0-9._-]+/'                         # a Linux home folder
  '(^|[^a-z0-9%])[d-z]:[\\/]'                   # host data drives (D: to Z:) used as paths
  '/mnt/[d-z]/'                                 # the same through WSL
  '\.home\.arpa'                                # internal DNS names
  '\.internal\b|\.lan\b'
  'mshome\.net'                                 # Hyper-V Default Switch host names (addresses come from Hyper-V)
  '(^|[^0-9])192\.168\.[0-9]'                   # private LAN addresses
  '(^|[^0-9])10\.[0-9]+\.[0-9]+\.[0-9]+'
  '(^|[^0-9])172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+'
  '[a-z]:[\\/]+[a-z0-9_-]*workspace[\\/]'      # a local workspace folder on the host system drive
)
# Private patterns (your own domains, host names, user names) go in the untracked .portability-patterns.local,
# one extended regex per line, so the public list stays generic.
if [ -f .portability-patterns.local ]; then
  while IFS= read -r p; do p=${p%$'\r'}; case "$p" in ''|'#'*) ;; *) PATTERNS+=("$p") ;; esac; done < .portability-patterns.local
fi
PATTERN=$(IFS='|'; echo "${PATTERNS[*]}")
SELF='eng/check-portability.sh'

hits=$(git grep -n -I -i -E --untracked --exclude-standard "$PATTERN" -- . ":(exclude)$SELF" ":(exclude).portability-allow" | tr -d '\r' || true)
if [ -n "$hits" ] && [ -f .portability-allow ]; then
  while IFS= read -r rule; do
    rule=${rule%$'\r'}
    case "$rule" in ''|'#'*) continue ;; esac
    file=${rule%%:*}; regex=${rule#*:}
    hits=$(printf '%s\n' "$hits" | F="$file:" R="$regex" awk 'BEGIN { f = ENVIRON["F"]; r = ENVIRON["R"] } index($0, f) == 1 { line = substr($0, length(f) + 1); sub(/^[0-9]+:/, "", line); if (line ~ r) next } { print }')
  done < .portability-allow
fi
if [ -n "$hits" ]; then
  echo "Machine-specific values found (use settings or placeholders instead):"
  printf '%s\n' "$hits"
  exit 1
fi
echo "portability check passed"
