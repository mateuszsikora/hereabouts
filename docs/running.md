# Running hereabouts

What the [README](../README.md) has no room for. The quick start and the most common problems are there; what the dashboard does with the variables and labels is in [spec.md](spec.md), sections 2 and 8.

## Build the image

You need this only to run a change of your own. Otherwise Docker downloads the image. Build it on one computer, under the name that the quick start uses, and copy it to the servers. The computer needs Git, Docker with buildx, and SSH to every server, with a user there who may use Docker. Its processor has to be newer than the ones that the finished program runs on: an Apple Silicon Mac, a Raspberry Pi 5, or Intel and AMD with AVX2. A Raspberry Pi 4 cannot build the image, only run it.

1. Ask each server for its processor:

   ```sh
   docker version --format '{{.Server.Arch}}'
   ```

   There are images for `arm64`, such as a Raspberry Pi 4 with a 64-bit system, and for `amd64`, which is Intel and AMD. There is none for 32-bit ARM.

2. Get the code, and make your change in it:

   ```sh
   git clone https://github.com/mateuszsikora/hereabouts.git
   cd hereabouts
   ```

3. Build. For `amd64`, write `linux/amd64`. The first time takes some minutes:

   ```sh
   docker buildx build -f image/Dockerfile --platform linux/arm64 -t ghcr.io/mateuszsikora/hereabouts --load .
   ```

4. Copy it to every server with that processor:

   ```sh
   docker save ghcr.io/mateuszsikora/hereabouts | ssh server-a docker load
   ```

If your servers have different processors, build and copy for one kind first and then for the other. Both images have the same name, so the second build takes the place of the first on your computer.

## Log in to download

While the repository is private, its images are private too, and Docker has to log in, once on every server:

1. On GitHub, open Settings, Developer settings, Personal access tokens, **Tokens (classic)**, and generate a token with the scope `read:packages` and nothing else. The registry does not take the fine-grained ones. The account needs access to the repository.
2. On the server, with your GitHub name. Paste the token when Docker asks for the password:

   ```sh
   docker login ghcr.io --username someone
   ```

- Log in as the user who downloads. If you write `sudo docker`, write `sudo docker login` too.
- Docker keeps the token, usually readable in `~/.docker/config.json`. So use a token that can do nothing else, and delete it on GitHub when you do not need it any more.
- When the token has expired, only downloads fail. A dashboard that runs goes on, also after a restart.

## The container

