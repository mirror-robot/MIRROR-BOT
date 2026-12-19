#!/usr/bin/env python3
"""Laptop side: talk to raspi_xo_server.py on the Raspberry Pi (default 192.168.1.11:5050). Standard library only.

    python xo_pi_client.py check                 # test everything, step by step
    python xo_pi_client.py home | pick | stop
    python xo_pi_client.py sq 4                  # move over arm square 4 (0-8)
    python xo_pi_client.py play 4                # pick a piece and place it on arm square 4
    python xo_pi_client.py ai "XO..X...."        # ask the Pi's model for the O move (board cell 0-8)
    python xo_pi_client.py playai "XO..X...."    # model picks the O move and the arm plays it
    python xo_pi_client.py seq xo_home xo_pick xo_square_4 xo_home
    python xo_pi_client.py shell                 # type commands, one per line (PING, STATUS, ...)
    python xo_pi_client.py --host 192.168.1.11 --port 5050 ...

Board string: 9 characters row by row, X, O and '.' for empty. The arm plays O, you play X.
"""
import argparse
import json
import platform
import os
import socket
import subprocess
import sys

PORT = 5050
CANDIDATE_HOSTS = ("192.168.1.11", "172.20.10.11")      # the home router, then the iPhone hotspot


def _own_network_pi():
    """<first three numbers of THIS computer's address>.11: the Pi's address on whatever network we are on."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))            # no packet is sent; it only picks our own address
            return probe.getsockname()[0].rsplit(".", 1)[0] + ".11"
    except OSError:
        return None


def find_host(candidates=CANDIDATE_HOSTS, port=PORT):
    """The Pi's address: MIRROR_PI if set, else the first candidate whose server answers (0.6 s each)."""
    forced = os.environ.get("MIRROR_PI")
    if forced:
        return forced
    for host in (_own_network_pi(),) + tuple(candidates):
        if not host:
            continue
        try:
            socket.create_connection((host, port), timeout=0.6).close()
            return host
        except OSError:
            continue
    return candidates[0]


HOST = find_host()


def ask(host, port, line, timeout=120.0):
    """Send one command, return the reply line. Raises OSError when the Pi cannot be reached."""
    with socket.create_connection((host, port), timeout=5) as conn:
        conn.settimeout(timeout)
        conn.sendall((line.strip() + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
    return data.decode("utf-8", "replace").strip()


def ping(host):
    flags = ["-n", "1", "-w", "1500"] if platform.system() == "Windows" else ["-c", "1", "-W", "2"]
    try:
        return subprocess.run(["ping", *flags, host], capture_output=True, timeout=6).returncode == 0
    except Exception:
        return False


def check(host, port):
    """Every link in the chain, in order. Returns True when all pass."""
    ok = True

    def show(good, text, hint=""):
        nonlocal ok
        ok = ok and good
        print(("  [ OK ] " if good else "  [FAIL] ") + text + ("" if good or not hint else "\n         -> " + hint))

    print(f"1. Laptop -> Pi {host}")
    show(ping(host), f"ping {host}", "same Wi-Fi? is the Pi on and is its IP really .11?")
    print(f"2. TCP to the server {host}:{port}")
    try:
        reply = ask(host, port, "PING", timeout=5)
        show(reply == "OK PONG", f"server answers: {reply!r}", "start it on the Pi: python3 raspi_xo_server.py")
    except OSError as error:
        show(False, f"cannot connect ({error})", "start it on the Pi: python3 raspi_xo_server.py")
        return False
    print("3. What the Pi reports")
    try:
        reply = ask(host, port, "STATUS", timeout=15)
        info = json.loads(reply[3:]) if reply.startswith("OK ") else {}
    except (OSError, ValueError) as error:
        show(False, f"STATUS failed ({error})")
        return False
    show(bool(info), "STATUS readable")
    show(info.get("follower_ping", False), f"Pi can ping the Follower {info.get('follower', '?')}",
         "Follower powered? joined Wi-Fi 'WE 2026'? it should print 'Follower IP 192.168.1.9'")
    show(not info.get("missing_motion_files"), "all 11 motion files present (home, pick, 9 squares)",
         "missing: " + ", ".join(info.get("missing_motion_files", [])))
    show(not info.get("busy"), "arm idle")
    print(f"   pose now: {info.get('pose')}   dry-run: {info.get('dry')}   speed: {info.get('speed_dps')} deg/s")
    if info.get("dry"):
        print("  [NOTE] the server runs with --dry: nothing is sent to the arm")
    print("4. Model")
    try:
        reply = ask(host, port, "AI X...O....", timeout=10)
        show(reply.startswith("OK "), f"AI replied {reply!r}")
    except OSError as error:
        show(False, f"AI failed ({error})")
    print("5. Follower UDP")
    print("   [ -- ] the Follower sends no reply, so this cannot be proven from here. Run:  home")
    print("          and watch its serial monitor: it prints 'target=... us' for every packet.")
    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED (see above)")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("command", nargs="+")
    args = ap.parse_args()
    cmd, rest = args.command[0].lower(), args.command[1:]

    if cmd == "check":
        sys.exit(0 if check(args.host, args.port) else 1)
    if cmd == "shell":
        print(f"Connected to {args.host}:{args.port}. Type a command (PING, STATUS, HOME, PLAY 4 ...), empty line quits.")
        while True:
            try:
                line = input("pi> ").strip()
            except EOFError:
                break
            if not line:
                break
            try:
                print(ask(args.host, args.port, line))
            except OSError as error:
                print("ERR", error)
        return
    names = {"home": "HOME", "pick": "PICK", "stop": "STOP", "status": "STATUS", "ping": "PING",
             "sq": "SQ", "play": "PLAY", "ai": "AI", "playai": "PLAYAI", "seq": "SEQ", "mid": "MID", "dance": "DANCE", "acc": "ACC"}
    if cmd not in names:
        sys.exit(f"unknown command {cmd!r}. One of: check, shell, " + ", ".join(names))
    if cmd in ("ai", "playai"):
        rest = ["".join(rest).replace(" ", ".")]      # spaces in a board string would be split by the shell
    line = " ".join([names[cmd], *rest])
    try:
        reply = ask(args.host, args.port, line)
    except OSError as error:
        sys.exit(f"Cannot reach the Pi at {args.host}:{args.port} ({error}). Run 'check' to see where it breaks.")
    print(reply)
    sys.exit(0 if reply.startswith("OK") else 1)


if __name__ == "__main__":
    main()
