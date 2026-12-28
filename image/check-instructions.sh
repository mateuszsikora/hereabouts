#!/usr/bin/env bash
# Looks for instructions that a Raspberry Pi 4 or an amd64 processor without AVX does not have
# (PLAN §5.3). They are allowed only in the functions of allowed-instructions.txt.
#
# usage: image/check-instructions.sh arm64|amd64 BINARY
#
# The binary needs its symbols (`blood build --symbols`): without them functions have no names.
# Exit code: 0 nothing found, 1 something found, 2 the check could not run.
set -euo pipefail

arch="${1-}"
binary="${2-}"
allowed="$(dirname "$0")/allowed-instructions.txt"

cannot() {
  echo "check-instructions: $1" >&2
  exit 2
}

[[ $# -eq 2 && ($arch == arm64 || $arch == amd64) ]] || cannot "usage: $0 arm64|amd64 BINARY"
command -v llvm-objdump >/dev/null || cannot "llvm-objdump is missing"
[[ -f $binary ]] || cannot "there is no file $binary"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

disassemble() {
  llvm-objdump -d --no-show-raw-insn "$@" "$binary" || cannot "llvm-objdump cannot read $binary"
}

disassemble >"$work/all"
grep -q '<main>:$' "$work/all" || cannot "$binary has no function main: was it built with --symbols?"

# One line per instruction that is too new: function, instruction.
if [[ $arch == arm64 ]]; then
  grep -q 'file format elf64-littleaarch64' "$work/all" || cannot "$binary is not for arm64"
  # `generic` is ARMv8.0 without any extension. Whatever came later is `<unknown>` for it, so there
  # is no list of instructions here that could have a gap. The first listing knows their names.
  disassemble --mcpu=generic >"$work/old"
  awk '
    FNR == 1 { file++ }
    /^[0-9a-f]+ <.*>:$/ { name = $2; sub(/^</, "", name); sub(/>:$/, "", name); next }
    file == 1 && $2 == "<unknown>" { found[$1] = 1 }
    file == 2 && $1 in found { print name "\t" $2 }
  ' "$work/old" "$work/all" >"$work/found"
else
  grep -q 'file format elf64-x86-64' "$work/all" || cannot "$binary is not for amd64"
  # The disassembler knows every instruction whatever the processor, so this has to be a list, and
  # it finds only what is on it: AVX, AVX2, FMA and F16C, which all start with `v`, AES-NI, SHA,
  # PCLMULQDQ, GFNI, BMI1, BMI2, LZCNT, MOVBE, ADX, RDRAND and RDSEED. AVX-512 shows by its
  # instructions with `v`; those for its masks, and the ones that save registers, are not looked for.
  # `tzcnt` is not here: it is also what `rep bsf` looks like, which every processor has.
  awk '
    /^[0-9a-f]+ <.*>:$/ { name = $2; sub(/^</, "", name); sub(/>:$/, "", name); next }
    $2 ~ /^(v|aes|sha1|sha256|pclmul|gf2p8|andn[lq]|bextr|bls(i|r|msk)[lq]|bzhi|mulx|(pdep|pext)[lq]|rorx|sarx|shlx|shrx|lzcnt|movbe|adcx|adox|rdrand|rdseed)/ {
      print name "\t" $2
    }
  ' "$work/all" >"$work/found"
fi

# The list has three columns: architecture, function, and why it is safe there.
awk -v arch="$arch" '
  /^(#|$)/ { next }
  NF < 3 { print "line " NR " does not say why it is safe: " $0 >"/dev/stderr"; exit 1 }
  $1 == arch { print $2 }
' "$allowed" >"$work/allowed" || cannot "$allowed has a mistake"

sort "$work/found" | uniq -c | awk -v list="$work/allowed" '
  BEGIN { while ((getline name <list) > 0) allowed[name] = 1 }
  $2 in allowed { used[$2] = 1; next }
  { print "too new for old processors: " $3 " in " $2 " (" $1 " times)"; bad = 1 }
  END {
    for (name in allowed) if (!(name in used)) print "not needed on the list any more: " name
    if (bad) exit 1
    print "ok: nothing outside the allowed functions"
  }
'
