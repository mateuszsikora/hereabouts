#!/usr/bin/env python3
"""Checks references to sections of docs/spec.md and docs/PLAN.md.

A reference names its document: `PLAN §4.2`, `spec §3`. Errors are a section
that does not exist and a bare `§4.2` outside the two documents, unless it
continues a named reference in the same paragraph. A reference inside code is
an example and is ignored. When the text around a reference has none of the
topic words of its target, that is a hint: the section may have been
renumbered. Hints do not change the exit code.

The topic words of a section are those of its heading and its chapter's heading,
and the words of its text that few other sections of the document use.
"""

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

DOCUMENTS = {"spec": "docs/spec.md", "PLAN": "docs/PLAN.md"}

# The sign is written as an escape, so that this file has no references itself.
REFERENCE = re.compile(r"(?:\b(?P<name>spec|PLAN)(?:\.md)?\s+)?\u00a7\s?(?P<number>\d+(?:\.\d+)*)")
HEADING = re.compile(r"#{1,6}\s+(?P<number>\d+(?:\.\d+)*)\.?\s+(?P<title>\S.*)")
FENCE = re.compile(r"\s*(?:>\s*)*(?P<mark>`{3,}|~{3,})")
# What may stand between two references of one list, such as `PLAN §1, §2 and §3`.
JOINT = re.compile(r"\s*(?:,|;|/|-|\u2013|and|or|to|,\s*(?:and|or))\s*")
COMMENT_MARK = re.compile(r"^\s*(?:#+|//+!?|/?\*+|--|>)\s?")
NEW_BLOCK = re.compile(r"\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\|)")
STOP_WORDS = {"and", "are", "for", "from", "has", "how", "its", "not", "one", "our", "that", "the",
              "two", "what", "when", "where", "which", "with"}


class Section(NamedTuple):
    title: str
    topic: set


class Finding(NamedTuple):
    path: str
    line: int
    kind: str  # "error" or "hint"
    text: str


def blank(match):
    """Replaces a match with spaces. Lines keep their numbers."""
    return re.sub(r"[^\n]", " ", match.group())


def without_fences(text):
    """Blanks fenced code blocks of a Markdown text."""
    lines, mark = [], None
    for line in text.split("\n"):
        fence = FENCE.match(line)
        if mark is None and fence:
            mark = fence["mark"]
            lines.append("")
        elif mark is not None:
            if fence and fence["mark"].startswith(mark) and not line[fence.end():].strip():
                mark = None
            lines.append("")
        else:
            lines.append(line)
    return "\n".join(lines)


def sections(text):
    """The numbered sections of a document, and errors for repeated numbers."""
    titles, words, repeated, current = {}, {}, [], None
    for line_number, line in enumerate(without_fences(text).split("\n"), 1):
        heading = HEADING.match(line)
        if heading:
            current = heading["number"]
            if current in titles:
                repeated.append((line_number, current))
            else:
                titles[current], words[current] = heading["title"], set()
        elif current:
            words[current] |= stems(REFERENCE.sub(" ", line))

    used_in = Counter(word for section in words.values() for word in section)
    few = max(1, len(titles) // 10)
    found = {}
    for number, title in titles.items():
        chapter = titles.get(number.split(".")[0], "")
        rare = {word for word in words[number] if used_in[word] <= few}
        found[number] = Section(title, stems(title) | stems(chapter) | rare)
    return found, repeated


def paragraphs(text, markdown):
    """Yields (first line, text) of every paragraph, list item, heading and table row."""
    if markdown:
        text = without_fences(text)
    start, block = 0, []
    for line_number, line in enumerate(text.split("\n"), 1):
        content = line if markdown else COMMENT_MARK.sub("", line)
        if block and (not content.strip() or NEW_BLOCK.match(content)):
            yield start, "\n".join(block)
            block = []
        if content.strip():
            if not block:
                start = line_number
            block.append(content)
    if block:
        yield start, "\n".join(block)


def without_inline_code(text, markdown):
    across_lines = re.DOTALL if markdown else 0
    return re.sub(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", blank, text, flags=across_lines)


def stems(text):
    """The topic words of a text, without the most common endings."""
    words = re.findall(r"[^\W\d_]{3,}", text.lower())
    return {re.sub(r"(?<=\w{3})(?:ing|ed|es|s|e)$", "", word) for word in words if word not in STOP_WORDS}


def check(files):
    """Checks a mapping of paths to texts. Returns a list of findings."""
    findings, targets = [], {}
    for name, path in DOCUMENTS.items():
        targets[name], repeated = sections(files.get(path, ""))
        for line, number in repeated:
            findings.append(Finding(path, line, "error", f"the number {number} is used twice"))

    own_names = {path: name for name, path in DOCUMENTS.items()}
    for path, text in files.items():
        markdown = path.endswith(".md")
        own_name = own_names.get(path)
        for first_line, raw in paragraphs(text, markdown):
            block = without_inline_code(raw, markdown)
            current, previous_end = None, 0
            for match in REFERENCE.finditer(block):
                line = first_line + block.count("\n", 0, match.end())
                number = match["number"]
                if match["name"]:
                    current = match["name"]
                elif own_name and not (current and JOINT.fullmatch(block[previous_end:match.start()])):
                    # Inside a document, a bare number means the document itself,
                    # unless it continues a list of references to the other one.
                    current = own_name
                previous_end = match.end()

                if current is None:
                    findings.append(Finding(path, line, "error",
                                            f"\u00a7{number} does not say which document it means"))
                    continue
                target = targets[current].get(number)
                if target is None:
                    findings.append(Finding(path, line, "error",
                                            f"{current} \u00a7{number}: {DOCUMENTS[current]} has no such heading"))
                    continue
                around = stems(REFERENCE.sub(" ", raw))
                if target.topic and not target.topic & around:
                    findings.append(Finding(path, line, "hint",
                                            f"{current} \u00a7{number} is \"{target.title}\"; is that what is meant?"))
    return findings


def tracked_files(root):
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True).stdout
    files = {}
    for name in listing.decode().split("\0"):
        path = root / name
        if not name or path.is_symlink() or not path.is_file():
            continue
        try:
            files[name] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # not a text
    return files


def main():
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, capture_output=True, text=True)
    findings = check(tracked_files(Path(top.stdout.rstrip("\n"))))
    for finding in findings:
        print(f"{finding.path}:{finding.line}: {finding.kind}: {finding.text}")
    errors = sum(finding.kind == "error" for finding in findings)
    print(f"check-refs: {errors} errors, {len(findings) - errors} hints")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
