# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Receive local test mail and save its envelope and body."""
import json
from pathlib import Path
from socketserver import StreamRequestHandler, TCPServer
import sys


class Mail(StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        sender = None
        recipients = []
        self.wfile.write(b"220 local SMTP test sink\r\n")
        while line := self.rfile.readline(8192):
            command = line.decode("ascii").strip()
            if command.startswith(("EHLO ", "HELO ")):
                self.wfile.write(b"250 localhost\r\n")
            elif command.startswith("MAIL FROM:"):
                sender = command[len("MAIL FROM:"):].split()[0]
                recipients.clear()
                self.wfile.write(b"250 OK\r\n")
            elif command.startswith("RCPT TO:"):
                recipients.append(command[len("RCPT TO:"):].strip())
                self.wfile.write(b"250 OK\r\n")
            elif command == "DATA" and sender and recipients:
                self.wfile.write(b"354 Send message data\r\n")
                body = []
                while (line := self.rfile.readline(8192)) != b".\r\n":
                    if not line:
                        return
                    body.append(line.decode("ascii"))
                with (work / "smtp.jsonl").open("a") as log:
                    log.write(json.dumps(dict(sender=sender, recipients=recipients, body="".join(body))) + "\n")
                self.wfile.write(b"250 Stored\r\n")
            elif command == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                return
            else:
                self.wfile.write(b"502 Unknown command\r\n")


if __name__ == "__main__":
    work = Path(sys.argv[1])
    with TCPServer(("127.0.0.1", 0), Mail) as server:
        (work / "smtp-port").write_text(str(server.server_address[1]))
        server.serve_forever()
