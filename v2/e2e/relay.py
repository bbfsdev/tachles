"""TCP relay :8000 -> host:port (argv[1]): lets a scenario reach the keeper's bot side, which is on an internal network."""
import socket
import sys
import threading

host, _, port = sys.argv[1].partition(":")


def pipe(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:  # shutdown, not just close: the other side must see the end (the keeper ends a reply by closing)
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()


srv = socket.create_server(("", 8000))
while True:
    c, _ = srv.accept()
    try:
        u = socket.create_connection((host, int(port)), timeout=10)
        u.settimeout(None)
    except OSError:
        c.close()
        continue
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
