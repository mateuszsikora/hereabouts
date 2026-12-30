# 0017: Publish the tested image, under the version that the program has

Status: accepted, 2026-12-30. [ADR 0018](0018-release-by-merging-and-publishing-a-draft.md) replaces what it says about the signed tag, about the introduction that a release has to have, and about when the tags of the image move.

## Problem

A signed tag starts a release. The image that people get has to be the one that passed the checks, for both architectures under one name. The program, the tag and the log must show the same version. The job that writes to the registry should be able to write nothing else, and GitHub does not protect tags in a private repository on a free plan.

## Decision

- **The checks are a workflow of their own**, `checks.yml`, which `ci.yml` and `release.yml` both call. In a release it also keeps the two images as files, after their last check. A later job loads these files and publishes them. Nothing is built again.
- **The two images meet in a registry that lives only in that job.** There they get their common name, and the result is copied to `ghcr.io` with its tags. The digest stays the same.
- **The version is in the program, and the tag has to match it.** `scripts/release.py` refuses any other tag before the checks begin. So a pre-release needs a commit in which the program calls itself `0.1.0-rc.1`, and the release after it a commit of its own.
- **The introduction is a file**, `docs/releases/<version>.md`. It comes with the pull request that sets the version, and without it there is no release.
- **The script also refuses** a tag without a signature that GitHub verified, one that is not on `main`, and a version that is released already. Every job that writes asks again, because a job can be repeated days later, when a newer version is out.
- **A version belongs to the first images that were published under it.** The image is out one job before the release on GitHub. If that last job fails, `image/publish.sh` accepts the same images again, but no others.

## Rejected alternatives

- **Building in the release job**, from the same commit. The packages of Ubuntu in the build are not pinned, so the second build can differ from the tested one.
- **Calling `ci.yml` itself.** It has the job that publishes the demo. GitHub refuses the whole call unless the caller gives the permissions of that job too, even when it would be skipped.
- **Pushing each architecture to `ghcr.io` first**, as `0.1.0-amd64` and `0.1.0-arm64`. These tags would stay there, and they would be public before anybody looked at the whole.
- **Setting the version from the tag while building.** Then the tested program on `main` and the released one would differ, and a build by hand would have no version.
- **Publishing the tested pre-release again as `0.1.0`.** It would save the second run, but that program says `0.1.0-rc.1` in its log.
- **The introduction in the message of the tag.** Nobody could read it before it is published.

## Consequences

- Every release and every pre-release is a small pull request first.
- When the release on GitHub fails for a reason that repeating does not solve, the version is lost, and the next one takes its place.
- The checks run twice for the same commit, on `main` and for the tag.
- The checks of the tag find mistakes. They do not stop somebody who may push to the repository: a tag runs the workflow and the script of its own commit.
- The demo is published only after the checks of the image too, because they are now one job for `ci.yml`.
