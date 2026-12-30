# 0018: Release by merging, and by publishing a draft

Status: accepted, 2026-12-30. It replaces a part of [ADR 0017](0017-publish-the-tested-image.md).

## Problem

For 0.1.0 the maintainer set the version by hand in three files, recorded the answers of Docker, and signed and pushed a tag. That tag then published everything at once: `latest` moved before anybody had started the image. A release should take as few steps as possible, and only those that need a person: choosing the version, saying yes, and trying the image.

## Decision

- **Three workflows with a click between them.** "Prepare release" opens a pull request with the new version. Merging it starts "Release", which ends with a draft. Publishing the draft starts "Publish release" (PLAN §5.5).
- **A push to `main` that raises the version is the release.** The version before the push is compared with the one after it, so a merge that leaves the version alone cannot release anything, not even a version whose release failed before.
- **The workflow makes the tag, after the checks.** It is a plain tag without a signature. What protects a release is the merge to `main` and the click on "Publish".
- **The image is published in two steps.** Before the draft it has only the tag with its full version, so it can be tried on a real Raspberry Pi 4. `X.Y` and `latest` move when the draft is published, to the same digest. When somebody has marked a full release as a pre-release on GitHub, or the other way round, nothing moves until that is corrected.
- **The introduction is optional.** With a file it is in the draft, and without one the maintainer can still write there.
- **A rehearsal is the same workflow, started by hand.** It runs none of the jobs that may write, so it cannot publish by mistake.
- **GitHub makes the commit of "Prepare release"**, through its API and not with `git push`. Then GitHub signs it for the account of the workflow, as `CONTRIBUTING.md` asks of every commit. It has no `Refs #N`, because a release has no issue; that is an exception, also for a commit that adds the introduction.
- **The newest Docker runs in a job of its own, with reading rights only.** It is a privileged container from an image that is not pinned. That job cannot use the cache of the workflows either, and the job that opens the pull request takes over only the README and the JSON files of `docker/testdata/` from it.

What ADR 0017 says about the images stays: the published ones are the files that passed the checks, and nothing is built again.

## Rejected alternatives

- **The signature of the maintainer on the tag.** It needs a key on the maintainer's machine and a command there. In a workflow the key would be a secret of the repository, and the signature would then say nothing more than the merge does.
- **Releasing whatever version on `main` has no tag yet.** A release that failed would be made up for by the next merge. But then a merge that has nothing to do with the version publishes, and nobody expects that.
- **Publishing at once after the merge, without a draft.** That is one click less, but `latest` would again move before anybody has started the image.
- **Moving `X.Y` and `latest` with a build of its own.** What people get would not be what was tried.
- **A token of a person or an app of our own**, so that the checks of the pull request start by themselves. It is one more secret that expires. Approving the runs needs only a permission of the job.
- **Leaving out checks for the pull request of the version, or for the merge.** The pull request brings new answers of Docker, and the release publishes what its own run has checked.
- **Version numbers made from the commits.** The maintainer chooses the version.

## Consequences

- The repository has to allow GitHub Actions to open pull requests.
- Everybody who may merge to `main` can start a release, and everybody who may publish a draft can finish one. While the repository is private on a free plan, GitHub has no rules for branches or tags that would add anything to that.
- The image can be downloaded under its full version before the release is published. When it is bad, it stays there, and the next version takes its place.
- A version is used up as soon as its pull request is merged. When its release fails for a reason that repeating does not solve, the next version takes its place.
- The checks run three times for a release: for the pull request, for `main`, and in the release.
- A tag that somebody pushes starts nothing.
