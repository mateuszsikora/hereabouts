# hereabouts

hereabouts is a dashboard for the services behind nginx-proxy on a few servers in one local network: every server runs one, and each of them shows the services of all.

![The page with four servers. Two are available, one was last seen 30 minutes ago and one is offline. Below them are the services of the first two servers, each with its state and address.](docs/screenshot.png)

## Who it is for

You run [nginx-proxy](https://github.com/nginx-proxy/nginx-proxy) on one or more servers, and everybody in your local network may see what runs there. The servers are 64-bit, ARM or Intel and AMD: `docker version --format '{{.Server.Arch}}'` says `arm64` or `amd64`.

**There is no login. Do not put it on the internet.** When nginx-proxy on a server can be reached from the internet, so can the dashboard behind it, even if its name is not in public DNS. Then do not run it on that server.

## Quick start

> **Until version 0.1.0 is released, the commands below find no image to download.** [Build it and copy it to your servers](docs/running.md#build-the-image) first; that needs Git, Docker and SSH. The commands are then the same as after the release.
>
> While the repository is private, its images are too. To download one, [log in](docs/running.md#log-in-to-download) on each server first.

The two servers here are `server-a` and `server-b`. Each dashboard gets a name of its own, here `dashboard.server-a.example.lan` and `dashboard.server-b.example.lan`. Replace them with names that lead to your servers, in the same way as the names of your other services.

### 1. Find the network of nginx-proxy

On each server:

```sh
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Networks}}'
```

The last column of the line with nginx-proxy is the network that the dashboard has to join. It is `proxy` in the commands below. Replace it with yours, which can be another one on every server. If nginx-proxy has several, take any of them that is not internal, because the dashboard has to reach the other servers.

If the network is called `bridge` or `host`, leave out the line `--network proxy` instead. With Compose, leave out the block `networks` and write `network_mode: bridge` below `restart`.

### 2. The first server

On `server-a`, either with `docker run`:

```sh
docker run --detach --name hereabouts --restart unless-stopped \
  --network proxy \
  -v /var/run/docker.sock:/var/run/docker.sock:ro \
  -v hereabouts:/data \
  -e VIRTUAL_HOST=dashboard.server-a.example.lan \
  ghcr.io/mateuszsikora/hereabouts
```

or with Compose. Put this into a `compose.yaml` in a new directory and run `docker compose up -d` there:

```yaml
services:
  hereabouts:
    image: ghcr.io/mateuszsikora/hereabouts
    container_name: hereabouts
    restart: unless-stopped
    environment:
      VIRTUAL_HOST: dashboard.server-a.example.lan
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
      - hereabouts:/data

networks:
  default:
    external: true
    name: proxy # the network of nginx-proxy

volumes:
  hereabouts:
```

**What you should see:** after a few seconds, <http://dashboard.server-a.example.lan> shows `server-a` with its services, the containers that have a `VIRTUAL_HOST`. The dashboard itself is not on the list.

### 3. The second server

On `server-b`, the same with its own name, and with the address of the first dashboard in `PEERS`:

```sh
docker run --detach --name hereabouts --restart unless-stopped \
  --network proxy \
  -v /var/run/docker.sock:/var/run/docker.sock:ro \
  -v hereabouts:/data \
  -e VIRTUAL_HOST=dashboard.server-b.example.lan \
  -e PEERS=http://dashboard.server-a.example.lan \
  ghcr.io/mateuszsikora/hereabouts
```

With Compose, take the file of step 2 with the network of this server, as in step 1, and replace `environment` with this:

```yaml
    environment:
      VIRTUAL_HOST: dashboard.server-b.example.lan
      PEERS: http://dashboard.server-a.example.lan
```

**What you should see:** after a few seconds, <http://dashboard.server-b.example.lan> shows both servers, and so does <http://dashboard.server-a.example.lan>. Nothing had to change on `server-a`. If one of them is missing, look at [When something does not work](#when-something-does-not-work).

Every further server is the same as the second one. Instead of using `PEERS` you can also type the address of another dashboard into the form at the end of the page.

### Change or remove it

To change a setting, remove the container with `docker rm -f hereabouts` and run the command again with the new value. With Compose, change the file and run `docker compose up -d`. What the dashboard remembers is in a volume and stays. [How to update to a new version](docs/running.md#update).

This removes everything, the volume and the image included:

```sh
docker rm -f hereabouts
docker volume rm hereabouts
docker image rm ghcr.io/mateuszsikora/hereabouts
```

With Compose, run this in the directory of the file instead, and then delete the file:

```sh
docker compose down --volumes --rmi all
```

The other dashboards show a removed server as offline after an hour and forget it after 7 days. Take its address out of their `PEERS`, and [forget](#when-something-does-not-work) one that was added on a page.

## How it finds services

The dashboard reads the variables that nginx-proxy uses too, so your services usually need no change. These variables and labels count on the container of a service:

| On the container | Effect |
|---|---|
| `VIRTUAL_HOST` | one address per name, separated by commas |
| `VIRTUAL_PATH` | added to every address |
| `VIRTUAL_HOST_MULTIPORTS` | one address per host and path. It replaces `VIRTUAL_HOST` and `VIRTUAL_PATH` completely |
| `LETSENCRYPT_HOST` | `https` for the names listed in it |
| `CERT_NAME` | `https` for all names of the container |
| `HTTPS_METHOD=nohttps` | `http`, whatever else would say `https` |
| label `hereabouts.hide=true` | the container is not shown |
| label `hereabouts.name=…` | the name on the list. Without it, that is the name of the Compose service or of the container |

Docker sets a label only when it creates a container. So to hide or rename a service, create its container again: with `docker run`, remove it and run its command with one more option, such as `--label hereabouts.name=Photos`. With Compose, add this to the service and run `docker compose up -d`:

```yaml
    labels:
      hereabouts.name: Photos
```

To hide it, the line is `hereabouts.hide: "true"`.

The states `healthy` and `unhealthy` come from the health check of a container. One without a health check is `running`. A stopped container stays on the list until it is removed. A name with a wildcard or a regular expression is shown as text, because it cannot be a link. All details are in [spec §2](docs/spec.md#2-services).

## Settings

These are variables on the container of the dashboard:

| Variable | Default | Meaning |
|---|---|---|
| `VIRTUAL_HOST` | required unless `SERVER_URL` is set | the address of this dashboard; the first name counts |
| `SERVER_URL` | `http://` and the first name of `VIRTUAL_HOST` | the address of this dashboard, when it is not the first name of `VIRTUAL_HOST`, for example because that is a wildcard |
| `SERVER_NAME` | the host name of the machine | the name of this server on the list |
| `DEFAULT_SCHEME` | `http` | `http` or `https`: the scheme of links to services that do not say it themselves |
| `PEERS` | empty | addresses of other dashboards, separated by commas |

Theme and design are not here: every visitor chooses them on the page, under Settings.

## How servers find each other

One address is enough: a new dashboard needs to know only one of the others. The dashboards pass their lists on, so everybody soon knows everybody. A connection in one direction is enough: when only one of two servers can reach the other, both still get both lists.

| What happens | When you see it |
|---|---|
| a service changes on the server whose page is open | within about 10 seconds |
| a service changes on another server | after about 40 seconds. A change has to last 30 seconds before others hear of it, so that a restart does not show. While changes go on, it takes up to 2 minutes |
| the same, but that server cannot reach yours | up to 5 minutes later |
| a server is switched off | after 15 minutes the page says when it was last seen, after an hour that it is offline. After 7 days it is forgotten |

When your server hears of another one only through a third, it can notice 5 minutes later that the other one is off, and 5 more for each further server in between.

## When something does not work

Two commands say most of it:

```sh
docker logs hereabouts
docker exec hereabouts /hereabouts debug
```

The log says why the dashboard did not start. `debug` shows every server that this dashboard knows, every address that it sends to, and what came of the last attempt. [What the words mean](docs/running.md#what-it-knows-about-other-servers).

**The page does not come**

- nginx answers `502` or `503`: in the first seconds that is normal. After that, the dashboard does not run, and the log says why, or it is not in the network that [step 1](#1-find-the-network-of-nginx-proxy) tells you, or its `VIRTUAL_HOST` is not the name that you opened.
- The log says that `/data/state.json` is mounted as a single file, or that it is a directory: your `-v` names the file. Mount a volume or a directory at `/data` instead, as in `-v hereabouts:/data`.

**Another server is missing**

Run the two commands on the server that has the address of the other one, in the quick start `server-b`. First compare that address with the name of the other dashboard, letter by letter: a typing mistake can be behind most of these messages. If it is wrong in `PEERS`, [change the setting](#change-or-remove-it). After a repair on the other server, run `docker restart hereabouts` on this one, or wait up to 5 minutes: it tries an address that failed only that often.

- `unreachable: the name does not resolve`: the container does not find the name, even if your browser does. Names that end in `.local` do not work. For others the container may need the DNS server of your network, with `--dns` or in Compose with `dns:`. [How to test and set it](docs/running.md#names-in-the-container).
- `unreachable`, with another reason: the other server is off, a firewall is in between, or the name leads to a wrong address. If you have set `--dns` or `dns:`, the DNS server there may not answer.
- `redirects to https`: the other dashboard has a certificate, and nginx-proxy sends everybody to `https`, but dashboards talk over `http`. Set `HTTPS_METHOD=noredirect` on the container of that dashboard.
- `something answers, but it is not a dashboard`: nginx-proxy answers, but has no dashboard with this name. That is normal when the other dashboard has just started, and within 5 minutes `debug` says `ok`. Otherwise, use the name of the dashboard and not an IP address. If the name is right, it leads to the wrong server, or that dashboard does not run or is not in the right network ([step 1](#1-find-the-network-of-nginx-proxy)).
- Only one direction works, for example because of a firewall: add the address on the side that can reach the other one, in `PEERS` or on the page. That is enough for both.

**A service is missing or its link is wrong**

Every dashboard describes only the services of its own server. So look at the log and change the settings on the server where the service runs, whichever page you see it on.

- The service is not there: its container has neither `VIRTUAL_HOST` nor `VIRTUAL_HOST_MULTIPORTS`, or it has the label `hereabouts.hide=true`. When `VIRTUAL_HOST_MULTIPORTS` cannot be read, the log says so.
- The link has `http` instead of `https`: the certificate is set up in a way that the variables of the container do not show. Set `DEFAULT_SCHEME=https` on the dashboard of that server. `HTTPS_METHOD=nohttps` on a service keeps that one at `http`.
- The link has no port: nginx-proxy listens on another port than 80 and 443, for example with `8080:80`. That is not supported yet, and the links are wrong.

**An address was added by mistake**

- In `PEERS`: [change the setting](#change-or-remove-it). The page does not show such an address, only the log and `debug` do.
- On the page: the form keeps an address only when a dashboard answers there, so a mistyped one was usually not added. This removes one that was:

  ```sh
  docker exec hereabouts /hereabouts forget dashboard.server-b.example.lan
  ```

  If the answer says that the address "was learned from another server", the dashboards know each other by now, and the server stays on the list as long as its dashboard runs. Remove that dashboard, and it disappears after 7 days.

**The page shows a warning**

- "Several dashboards run with the address …": two servers have the same `VIRTUAL_HOST` or `SERVER_URL`. Give all but one of them another name, and create their containers again.
- "Another server … had the ID of this one": the disk or the volume of a server was copied, for example with an SD card. The dashboard has already given itself a new ID. Make sure that every dashboard has a volume and an address of its own, then run `docker restart hereabouts` on the server with the warning.

**Less common**

- The "Add" form answers that an address can only be added on the page itself: something sets `Referrer-Policy: no-referrer`, for example a file in `vhost.d` of nginx-proxy. Remove it for the dashboard, or use `same-origin`.
- `forget` and `debug` say that hereabouts is not running, although it is: a container with `--read-only` also needs `--tmpfs /run`, or `tmpfs: /run` in Compose.

## Security

- **Whoever can use `docker.sock` controls the whole server.** The dashboard needs it to see your containers, and it only reads, but Docker does not enforce that, and `:ro` does not either. nginx-proxy has the same access. [More about it](docs/running.md#root-and-dockersock).
- **It runs as root in its container**, like nginx-proxy: the group that may use `docker.sock` has another number on every server.
- **Anyone in your network** can see the list, add an address, and send the dashboards invented servers or replace the entry of a real one. They cannot start, stop or change containers through it.
- **What leaves a server:** its name, its address and a random ID, and the names, addresses and states of its services. Other variables of your containers, such as passwords, are never sent, shown or logged. The page loads nothing from the internet.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) says how to build, test and send a change. [docs/spec.md](docs/spec.md) describes what the program does and why, and [docs/running.md](docs/running.md) has more about running it.

hereabouts is under the [MIT licence](LICENSE).
