#!/usr/bin/env bash
# Looks for private names and addresses before they reach GitHub.
#
# The list of private terms lives outside the repository, one term per line.
# A finding names the line of that list, never the term, so that the output
# can be copied into an issue or a log.
set -euo pipefail
# Files may contain any bytes; other locales make awk and tr refuse some of them.
export LC_ALL=C

usage() {
  cat <<'USAGE'
usage: scripts/check-private.sh [--optional]                        files of the working tree
       scripts/check-private.sh [--optional] --stdin                text from standard input
       scripts/check-private.sh [--optional] --commits <rev>...     commits, as for git rev-list
       scripts/check-private.sh [--optional] --tag <tag>            an annotated tag itself

  --optional   a missing list of private terms is a warning, not an error

Exit code: 0 nothing found, 1 something found, 2 the check could not run.
USAGE
}

say() { printf 'check-private: %s\n' "$*" >&2; }
die() { say "$@"; exit 2; }

optional=false
mode=files
while [ $# -gt 0 ]; do
  case $1 in
    --optional) optional=true; shift ;;
    --stdin) mode=stdin; shift ;;
    --commits) mode=commits; shift; break ;;
    --tag) mode=tag; shift; break ;;
    -h | --help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
if [ "$mode" = commits ]; then
  [ $# -gt 0 ] || die "--commits needs at least one revision"
elif [ "$mode" = tag ]; then
  [ $# -eq 1 ] || die "--tag needs one tag"
elif [ $# -gt 0 ]; then
  usage >&2
  exit 2
fi

list=$HOME/.config/hereabouts/private-terms
if [ ! -f "$list" ]; then
  if $optional; then
    say "warning: there is no list of private terms, nothing was checked"
    # Take the text anyway, so that the program before the pipe does not fail.
    if [ "$mode" = stdin ]; then cat >/dev/null; fi
    exit 0
  fi
  say "there is no list of private terms at ~/.config/hereabouts/private-terms"
  say "create it, one term per line (host names, domains, addresses, e-mails):"
  say "  mkdir -p ~/.config/hereabouts && \"\${EDITOR:-vi}\" ~/.config/hereabouts/private-terms"
  say "or do without one: git config hereabouts.privateTerms optional, see CONTRIBUTING.md"
  exit 2
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# An empty line would match everything. Blank lines and spaces around a term go,
# but every term keeps the number of its line. Some editors begin a file with a
# byte order mark, which would become a part of the first term.
awk 'NR == 1 { sub(/^\357\273\277/, "") } { gsub(/^[ \t\r]+|[ \t\r]+$/, ""); if ($0 != "") print NR "\t" $0 }' "$list" >"$tmp/numbered"
cut -f2- "$tmp/numbered" >"$tmp/terms"
[ -s "$tmp/terms" ] || die "the list of private terms is empty"

# The C locale reads any bytes but folds the case of ASCII letters only. The
# UTF-8 locale folds the rest. Neither is enough alone.
utf8=$(locale -a 2>/dev/null | grep -iE '^(C|en_US)\.utf-?8$' | head -n 1 || true)

# Prints the matching lines of a file with their numbers. A zero byte would end
# the line for some tools, so it is replaced first. grep answers 1 for "nothing
# found"; anything above that is a real error.
matches() {
  local pattern_option=$1 pattern=$2 file=$3 loc status
  for loc in C ${utf8:+"$utf8"}; do
    status=0
    tr '\0' '\1' <"$file" | LC_ALL=$loc grep -a -i -n -F "$pattern_option" "$pattern" || status=$?
    [ "$status" -le 1 ] || die "grep failed on $file"
  done
}

found=0
report() { say "$@"; found=1; }

# scan <file> <where>: reports every term of the list that is in the file.
# With a third argument the lines are named as well.
scan() {
  local file=$1 where=$2 lines=${3:-} number term hits
  hits=$(matches -f "$tmp/terms" "$file")
  [ -n "$hits" ] || return 0
  while IFS=$'\t' read -r number term; do
    hits=$(matches -e "$term" "$file" | cut -d: -f1 | sort -nu | paste -sd, -)
    if [ -z "$hits" ]; then continue; fi
    report "$where${lines:+, line $hits}: private term (line $number of the list)"
  done <"$tmp/numbered"
}

# has_term <file>: is there any term in it?
has_term() {
  local hits
  hits=$(matches -f "$tmp/terms" "$1") || exit 2
  [ -n "$hits" ]
}

# label <path>: how a finding names the file. The path itself may be private.
label() {
  printf '%s\n' "$1" >"$tmp/label"
  if has_term "$tmp/label"; then echo "a file with a private name"; else printf '%s\n' "$1"; fi
}

check_files() {
  local path name
  cd "$(git rev-parse --show-toplevel)"
  git ls-files -z --cached --others --exclude-standard >"$tmp/paths"
  tr '\0' '\n' <"$tmp/paths" >"$tmp/names"
  scan "$tmp/names" "a file name"
  while IFS= read -r -d '' path; do
    if [ -L "$path" ]; then
      name=$(label "$path")
      readlink "$path" >"$tmp/link"
      scan "$tmp/link" "$name (link)"
    elif [ -f "$path" ]; then
      name=$(label "$path")
      [ -r "$path" ] || die "cannot read $name"
      scan "$path" "$name" lines
    fi
  done <"$tmp/paths"
}

# The lines a commit adds. A removed line is in an older commit, which is checked
# itself; refusing the removal would make it impossible to clean up. In a merge,
# --cc leaves only what differs from every parent.
added_lines() {
  local sha=$1
  shift
  git diff-tree -r --root --cc --no-commit-id --no-renames --no-ext-diff --no-textconv \
    --text -p -U0 "$sha" -- "$@" >"$tmp/diff"
  tr '\0' '\1' <"$tmp/diff" | awk '
    /^diff / { header = 1; next }
    /^@@/    { header = 0; next }
    !header && /^ *\+/ { sub(/^[ +]/, ""); print }
  '
}

check_address() {
  local where=$1 role=$2 address=$3
  case $address in
    *@users.noreply.github.com) return 0 ;;
    noreply@github.com) if [ "$role" = committer ]; then return 0; fi ;;
  esac
  report "$where: the $role address is not a GitHub noreply address"
}

check_commit() {
  local sha=$1 short author committer path name
  git show -s --no-show-signature --format='%h%n%ae%n%ce%n%an%n%cn%n%B' "$sha" >"$tmp/commit"
  { read -r short; read -r author; read -r committer; } <"$tmp/commit"

  sed -n '2,5p' "$tmp/commit" >"$tmp/text"
  scan "$tmp/text" "commit $short, author or committer"
  sed '1,5d' "$tmp/commit" >"$tmp/text"
  scan "$tmp/text" "commit $short, message"
  check_address "commit $short" author "$author"
  check_address "commit $short" committer "$committer"

  git diff-tree -r --root -c --no-commit-id --no-renames --diff-filter=d --name-only -z "$sha" >"$tmp/paths"
  tr '\0' '\n' <"$tmp/paths" >"$tmp/names"
  scan "$tmp/names" "commit $short, a file name"
  added_lines "$sha" >"$tmp/text"
  if has_term "$tmp/text"; then
    found=0
    while IFS= read -r -d '' path; do
      name=$(label "$path")
      added_lines "$sha" ":(top,literal)$path" >"$tmp/text"
      scan "$tmp/text" "commit $short, $name"
    done <"$tmp/paths"
    # The term is there, so this must never end as "nothing found".
    if [ "$found" = 0 ]; then report "commit $short: private term in a file"; fi
    found=1
  fi
}

check_tag() {
  local tag=$1 address
  git cat-file tag "$tag" >"$tmp/text" || die "$tag is not an annotated tag"
  scan "$tmp/text" "tag"
  address=$(sed -n '1,/^$/s/^tagger .*<\(.*\)> .*$/\1/p' "$tmp/text")
  check_address "tag $(git rev-parse --short "$tag")" tagger "$address"
}

case $mode in
  stdin)
    cat >"$tmp/stdin"
    scan "$tmp/stdin" "standard input" lines
    ;;
  files) check_files ;;
  tag) check_tag "$1" ;;
  commits)
    git rev-list "$@" >"$tmp/commits" || die "git rev-list failed"
    while IFS= read -r sha; do
      check_commit "$sha"
    done <"$tmp/commits"
    ;;
esac

exit "$found"
