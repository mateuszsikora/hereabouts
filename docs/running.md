# Running hereabouts

How to run the image on one server. What the dashboard does with the variables and labels is in [spec.md](spec.md), sections 2 and 8.

## Build the image

There is no published image yet (#15). Build one from the root of the repository:

```sh
docker buildx build -f image/Dockerfile --platform linux/arm64 -t hereabouts --load .
```

`linux/arm64` is for 64-bit ARM, such as a Raspberry Pi 4 with a 64-bit system, and `linux/amd64` for Intel and AMD. There is no image for 32-bit ARM. The build does not run on a Raspberry Pi 4 itself, nor on an amd64 machine without AVX2, because the compiler needs a newer processor than the finished program. Build on another machine and copy the image over:

```sh
docker save hereabouts | ssh server-a docker load
```

## Start it

nginx-proxy has to run already, on a Docker network that the dashboard joins too. Here the network is called `proxy`:

```sh
docker run --detach --name hereabouts --restart unless-stopped \
  --network proxy \
  -v /var/run/docker.sock:/var/run/docker.sock:ro \
  -v hereabouts:/data \
  -e VIRTUAL_HOST=dashboard.server-a.example.lan \
  hereabouts
```

- `VIRTUAL_HOST` is the address of the dashboard, and the name has to lead to this server, like the names of your other services. It needs a name of its own, without a `VIRTUAL_PATH`.
- `VIRTUAL_PORT` is not needed: the image exposes one port, 8080.
- The other variables, such as `SERVER_NAME` and `DEFAULT_SCHEME`, are in the table of spec §8.1.

Open the address. The page shows the services of every server that the dashboard knows, at first only of this one: the containers with a `VIRTUAL_HOST` or `VIRTUAL_HOST_MULTIPORTS`, except the dashboard itself and those with the label `hereabouts.hide=true` (spec §2.1). A container whose `VIRTUAL_HOST_MULTIPORTS` cannot be read is missing too, and the log names it.

When the page does not come, `docker logs hereabouts` says what is wrong with the configuration.

## Health

Docker asks the program every 30 seconds whether it answers, so `docker ps` says `healthy` about 30 seconds after the start. Healthy means that the program answers, nothing more: it also stays healthy when it cannot read Docker, and the page then has a warning.

`docker exec hereabouts /hereabouts healthcheck` asks at once. Without an answer it says why and exits with 1.

## What it keeps

The dashboard keeps its ID and the addresses of other dashboards in `/data/state.json`. `-v hereabouts:/data` puts that into a volume, so a new container is still the same server for the others. Without it, every new container is a new server that knows nobody.

- **Mount a directory or a volume at `/data`, never the single file.** The file is replaced as a whole, so that a power cut cannot leave half of it, and a mounted file cannot be replaced. The program stops at once then and says so.
- Two dashboards must not share a volume.
- When the file cannot be written, for example because the disk is full, the dashboard goes on. The page has a warning, and the log says why. Solve that and restart the container: the warning stays until the file is written again, and that happens at a start or when an address changes.
- A file that cannot be read is kept as `state.json.corrupt`, and the dashboard starts as a new server.
- With `--read-only`, the container also needs `--tmpfs /run`, or `tmpfs: /run` in Compose. Otherwise the subcommands `forget` and `debug` do not work.

## Connect it to other dashboards

Type the address of another dashboard into the form below the list. It is asked at once, the page says what came of it, and an address that works is kept in `/data/state.json`. The form needs the `Origin` header of the browser, so nothing in front of the dashboard may set `Referrer-Policy: no-referrer`.

Instead of the form, or in addition to it, `PEERS` has the addresses of other dashboards, separated by commas:

```sh
-e PEERS=http://dashboard.server-b.example.lan,http://dashboard.server-c.example.lan
```

- One address is enough. The dashboards tell each other about the rest, and it is also enough when only one of two servers knows the address of the other.
- The same `PEERS` may be used on all servers. A dashboard recognises its own address and skips it.
- The names have to be known inside the container. `.local` names do not work, and sometimes the container needs `--dns`.
- The log has a line when a dashboard answers for the first time, when it stops and when it comes back.

## Forget an address

```sh
docker exec hereabouts /hereabouts forget dashboard.server-b.example.lan
```

This removes the address of another dashboard that was added in the page. For an address from `PEERS`, change `PEERS` instead. One that came from another server disappears by itself, 7 days after that server was last heard of.

## What it knows about other servers

```sh
docker exec hereabouts /hereabouts debug
```

This prints the ID and the address of the dashboard, every server it has heard of, and every address it sends to with the last outcome. An address is "not tried yet" when the dashboard has a better one for the same server.

The same list as other dashboards get it, from any machine in the network:

```sh
curl -s http://dashboard.server-a.example.lan/api/v1/exchange \
  -H 'Content-Type: application/json' \
  -d '{"protocol":1,"from":"00000000000000000000000000000000","servers":[]}'
```

An answer with `301` means that nginx-proxy sends everybody to `https`. Dashboards talk over `http`, so set `HTTPS_METHOD=noredirect` on the container of the dashboard.

## Root and docker.sock

**Whoever can use `docker.sock` controls the whole host.** Docker can start a container that reads and changes every file of the machine. So the dashboard, like every container with this mount, nginx-proxy included, has to be trusted as much as a program that runs as root on the host. The dashboard only reads: it asks Docker for the list of containers, their details and the name of the machine, and it follows the events that Docker reports. But Docker does not enforce that.

The `:ro` of the mount changes nothing about it. It protects the file of the socket from being replaced, not Docker from what is sent through it.

The program runs as root in its container, like nginx-proxy. The socket belongs to root and the group `docker`, and that group has a different number on every host, so no other user in the image would fit everywhere.
