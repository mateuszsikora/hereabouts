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
  -e VIRTUAL_HOST=dashboard.server-a.example.lan \
  hereabouts
```

- `VIRTUAL_HOST` is the address of the dashboard, and the name has to lead to this server, like the names of your other services. It needs a name of its own, without a `VIRTUAL_PATH`.
- `VIRTUAL_PORT` is not needed: the image exposes one port, 8080.
- The other variables, such as `SERVER_NAME` and `DEFAULT_SCHEME`, are in the table of spec §8.1.

Open the address. The page shows the services of this server: the containers with a `VIRTUAL_HOST` or `VIRTUAL_HOST_MULTIPORTS`, except the dashboard itself and those with the label `hereabouts.hide=true` (spec §2.1). A container whose `VIRTUAL_HOST_MULTIPORTS` cannot be read is missing too, and the log names it.

When the page does not come, `docker logs hereabouts` says what is wrong with the configuration.

## Health

Docker asks the program every 30 seconds whether it answers, so `docker ps` says `healthy` about 30 seconds after the start. Healthy means that the program answers, nothing more: it also stays healthy when it cannot read Docker, and the page then has a warning.

`docker exec hereabouts /hereabouts healthcheck` asks at once. Without an answer it says why and exits with 1.

## Root and docker.sock

**Whoever can use `docker.sock` controls the whole host.** Docker can start a container that reads and changes every file of the machine. So the dashboard, like every container with this mount, nginx-proxy included, has to be trusted as much as a program that runs as root on the host. The dashboard only reads: it asks Docker for the list of containers, their details and the name of the machine, and it follows the events that Docker reports. But Docker does not enforce that.

The `:ro` of the mount changes nothing about it. It protects the file of the socket from being replaced, not Docker from what is sent through it.

The program runs as root in its container, like nginx-proxy. The socket belongs to root and the group `docker`, and that group has a different number on every host, so no other user in the image would fit everywhere.
