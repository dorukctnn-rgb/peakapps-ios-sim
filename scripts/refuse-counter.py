"""HTTPS proxy of a test Mac: tunnels everything, except the usage counter, which it refuses. python3 refuse-counter.py <port> <log>
The log holds one word per request (refused or passed), never a host: run logs of this repo are public."""
import select, socket, socketserver, sys

COUNTER = 'peak-huni.'

def note(word):
    with open(sys.argv[2], 'a') as f: f.write(word + '\n')

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            line = self.rfile.readline(4000).decode('latin1').split()
            while self.rfile.readline(8000).strip(): pass
            if len(line) < 2 or line[0] != 'CONNECT': return self.say('405 Method Not Allowed')
            host, _, port = line[1].rpartition(':')
            if host.lower().startswith(COUNTER):
                note('refused'); return self.say('403 Forbidden')
            try: far = socket.create_connection((host.strip('[]'), int(port)), 20)
            except (OSError, ValueError): return self.say('502 Bad Gateway')
            note('passed')
            with far:
                far.settimeout(None)
                self.wfile.write(b'HTTP/1.1 200 Connection established\r\n\r\n')
                pair = {self.connection: far, far: self.connection}
                while True:
                    ready = select.select(list(pair), [], [], 300)[0]
                    if not ready: return
                    for s in ready:
                        data = s.recv(65536)
                        if not data: return
                        pair[s].sendall(data)
        except OSError: pass
    def say(self, status):
        self.wfile.write(f'HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n'.encode())

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

Server(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()
