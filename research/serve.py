"""Local static server for the frontend smoke test: like `python -m http.server`, but with a listen backlog
large enough for the four browser contexts the smoke test opens at once.

The stdlib HTTPServer sets request_queue_size = 5 (socketserver.TCPServer); with a handful of pages loading a
1.5 MB data.json and dozens of scripts at the same moment the kernel refuses connections that do not fit the
queue (net::ERR_CONNECTION_REFUSED), which made the smoke test fail at random. Serves only; no caching, no logs.

    python research/serve.py 8798 site/dist
"""
import functools
import http.server
import socketserver
import sys


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 256
    daemon_threads = True


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):   # the smoke test does not need the request log
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8798
    directory = sys.argv[2] if len(sys.argv) > 2 else 'site/dist'
    handler = functools.partial(Quiet, directory=directory)
    with Server(('127.0.0.1', port), handler) as httpd:
        httpd.serve_forever()


if __name__ == '__main__':
    main()
