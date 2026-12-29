import http.server, socket, time
for i in range(100):
    try: s = socket.create_connection(("127.0.0.1", 5432)); break
    except OSError: time.sleep(0.5)
for i in range(20): print(f"order {i} failed password=E2E-SECRET-COOKIE-VALUE")
s.sendall(b"\0\0\0\x23\0\3\0\0user\0reader\0database\0shop\0\0")  # stays there, asked for its password
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(200); self.end_headers()
http.server.HTTPServer(("127.0.0.1", 8000), H).serve_forever()
