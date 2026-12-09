"""Verify the live reflector and monitor against each other on loopback."""
import csv
import io
import signal
import socket
import struct
import subprocess
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / "build"
MAGIC = 0x41514D32


def request(sock, seq, sent):
    sock.send(struct.pack("!IIQI", MAGIC, seq, sent, 250))
    return struct.unpack("!IIIIQI", sock.recv(128))


def main():
    with subprocess.Popen(
        [BUILD / "echo_server"], stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE, text=True,
    ) as server:
        try:
            ready = server.stderr.readline()
            if "listening" not in ready:
                raise RuntimeError(ready.strip() or "Reflector failed to start")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(2)
                sock.connect(("127.0.0.1", 9003))
                assert request(sock, 0, 100)[:4] == (MAGIC, 0, 0, 1)
                assert request(sock, 2, 300)[:4] == (MAGIC, 2, 2, 5)
                assert request(sock, 1, 200)[:4] == (MAGIC, 1, 2, 7)
            for mode in ("baseline", "feedback", "naive"):
                with subprocess.Popen(
                    [BUILD / "monitor", "127.0.0.1", f"--mode={mode}"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                ) as client:
                    try:
                        output, errors = client.communicate(timeout=1)
                    except subprocess.TimeoutExpired:
                        client.send_signal(signal.SIGINT)
                        output, errors = client.communicate(timeout=3)
                    rows = list(csv.DictReader(io.StringIO(output)))
                    assert client.returncode == 0, errors
                    assert len([row for row in rows if row["status"] == "WARMUP"]) >= 3, rows
                    print(f"{mode}: loopback replies received")
        finally:
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    main()
