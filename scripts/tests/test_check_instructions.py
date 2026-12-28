import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = ROOT / "image/check-instructions.sh"
LIST = ROOT / "image/allowed-instructions.txt"

# Stands in for the real one, so that the tests need no LLVM. The listings are in its format.
OBJDUMP = """#!/bin/sh
case "$*" in *--mcpu=generic*) cat "$LISTINGS/old" ;; *) cat "$LISTINGS/all" ;; esac
"""


def listing(file_format, functions):
    """A listing of llvm-objdump: `functions` maps a name to its instructions."""
    lines, address = ["", f"binary:\tfile format {file_format}", "", "Disassembly of section .text:"], 0x1000
    for name, instructions in functions.items():
        lines += ["", f"{address:016x} <{name}>:"]
        for instruction in instructions:
            lines.append(f"{address:8x}:      \t{instruction}")
            address += 4
    return "\n".join(lines) + "\n"


class CheckInstructions(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        (self.base / "image").mkdir()
        self.script = self.base / "image/check-instructions.sh"
        self.script.write_bytes(SCRIPT.read_bytes())
        self.script.chmod(0o755)
        self.allow("arm64 fast_sha asks the kernel first", "amd64 fast_aes asks the processor first")
        objdump = self.base / "llvm-objdump"
        objdump.write_text(OBJDUMP)
        objdump.chmod(0o755)
        self.binary = self.base / "binary"
        self.binary.write_text("")

    def allow(self, *lines):
        (self.base / "image/allowed-instructions.txt").write_text("\n".join(["# why", "", *lines]) + "\n")

    def check_listing(self, arch, all_of_it, old=""):
        (self.base / "all").write_text(all_of_it)
        (self.base / "old").write_text(old)
        environment = os.environ | {"PATH": f"{self.base}:{os.environ['PATH']}", "LISTINGS": str(self.base)}
        return subprocess.run([self.script, arch, self.binary], env=environment, capture_output=True, text=True)

    def check_arm64(self, functions):
        """`functions` has pairs: the instruction, and whether an old processor knows it."""
        def of(old):
            return listing("elf64-littleaarch64", {
                name: [text if known or not old else "<unknown>" for text, known in instructions]
                for name, instructions in functions.items()})
        return self.check_listing("arm64", of(False), of(True))

    def check_amd64(self, *instructions, function="main"):
        functions = {"main": ["retq"]} | {function: list(instructions)}
        return self.check_listing("amd64", listing("elf64-x86-64", functions))

    def test_arm64_names_the_function_and_the_instruction(self):
        result = self.check_arm64({
            "main": [("add\tx0, x0, x1", True), ("ret", True)],
            "count": [("ldadd\tx0, x1, [x2]", False), ("ldadd\tx0, x1, [x2]", False), ("ret", True)],
        })
        self.assertEqual(result.returncode, 1)
        self.assertIn("too new for old processors: ldadd in count (2 times)", result.stdout)

    def test_arm64_allows_the_functions_on_the_list(self):
        result = self.check_arm64({"main": [("ret", True)], "fast_sha": [("sha256h\tq0, q1, v2.4s", False)]})
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        # The list of the other architecture does not count.
        result = self.check_arm64({"main": [("ret", True)], "fast_aes": [("aese\tv0.16b, v1.16b", False)]})
        self.assertEqual(result.returncode, 1)
        self.assertIn("aese in fast_aes", result.stdout)
        self.assertIn("not needed on the list any more: fast_sha", result.stdout)

    def test_amd64_finds_what_a_nehalem_lacks(self):
        for instruction in ["vaddps\t%ymm0, %ymm1, %ymm2", "aesenc\t%xmm0, %xmm1", "pclmulqdq\t$0x0, %xmm0, %xmm1",
                            "sha256rnds2\t%xmm0, %xmm0, %xmm1", "andnl\t%eax, %ebx, %ecx", "shlxq\t%rax, %rbx, %rcx",
                            "movbel\t(%rdi), %eax", "lzcntl\t%eax, %ebx"]:
            with self.subTest(instruction):
                result = self.check_amd64(instruction)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"{instruction.split(chr(9))[0]} in main (1 times)", result.stdout)
        self.assertEqual(self.check_amd64("aesenc\t%xmm0, %xmm1", function="fast_aes").returncode, 0)

    def test_amd64_leaves_old_instructions_alone(self):
        result = self.check_amd64("addps\t%xmm0, %xmm1", "andnps\t%xmm0, %xmm1", "popcntl\t%eax, %ebx",
                                  "pextrw\t$0x0, %xmm0, %eax", "tzcntl\t%eax, %ebx", "shll\t%eax",
                                  "pshufb\t%xmm0, %xmm1", "lock", "sfence")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_check_that_sees_nothing_is_not_a_pass(self):
        without_names = listing("elf64-x86-64", {".text": ["retq"]})
        other = listing("elf64-littleaarch64", {"main": ["ret"]})
        for arch, text, message in [("amd64", without_names, "--symbols"), ("amd64", "", "--symbols"),
                                    ("amd64", other, "is not for amd64"), ("riscv64", other, "usage")]:
            with self.subTest(message=message):
                result = self.check_listing(arch, text)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)

    def test_every_line_of_the_list_says_why(self):
        self.allow("amd64 fast_aes")
        result = self.check_amd64("aesenc\t%xmm0, %xmm1", function="fast_aes")
        self.assertEqual(result.returncode, 2)
        self.assertIn("does not say why", result.stderr)
        for line in LIST.read_text().splitlines():
            if line and not line.startswith("#"):
                self.assertGreaterEqual(len(line.split()), 6, line)


if __name__ == "__main__":
    unittest.main()