[The quick start](../README.md#quick-start) has the command and the Compose file. About them:

- The dashboard has to be in a network that nginx-proxy is in too. When nginx-proxy uses the network of the machine, `host`, the dashboard belongs in `bridge`. No port has to be published.
- `VIRTUAL_HOST` is the address of the dashboard, and the name has to lead to this server, like the names of your other services. It needs a name of its own, without a `VIRTUAL_PATH`.
- `VIRTUAL_PORT` is not needed: the image exposes one port, 8080.
- When the configuration is wrong, the program stops at once, and `docker logs hereabouts` says what to change.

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

## Update

The first line of this says which version runs:

```sh
docker exec hereabouts /hereabouts debug
```

The name of an image can end with a tag, as in `ghcr.io/mateuszsikora/hereabouts:0.1`:

| Tag | What you get |
|---|---|
| none, or `latest` | the highest release |
| `0.1` | the highest of 0.1.0, 0.1.1, 0.1.2 and so on |
| `0.1.0` | this release |
| `0.1.0-rc.1` | this pre-release. The other tags never lead to one |

Docker downloads a tag only once. So for an update download it again, and then create the container again. With `docker run`, use the command that you started it with after these two:

```sh
docker pull ghcr.io/mateuszsikora/hereabouts
docker rm -f hereabouts
```

With Compose, in the directory of the file:

```sh
docker compose pull
docker compose up -d
```

For another tag, change it in your command or in the file. The image that Docker downloads does not have a change of your own. To keep one, merge the new version into it with Git, [build and copy the image](#build-the-image) again, and create the container again without the `pull`, which would put the release in its place.

- The ID and the addresses are in the volume and stay ([What it keeps](#what-it-keeps)), so for the others it is still the same server. Without a volume it becomes a new one.
- To go back, use the tag of the older version. When the file in the volume has a format that the older version does not know, that one does not start and says so. It leaves the file as it is, so the newer version works again.

## Which versions work together

Dashboards talk to each other in a format with a number, the `protocol`. **Versions with the same `protocol` work together**, so you can update one server after the other, in any order. Every version so far has `protocol` 1.

Two dashboards with different numbers exchange nothing. Each of them goes on with all others that have its own number, and `debug` says `a dashboard with an incompatible version` below the address of the other one. Update the older one.

The answer of a running dashboard begins with its number. [The request for it](#what-it-knows-about-other-servers) is below.

## Connect it to other dashboards

The form at the end of the page asks the typed address at once and says what came of it. An address that works is kept in `/data/state.json`. The form needs the `Origin` header of the browser, so nothing in front of the dashboard may set `Referrer-Policy: no-referrer`.

`PEERS` has the addresses of other dashboards, separated by commas:

```sh
-e PEERS=http://dashboard.server-b.example.lan,http://dashboard.server-c.example.lan
```

- The same `PEERS` may be used on all servers. A dashboard recognises its own address and skips it.
- Behind nginx-proxy the address is a name, not an IP address: nginx-proxy finds the dashboard by the name.
- The log has a line when a dashboard answers for the first time, when it stops and when it comes back.

## Names in the container

A dashboard looks up the names of the others inside its container. That can fail although the same name works in your browser or in a shell on the server. This asks from inside, with the network and the DNS settings of the running dashboard:

```sh
docker run --rm --network container:hereabouts alpine wget -qO- http://dashboard.server-a.example.lan/healthz
```

Run it on the server that cannot find the other one, with the address of the other one. It prints `ok` when everything is right, and `bad address` when the name is not found. Then:

- Compare the name with the `VIRTUAL_HOST` of the other dashboard. A typing mistake looks the same.
- Names that end in `.local` do not work. They come from Bonjour, which containers do not have.
- Do not count on `/etc/hosts` of the server. Containers usually do not see it.
- Find the DNS server that knows the name. That is where you have set up the names of your services, often the router or a Pi-hole. Try its address, here `192.0.2.53`, before you change anything:

  ```sh
  docker run --rm --dns 192.0.2.53 alpine wget -qO- http://dashboard.server-a.example.lan/healthz
  ```

  If this prints `ok`, create the container of the dashboard again with `--dns` and that address, or in Compose with this in the service:

  ```yaml
      dns: 192.0.2.53
  ```

- Or give the container the name itself, with the IP address of the other server: `--add-host dashboard.server-a.example.lan:192.0.2.10`, or in Compose:

  ```yaml
      extra_hosts:
        - dashboard.server-a.example.lan:192.0.2.10
  ```

- Some DNS servers have an IPv4 address for a name, but answer that the name does not exist when they are asked for an IPv6 address. Then the dashboard does not find it, and neither do other programs that use musl, such as those of Alpine. dnsmasq does this when it has both `local=/example.lan/` and `address=/server-a.example.lan/192.0.2.10`. `host-record=dashboard.server-a.example.lan,192.0.2.10` instead of `address=` helps, and so does `--add-host`.

## Forget an address

```sh
docker exec hereabouts /hereabouts forget dashboard.server-b.example.lan
```

This removes the address of another dashboard that was added in the page. For an address from `PEERS`, change `PEERS` instead. One that came from another server disappears by itself, 7 days after that server was last heard of. A dashboard that was added in the page is usually known in that way too. Then the answer has a second line, "was learned from another server", and the server stays on the list as long as its dashboard runs. For an address that was never added in the page, `forget` changes nothing and says where the address comes from, or that it is "not an address that was added here".

## What it knows about other servers

```sh
docker exec hereabouts /hereabouts debug
```

This prints the ID and the address of the dashboard, every server it has heard of, and every address it sends to with the last outcome.

- `last rise` is when the last news from that server came, directly or through another one. Without any for 15 minutes a server is `stale`, and after an hour `dead`, which the page calls offline.
- `bytes` is the size of what that server says about itself. Above 64 KiB, services are left out for the others.
- `from` says how the dashboard got an address: `PEERS`, `manual` for one that was added in the page, `learned` for one that came from another server.
- An address is `not tried yet` when the dashboard has a better one for the same server.
- Times are in UTC. The lines of the log have no time; `docker logs --timestamps hereabouts` adds it. The log keeps old lines, so for the present state look at `debug`.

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
