# Recorded answers of Docker

The JSON files are what Docker Engine 29.10.2 (API 1.57) answered on 2026-12-30, indented by `python3 -m json.tool` and otherwise unchanged. The tests of `docker/` read them.

| File | Request |
|---|---|
| `containers.json` | `GET /containers/json?all=1` |
| `inspect-<name>.json` | `GET /containers/<name>/json` |

The containers are invented: `gallery` and `database` from `compose.yaml`, and `wiki` from `record.sh`. `hunter2` is there on purpose: a test checks that it goes nowhere.

## Recording them again

Every release does it, because paths without a version return the newest shape of the API: the workflow "Prepare release" runs this script, and the changes are in the pull request that it opens. By hand, the same:

```sh
docker/testdata/record.sh
```

It needs Docker and Python 3. It starts the newest Docker Engine in a privileged container of its own, `hereabouts-fixture-engine`, creates the containers in there, writes the files, and removes the engine again. It also writes the version of that engine and the date into this file. The containers of your machine are not touched and cannot get into the answers. The images `docker:dind` and, inside the engine, `busybox:stable` are downloaded; `docker rmi docker:dind` removes the first one.

## What to look at

- **The shape.** IDs, times and names that Docker makes up change every time. Look at fields that are new, gone or of another type. `blood test` says whether the program can still read the answers. In the pull request of a release, CI runs it.
- **Private data**, when you recorded by hand: an answer has host names, paths, IDs and addresses in it, so read every file in full before you commit it. The containers have no network, so there should be no address at all. A recording from the workflow was made on a machine of GitHub, which has nothing private of ours.
