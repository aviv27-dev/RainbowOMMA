"""Add one agent to an installed registry. Run with python3 -I ~/bin/rainbow_setup.py."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import socket
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rainbow_settings as settings  # noqa: E402
from rainbow_i18n import t  # noqa: E402


def load(file):
    spec = importlib.util.spec_from_file_location(file.stem, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bo = load(HERE / "browser-owner.py")


class Plan(NamedTuple):
    name: str
    color: str
    port: int
    profile: str
    cdp: str


def available(port):
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def require_person():
    if "RAINBOW_AGENT" in os.environ or not sys.stdin or not sys.stdin.isatty():
        raise PermissionError(t("setup.person"))


def preview(path, name, color, port=None, cdp="pipe"):
    if cdp not in ("port", "pipe"):
        raise ValueError(t("setup.mode_error"))
    if path.is_symlink():
        raise ValueError(t("setup.registry"))
    agents = bo.registry(path)
    name = name.strip().lower()
    if not bo.NAME_RE.fullmatch(name) or name == "human" or name.startswith("human-"):
        raise ValueError(t("panel.bad_name"))
    if name in agents:
        raise ValueError(t("panel.exists"))
    if not settings.HEX.fullmatch(color):
        raise ValueError(t("panel.bad_color"))
    color = settings.coerce(settings.field("agent", "color"), color)
    profile = f"~/agents/{name}-profile"
    target = Path(profile).expanduser()
    if (target.parent.is_symlink() or os.path.lexists(target) or " " in str(target)
            or (target.parent.exists() and not target.parent.is_dir())):
        raise ValueError(t("setup.profile"))
    reserved = set(bo.human_ports(path))
    for agent in agents.values():
        other = Path(agent["profile"])
        if target.resolve().is_relative_to(other) or other.is_relative_to(target.resolve()):
            raise ValueError(t("setup.profile"))
        reserved.add(agent["port"])
    for candidate in range(9222, 9300):
        if (port is not None and candidate != port) or candidate in reserved:
            continue
        lo, hi = bo.port_range(None, candidate)
        if any(a <= candidate <= b or (a <= hi and lo <= b)
               for a, b in (agent["ports"] for agent in agents.values())):
            continue
        if not any(lo <= p <= hi for p in reserved) and available(candidate):
            return Plan(name, color, candidate, profile, cdp)
    raise ValueError(t("panel.no_port") if port is None else t("setup.port_busy"))


def save(path, plan):
    """Recheck the confirmed choices under the settings lock. Never substitute another port."""
    require_person()
    backup = None
    prefix = ".rainbow-setup-" + hashlib.sha256(os.fsencode(path.name)).hexdigest()[:16] + "-"

    def add(raw):
        require_person()
        if preview(path, plan.name, plan.color, plan.port, plan.cdp) != plan:
            raise ValueError(t("setup.changed"))
        raw["agents"][plan.name] = dict(label=plan.name, color=plan.color, port=plan.port, profile=plan.profile, cdp=plan.cdp)

    def validate(candidate):
        nonlocal backup
        bo.registry(candidate)
        old = path.read_bytes()
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=prefix, suffix=".bak")
        backup = Path(name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(old)
                f.flush()
                os.fsync(f.fileno())
        except BaseException:
            backup.unlink(missing_ok=True)
            raise

    settings.write(add, path, check=validate)
    # Prune only this registry's completed setup copies, after the write succeeded.
    try:
        older = [x for x in path.parent.glob(prefix + "????????.bak")
                 if x != backup and not x.is_symlink() and x.is_file()]
        for stale in sorted(older, key=lambda x: x.stat().st_mtime_ns, reverse=True)[4:]:
            stale.unlink()
    except OSError:
        print(t("setup.prune"), file=sys.stderr)
    return backup


def main():
    try:
        require_person()
        if not bo.REGISTRY.exists():
            raise ValueError(t("setup.install"))
        name = input(t("setup.name"))
        color = input(t("setup.color")).strip() or "#7E57C2"
        port = input(t("setup.port")).strip()
        if port and (not port.isascii() or not port.isdecimal() or len(port) != 4):
            raise ValueError(t("setup.port_busy"))
        mode = input(t("setup.mode")).strip().lower() or "pipe"
        plan = preview(bo.REGISTRY, name, color, int(port) if port else None, mode)
        print(t("setup.preview", **plan._asdict()))
        if input(t("setup.confirm")).strip().lower() not in ("yes", t("setup.yes")):
            print(t("setup.cancel"))
            return 0
        backup = save(bo.REGISTRY, plan)
    except (EOFError, KeyboardInterrupt):
        print(t("setup.cancel"))
        return 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(t("setup.failed"), exc, file=sys.stderr)
        return 1
    print(t("setup.saved", path=backup))
    doctor = load(HERE / "rainbowomma-doctor.py")
    if hasattr(doctor, "guard_checks"):
        for row in doctor.guard_checks():
            print(row["check"], row["detail"], row["fix"])
    else:
        print(t("setup.doctor"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
