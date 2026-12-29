# 0015: A filtered Docker socket per server in the scenarios

Status: accepted, 2026-12-29

## Problem

The scenarios with containers start several dashboards on one Docker (PLAN §5.4). Each of them is meant to be a server of its own, but all would list the same containers: those of the other servers, and those that the developer has on the machine anyway.

## Decision

Every server gets a small helper container. It has the real `docker.sock` and offers another socket, in a volume that the dashboard mounts in its place. It adds a filter for the label of the server to the lists of containers and of networks and to the events. The other few requests that it allows it passes on as they are, and all of them only read.

The services stay real containers. So the finished image talks to a real Docker, with its real events, and a test replaces a service by replacing a container.

## Rejected alternatives

- **A label filter in the dashboard**, with a variable for the label. It would be a second switch in the program that only tests use, in the function that decides which containers are shown. The scenarios would then test another path than the one that users have.
- **A made-up Docker** that answers with invented containers. It is easy to control, but it says only what we believe about Docker. The unit tests have one already.
- **A Docker in Docker per server.** It is the closest to real machines, but it needs privileged containers, a lot of memory, and the images once more in every one of them.

## Consequences

- One more container per server, with Python in it.
- The helper has the same access to Docker as a dashboard, and offers less of it.
- nginx-proxy gets the same socket in its scenario. Otherwise it would also configure itself for the containers of the developer.
- When the dashboard asks Docker for something new, the helper has to allow it.
