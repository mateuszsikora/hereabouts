import datetime
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

TESTDATA = Path(__file__).resolve().parent.parent.parent / "docker/testdata"

# Stands in for Docker, and for `wget` inside the engine: an answer is the path that was asked for.
DOCKER = """#!/bin/sh
case "$*" in
  *"docker version --format"*) echo '99.1.0 (API 9.99)' ;;
  *wget*) for url in "$@"; do :; done; echo "[\\"${url#http://127.0.0.1:2375}\\"]" ;;
esac
"""


class Record(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.testdata = self.base / "testdata"
        shutil.copytree(TESTDATA, self.testdata)
        (self.base / "docker").write_text(DOCKER)
        (self.base / "docker").chmod(0o755)

    def record(self):
        environment = os.environ | {"PATH": f"{self.base}:{os.environ['PATH']}"}
        return subprocess.run([self.testdata / "record.sh"], env=environment, capture_output=True, text=True)

    def test_the_answers_and_the_version_in_the_readme(self):
        before = (self.testdata / "README.md").read_text(encoding="utf-8")
        days = {datetime.datetime.now(datetime.timezone.utc).date().isoformat()}
        ran = self.record()
        days.add(datetime.datetime.now(datetime.timezone.utc).date().isoformat())
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads((self.testdata / "containers.json").read_text()), ["/containers/json?all=1"])
        self.assertEqual(json.loads((self.testdata / "inspect-wiki.json").read_text()), ["/containers/wiki/json"])
        after = (self.testdata / "README.md").read_text(encoding="utf-8")
        changed = [line for line in after.splitlines() if line not in before.splitlines()]
        self.assertEqual((len(changed), len(after.splitlines())), (1, len(before.splitlines())))
        said = {f"what Docker Engine 99.1.0 (API 9.99) answered on {day}, " for day in days}
        self.assertTrue(any(one in changed[0] for one in said), changed)

    def test_a_readme_that_does_not_say_the_version(self):
        (self.testdata / "README.md").write_text("# Recorded answers\n")
        ran = self.record()
        self.assertEqual(ran.returncode, 1)
        self.assertIn("README.md has to say once which engine answered", ran.stderr)


if __name__ == "__main__":
    unittest.main()
