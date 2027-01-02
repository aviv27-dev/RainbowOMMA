#!/usr/bin/env python3
"""offline: the tests must not reach the network. Two layers:

    import offline                                  in a test file: this process can connect to this machine only, and every
                                                    other try fails and is kept in `offline.BLOCKED`
    python3 tests/offline.py tests/test_x.py …      the test and every process it starts, `python3 -I` and shell tools too:
                                                    Linux in a network namespace with only a loopback, macOS in sandbox-exec

The second proves itself first: a process started by a process must reach 127.0.0.1, and neither an outside address nor a name
server. When it can't be set up it says so and exits 3; it never runs the test unprotected. An attempt from another process is
blocked but not named: it looks like a machine without a network.
"""
import errno
import ipaddress
import os
import socket
import subprocess
import sys

BLOCKED = []
SANDBOX = """(version 1)
(allow default)
(deny network-outbound)
(allow network-outbound (remote ip "localhost:*"))
(allow network-outbound (remote unix-socket))
(deny network-outbound (literal "/private/var/run/mDNSResponder"))
(allow process-exec (with no-sandbox) (literal "/bin/ps"))
"""                                 # /bin/ps is setuid: a sandbox refuses to start it, and it has no use for a network


def local(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if host in (None, "", "localhost"):
        return True
    try:
        ip = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


def hook(event, args):
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        host = args[1][0] if isinstance(args[1], tuple) and args[1] else None          # a unix socket's address is a path
        if args[0].family not in (socket.AF_INET, socket.AF_INET6):
            return
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
    else:
        return
    if not local(host):
        BLOCKED.append(f"{event} {host}")
        raise OSError(errno.ENETUNREACH, f"the tests have no network ({event} {host})")


def no_proxies():
    for k in list(os.environ):                     # a proxy on this machine would be a way out
        if k.lower() in ("http_proxy", "https_proxy", "all_proxy", "ftp_proxy"):
            del os.environ[k]


# ── every process ──
PROBE = r"""
import socket
def tries(f):
    try: f(); return "open"
    except OSError as e: return type(e).__name__
srv = socket.create_server(("127.0.0.1", 0))
print(tries(lambda: socket.create_connection(srv.getsockname(), 3)), tries(lambda: socket.create_connection(("192.0.2.1", 9), 3)),
      tries(lambda: socket.getaddrinfo("example.com", 80)))
"""


def probe():
    """from a process that a process started → None, or what isn't as it should be"""
    child = "import subprocess, sys; sys.exit(subprocess.run([sys.executable, '-I', '-c', sys.argv[1]], timeout=40).returncode)"
    try:
        out = subprocess.run([sys.executable, "-c", child, PROBE], capture_output=True, text=True, timeout=45)
    except subprocess.TimeoutExpired:
        return "the check got no answer"
    seen = out.stdout.split()
    if len(seen) != 3 or out.returncode:
        return "the check failed: " + (out.stderr.strip().splitlines() or ["no answer"])[-1]
    bad = [what for what, ok in (("127.0.0.1 can't be reached", seen[0] == "open"),
                                 ("an outside address isn't refused at once", seen[1] not in ("open", "timeout", "TimeoutError")),
                                 ("names are still looked up", seen[2] != "open")) if not ok]
    return "; ".join(bad) or None


def inside(uid, gid, cmd):
    """in the new network namespace: bring its loopback up, give up every right that took, then go on as the person"""
    import ctypes
    import fcntl
    import struct
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        fcntl.ioctl(s, 0x8914, struct.pack("16sH14x", b"lo", 0x1 | 0x40))            # SIOCSIFFLAGS: IFF_UP | IFF_RUNNING
    if os.geteuid() != uid:
        import pwd
        os.initgroups(pwd.getpwuid(uid).pw_name, gid)
        os.setgid(gid)
        os.setuid(uid)
    ctypes.CDLL(None).prctl(47, 4, 0, 0, 0)                                          # PR_CAP_AMBIENT_CLEAR_ALL
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), "--run", *cmd])


def ways(cmd):
    """the command lines that run `cmd` without a network here, the best first"""
    me = [sys.executable, os.path.abspath(__file__)]
    if sys.platform == "darwin":
        return [["/usr/bin/sandbox-exec", "-p", SANDBOX, *me, "--run", *cmd]]
    if sys.platform.startswith("linux"):
        inner = [*me, "--inside", str(os.getuid()), str(os.getgid()), *cmd]
        out = [["unshare", "--net", *inner]] if os.getuid() == 0 else [["unshare", "--map-current-user", "--net", "--keep-caps", *inner]]
        if os.environ.get("CI") and os.getuid():                                     # CI's Linux may not let a user do that, but has sudo
            keep = [f"{k}={v}" for k, v in os.environ.items()]
            out.append(["sudo", "-n", "unshare", "--net", "env", *keep, *inner])
        return out
    return []


def main(argv):
    if argv[:1] == ["--inside"]:
        inside(int(argv[1]), int(argv[2]), argv[3:])
    if argv[:1] == ["--run"]:
        bad = probe()
        if bad:
            print(f"offline: {bad}", file=sys.stderr)
            return 3
        if argv[1:] == ["--check"]:
            print("offline: this machine only, for every process")
            return 0
        os.execv(sys.executable, [sys.executable, *argv[1:]])
    if not argv or argv[0].startswith("-") and argv != ["--check"]:
        print("usage: python3 tests/offline.py TEST.py …  |  --check", file=sys.stderr)
        return 1
    no_proxies()
    for way in ways(["--check"]):
        try:
            ok = subprocess.run(way, stdout=subprocess.DEVNULL, timeout=90).returncode == 0
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"offline: {way[0]}: {e}", file=sys.stderr)
            continue
        if ok:
            real = ways(argv)[ways(["--check"]).index(way)]
            return subprocess.run(real).returncode
    print("offline: the network can't be taken away from every process here, so nothing was run. Without this: python3 " + " ".join(argv), file=sys.stderr)
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
no_proxies()
sys.addaudithook(hook)
