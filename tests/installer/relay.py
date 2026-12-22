"""Tiny TCP relay used in place of a real tunnel."""
import os, socket, sys, threading

local, target, pidfile = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
server = socket.create_server(("127.0.0.1", local))
server.settimeout(60)
open(pidfile, "w").write(str(os.getpid()))


def pipe(a, b):
    while data := a.recv(4096):
        b.sendall(data)
    b.shutdown(socket.SHUT_WR)


while True:
    client, _ = server.accept()
    upstream = socket.create_connection(("127.0.0.1", target))
    for pair in ((client, upstream), (upstream, client)):
        threading.Thread(target=pipe, args=pair, daemon=True).start()
