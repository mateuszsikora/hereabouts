"""What the helper containers of the scenarios run. Only the standard library, in a plain Python image.

  helper.py docker SOCKET LABEL   Docker for one server: only its containers, and only for reading
  helper.py dashboard ID ANSWER   something that other dashboards send their lists to, and that counts them
"""

import http.client
import http.server
import json
import os
import re
import socket
import socketserver
import sys
import threading
import urllib.parse

DOCKER = "/docker.sock"
# Everything that the dashboard and nginx-proxy ask. Docker accepts a version in front of each path.
READS = re.compile(r"(?:/v[\d.]+)?/(?:_ping|version|info|networks|events|containers/json|containers/[\w.-]+/json)")
FILTERED = ("/events", "/containers/json", "/networks")


class DockerConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(DOCKER)


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class OneServer(http.server.BaseHTTPRequestHandler):
    """Passes reading requests on to the real Docker, with one more filter: the label of the server."""

    label = ""

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if not READS.fullmatch(url.path):
            self.send_error(403)
            return
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path.endswith(FILTERED):
            filters = json.loads(query.get("filters") or "{}")
            # Docker knows two forms, a list and a map to true.
            filters = {key: list(values) for key, values in filters.items()}
            filters["label"] = filters.get("label", []) + [self.label]
            query["filters"] = json.dumps(filters)
        docker = DockerConnection("docker")
        try:
            docker.request("GET", f"{url.path}?{urllib.parse.urlencode(query)}")
            answer = docker.getresponse()
            self.send_response(answer.status)
            self.send_header("Content-Type", answer.getheader("Content-Type", "application/json"))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.flush()
            # The events come one by one, so nothing may wait here for a full buffer.
            while part := answer.read1(65536):
                self.wfile.write(part)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The dashboard has gone.
        finally:
            docker.close()

    def address_string(self):
        return "server"

    def log_message(self, *_):
        pass


class Counted(http.server.BaseHTTPRequestHandler):
    """Answers every message in the same way. Every `GET` says how many each ID has sent."""

    own_id = ""
    answer = ""
    counts = {}
    lock = threading.Lock()

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with self.lock:
            self.counts[message["from"]] = self.counts.get(message["from"], 0) + 1
        if self.answer == "refuse":
            self.reply(409, {"error": "unsupported protocol", "supported": [2]})
        else:
            self.reply(200, {"protocol": int(self.answer), "from": self.own_id, "servers": []})

    def do_GET(self):
        with self.lock:
            self.reply(200, self.counts)

    def reply(self, status, content):
        body = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    role, first, second = sys.argv[1:]
    if role == "docker":
        OneServer.label = second
        if os.path.exists(first):
            os.remove(first)
        UnixServer(first, OneServer).serve_forever()
    elif role == "dashboard":
        Counted.own_id, Counted.answer = first, second
        http.server.ThreadingHTTPServer(("", 8080), Counted).serve_forever()


if __name__ == "__main__":
    main()
