# Security

## Report a problem privately

Use [the private form of this repository](https://github.com/mateuszsikora/hereabouts/security/advisories/new). Only you and the maintainer see what you write there. It needs an account on GitHub. If the form does not open, write an [issue](https://github.com/mateuszsikora/hereabouts/issues) that says only that you want to report a security problem, without any details.

Say which version you use, what somebody can do, and how to repeat it. This prints the version in its first line:

```sh
docker exec hereabouts /hereabouts debug
```

The rest of its output has the names and addresses of your servers. Replace them, for example with `server-a` and `dashboard.server-a.example.lan`, in the private form too: a report can be published later.

## What is not a vulnerability

hereabouts is made for a local network in which everybody may see what runs there. These things are known and decided ([ADR 0005](docs/ADR/0005-no-login-no-remove-button-http-only.md), spec §1.3 and §1.4):

- **Anyone on the local network can add or change entries.** There is no login. Whoever reaches a dashboard can see the list, add an address, send invented servers, and replace the entry of a real one, so that its links lead somewhere else.
- **Dashboards talk over plain HTTP.** Whoever can read or change the traffic of the network can read and change the lists.
- **The container runs as root and can use `docker.sock`.** Whoever takes over the program controls the server. [More about it](docs/running.md#root-and-dockersock).
- **A dashboard that can be reached from the internet** is open to everybody there. The [README](README.md#who-it-is-for) says not to do that.

## What is one

For example:

- a page somewhere on the internet adds an address through the browser of a visitor (spec §7.6);
- a name or an address from a container or from another server runs as a script in the page, or becomes a link that is neither `http` nor `https` (spec §7.3);
- a variable of a container that the dashboard does not need, such as a password, gets into the page, the log or a message (spec §2.6);
- somebody on the network stops the program with a request or a message, or makes it change something in Docker;
- the published image has something in it that does not come from this repository.

If you are not sure, report it privately.
