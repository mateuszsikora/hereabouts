# Recorded answers of Docker

The JSON files are what Docker Engine 29.10.2 (API 1.57) answered on 2026-12-30, indented by `python3 -m json.tool` and otherwise unchanged. The tests of `docker/` read them.

| File | Request |
|---|---|
| `containers.json` | `GET /containers/json?all=1` |
| `inspect-<name>.json` | `GET /containers/<name>/json` |

The containers are invented: `gallery` and `database` from `compose.yaml`, and `wiki` from `record.sh`. `hunter2` is there on purpose: a test checks that it goes nowhere.

## Recording them again

**Before every release**, because paths without a version return the newest shape of the API:

```sh
docker/testdata/record.sh
```

It needs Docker and Python 3. It starts the newest Docker Engine in a privileged container of its own, `hereabouts-fixture-engine`, creates the containers in there, writes the files, and removes the engine again. The containers of your machine are not touched and cannot get into the answers. The images `docker:dind` and, inside the engine, `busybox:stable` are downloaded; `docker rmi docker:dind` removes the first one.

Then:

1. Read every file in full before you commit it. An answer has host names, paths, IDs and addresses in it. The containers have no network, so there should be no address at all.
2. Write the new version and the date into this file. The script prints the version.
3. Run `blood test`.
