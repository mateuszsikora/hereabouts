#!/usr/bin/env python3
"""Runs the scenarios with containers. e2e/README.md says what they are.

usage: python3 e2e/run.py [NUMBER]... [--image IMAGE] [--jobs N] [--limit SECONDS]
                             [--logs DIRECTORY] [--verbose] [--list]
"""

import argparse
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scenarios
from network import NGINX_PROXY, PYTHON, RUN_LABEL, Failed, Network, Stopped, docker, has_image, remove_everything

ROOT = Path(__file__).resolve().parent.parent


class Runner:
    def __init__(self, run, image, logs, verbose, deadline):
        self.run, self.image, self.logs, self.verbose, self.deadline = run, image, logs, verbose, deadline
        self.stop = threading.Event()
        self.printing = threading.Lock()

    def say(self, text):
        with self.printing:
            try:
                print(text, flush=True)
            except OSError:
                # The terminal is gone. The containers still have to be removed.
                os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())

    def play(self, one):
        """Runs one scenario. Returns whether it passed."""
        number, title, _, function = one
        steps = []

        def tell(text):
            steps.append(text)
            if self.verbose:
                self.say(f"      {number:2}  {text}")

        if self.stop.is_set():
            return False
        if self.deadline is not None and time.monotonic() > self.deadline:
            self.say(f"FAIL  {number:2}  {title}: not begun, because the run is over its limit")
            return False
        net = Network(self.run, number, self.image, self.stop, tell, self.deadline)
        problem = None
        try:
            function(net)
        except Stopped:
            problem = "interrupted"
        except Failed as failure:
            problem = str(failure)
        except Exception:  # A mistake in the scenario must not leave containers behind either.
            problem = traceback.format_exc()
        took = time.monotonic() - net.began
        if problem and not self.stop.is_set():
            try:
                net.write_logs(self.logs / f"{number:02}")
            except (Failed, OSError, subprocess.SubprocessError) as failure:
                problem += f"\nThe logs could not be written: {failure}"
        if left := net.close():
            problem = "\n".join([problem or "it passed, but not everything could be removed:", *left])
        if problem:
            shown = "" if self.verbose else "".join(f"\n      {step}" for step in steps)
            self.say(f"FAIL  {number:2}  {title} ({took:.0f} s){shown}\n      " + problem.replace("\n", "\n      "))
        else:
            self.say(f"ok    {number:2}  {title} ({took:.0f} s)")
        return not problem


def build(tag, arch):
    """Builds the image from the files of this directory."""
    command = ["docker", "buildx", "build", "--file", "image/Dockerfile", "--platform", f"linux/{arch}", "--tag", tag,
               "--load", "."]
    done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode != 0:
        raise Failed(f"the image does not build:\n{done.stdout[-4000:]}")


def interrupt(*_):
    raise KeyboardInterrupt


def ending_signals():
    """The signals that end a run early: Ctrl-C, `kill`, and a terminal that is closed, except under `nohup`."""
    signals = [signal.SIGINT, signal.SIGTERM, signal.SIGHUP]
    return [one for one in signals if signal.getsignal(one) != signal.SIG_IGN]


def clean_up_in_peace():
    """A second signal would leave containers behind."""
    for one in ending_signals():
        signal.signal(one, signal.SIG_IGN)


def main():
    parser = argparse.ArgumentParser(description="Runs the scenarios with containers.")
    parser.add_argument("numbers", nargs="*", type=int, metavar="NUMBER", help="only these scenarios")
    parser.add_argument("--image", help="the image to test; without it one is built, and removed at the end")
    parser.add_argument("--jobs", type=int, default=1, help="how many scenarios run at the same time (1)")
    parser.add_argument("--limit", type=int, metavar="SECONDS",
                        help="give up after this time, with the logs of what is still running; what has not begun fails")
    parser.add_argument("--logs", type=Path, help="where the logs of a scenario go that fails")
    parser.add_argument("--verbose", action="store_true", help="print every step; one scenario alone does so anyway")
    parser.add_argument("--list", action="store_true", help="only print the scenarios")
    given = parser.parse_args()

    known = {one[0]: one for one in scenarios.ALL}
    if given.list:
        for number, title, *_ in scenarios.ALL:
            print(f"{number:2}  {title}")
        return 0
    if unknown := [str(number) for number in given.numbers if number not in known]:
        parser.error(f"there is no scenario {', '.join(unknown)}")
    chosen = [known[number] for number in dict.fromkeys(given.numbers)] or scenarios.ALL

    run = secrets.token_hex(3)
    logs = given.logs or Path(tempfile.gettempdir()) / f"hereabouts-e2e-{run}"
    image = given.image or f"hereabouts-e2e-{run}"
    for one in ending_signals():
        signal.signal(one, interrupt)
    began = time.monotonic()
    deadline = None if given.limit is None else began + given.limit
    runner = Runner(run, image, logs, given.verbose or len(chosen) == 1, deadline)
    try:
        # First of all, or a Docker that does not answer would look like an image that is not there.
        arch = docker("version", "--format", "{{.Server.Arch}}")
    except KeyboardInterrupt:
        return 130
    except Failed as failure:
        runner.say(failure)
        return 1
    passed = []
    try:
        if not given.image:
            runner.say("building the image")
            build(image, arch)
        elif not has_image(image):
            raise Failed(f"there is no image {image} here")
        for helper in (PYTHON, NGINX_PROXY):
            if not has_image(helper):
                runner.say(f"pulling {helper.split('@')[0]}")
                docker("pull", "--quiet", helper, timeout=600)
        runner.say(f"run {run}: {len(chosen)} scenarios with {image}")
        # The longest ones first, so that none of them is left over at the end.
        order = sorted(chosen, key=lambda one: -one[2])
        with ThreadPoolExecutor(max(1, given.jobs)) as pool:
            running = [pool.submit(runner.play, one) for one in order]
            try:
                passed = [one.result() for one in running]
            except KeyboardInterrupt:
                clean_up_in_peace()
                runner.stop.set()
                runner.say("interrupted; removing the containers")
                raise
    except KeyboardInterrupt:
        return 130
    except (Failed, subprocess.SubprocessError) as failure:
        runner.say(failure)
        return 1
    finally:
        # Once more, in case something was made while its scenario was already being cleaned up.
        clean_up_in_peace()
        left = remove_everything(f"{RUN_LABEL}={run}")
        if not given.image and has_image(image):
            try:
                docker("image", "rm", image)
            except Failed as failure:
                left.append(str(failure))
        for problem in left:
            runner.say(f"cleaning up: {problem}")
    failed = passed.count(False)
    runner.say(f"{len(passed) - failed} of {len(passed)} scenarios passed in {time.monotonic() - began:.0f} s")
    if failed:
        runner.say(f"the logs are in {logs}")
    return 1 if failed or left else 0


if __name__ == "__main__":
    sys.exit(main())
