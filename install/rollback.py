#!/usr/bin/env python3
"""rollback.py — keep the version an upgrade replaces, and go back to it. install.sh runs it.

    python3 install/rollback.py save ROOT BIN NEW_BIN     before an upgrade: prints the backup's name, or nothing when
                                                          there is no earlier install or the upgrade changes no file
    python3 install/rollback.py back ROOT BIN [NAME] [--dry-run]    puts a backup back: the newest one, or NAME

A backup is a folder in ROOT/versions, readable by its owner only: the tools as they were (local edits included), the
install's own lists, and a copy of browsers.json. Going back saves the version it replaces first, so it can be undone;
puts the tools back; and removes what only the newer version had, unless it was edited since. It never touches
browsers.json, the Chrome profiles, keys, state or the launchd jobs. A backup with a missing or changed file, or a link
where a file should be, is refused before anything is written.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

KEEP = 5                                        # backups kept; the oldest go first
LISTS = ("installed.txt", "backups.txt")        # one line per file: only the lines about this BIN are ever changed
NAME = re.compile(r"\d{8}-\d{6}(?:-\d+)?")
NOT_TOOLS = {"browsers.json", "__pycache__"}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def path_in(name, line):
    return line.partition("  ")[2] if name == "installed.txt" else line.partition("\t")[0]


def in_scope(path, bin_dir):
    """a file of this install: in its tools folder (never the registry), or its SwiftBar item"""
    if os.path.basename(path) in NOT_TOOLS:
        return False
    return os.path.dirname(path) == str(bin_dir) or os.path.basename(path) == "rainbowomma.10s.sh"


def lines_of(root, name, bin_dir):
    return [ln for ln in read(root / name).splitlines() if ln.strip() and in_scope(path_in(name, ln), bin_dir)]


def manifest(lines):
    return {path_in("installed.txt", ln): ln.split("  ", 1)[0] for ln in lines}


def odd(path):
    """something other than a plain file is there: a link (it may lead to a file that isn't ours), a folder"""
    return os.path.lexists(path) and not stat.S_ISREG(os.lstat(path).st_mode)


def plain(path):
    if odd(path):
        raise OSError(f"{path} is a link or a folder now, not a plain file")


def write(path, data, mode=None):
    """whole or not at all, in the place itself: a link is never followed"""
    path = str(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".rainbow-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if mode is not None:
            os.chmod(tmp, mode)
        plain(path)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def backups(root, bin_dir):
    """[(name, info)], oldest first — the finished ones of this tools folder"""
    out = []
    d = root / "versions"
    for p in sorted(d.iterdir()) if d.is_dir() else []:
        if NAME.fullmatch(p.name) and p.is_dir() and not p.is_symlink():
            try:
                info = json.loads((p / "info.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if info.get("bin") == str(bin_dir):
                out.append((p.name, info))
    return sorted(out, key=lambda x: (x[1].get("at", 0), x[0]))


def save(root, bin_dir, adds=None, undo=False, keep=(), also=()):
    """the install as it is now → (name, [names of old backups removed]). adds: {path: sha256} the upgrade will write;
    also: more files to save, which the lists may not know (an upgrade that was cut off)"""
    paths = [p for p in dict.fromkeys([*manifest(lines_of(root, "installed.txt", bin_dir)), *(adds or {}), *also]) if os.path.isfile(p)]
    versions = root / "versions"
    versions.mkdir(mode=0o700, exist_ok=True)
    os.chmod(versions, 0o700)
    stamp = name = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while (versions / name).exists():
        n += 1
        name = f"{stamp}-{n}"
    box = Path(tempfile.mkdtemp(prefix=".new-", dir=versions))           # a backup has its name only once it is whole
    try:
        files = []
        for i, p in enumerate(paths):
            shutil.copy2(p, box / f"{i:03d}")
            files.append({"path": p, "saved": f"{i:03d}", "sha256": sha(box / f"{i:03d}"), "mode": os.stat(p).st_mode & 0o777})
        reg = bin_dir / "browsers.json"
        if reg.is_file():
            shutil.copyfile(reg, box / "browsers.json")
        try:
            was = json.loads(read(root / "installed-version") or "{}")
        except ValueError:
            was = {}
        info = {"at": time.time(), "bin": str(bin_dir), "version": str(was.get("version") or "unknown"), "source": str(was.get("source") or ""),
                "installedVersion": read(root / "installed-version"), "files": files, "adds": adds or {}, "undo": undo,
                "lists": {x: lines_of(root, x, bin_dir) for x in LISTS}}
        (box / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(box, versions / name)
    except BaseException:
        shutil.rmtree(box, ignore_errors=True)
        raise
    old = [x for x, _ in backups(root, bin_dir)][:-KEEP]
    gone = [x for x in old if x != name and x not in keep]
    for x in gone:
        shutil.rmtree(versions / x)
    return name, gone


def label(name, info):
    return f"{name} (version {info['version']}{', ' + info['source'] if info.get('source') else ''}{', saved by a rollback' if info.get('undo') else ''})"


def swap(root, bin_dir, info, box, put, drop):
    """the writes of a rollback, after every check"""
    for f in put:
        write(f["path"], (box / f["saved"]).read_bytes(), f["mode"])
    for p in drop:
        plain(p)
        Path(p).unlink(missing_ok=True)
    for x in LISTS:
        other = [ln for ln in read(root / x).splitlines() if ln.strip() and not in_scope(path_in(x, ln), bin_dir)]
        lines = other + info["lists"][x]
        if lines:
            write(root / x, ("\n".join(lines) + "\n").encode(), 0o600)
        elif (root / x).exists():
            (root / x).unlink()
    if info["installedVersion"]:
        write(root / "installed-version", info["installedVersion"].encode(), 0o644)
    elif (root / "installed-version").exists():
        (root / "installed-version").unlink()


def command(root, bin_dir, name):
    """the whole command that goes back to NAME, for a terminal"""
    home = os.path.expanduser("~")
    env = "" if str(root) == f"{home}/.rainbowomma" else f"RAINBOW_HOME={shlex.quote(str(root))} "
    where = "" if str(bin_dir) == f"{home}/bin" else f" --bin {shlex.quote(str(bin_dir))}"
    return f"{env}{shlex.quote(str(Path(__file__).resolve().parent.parent / 'install.sh'))} --rollback {name}{where}"


def back(root, bin_dir, name=None, dry=False):
    have = dict(backups(root, bin_dir))
    if name is None:
        name = next((x for x in reversed(have) if not have[x].get("undo")), None)
        if name is None:
            return 2, ["there is no backup of an earlier version for " + str(bin_dir)]
    elif name not in have:
        return 2, [f"no backup called {name} for {bin_dir}" + (" — there are:" if have else "")] + ["  " + label(x, i) for x, i in have.items()]
    info, box = have[name], root / "versions" / name
    bad = [f["path"] for f in info["files"] if not in_scope(f["path"], bin_dir) or not re.fullmatch(r"\d{3,}", f["saved"])
           or not (box / f["saved"]).is_file() or sha(box / f["saved"]) != f["sha256"]]
    if bad:
        return 1, [f"the backup {name} isn't whole (missing or changed: {', '.join(os.path.basename(p) for p in bad)}) — nothing was changed"]
    now = manifest(lines_of(root, "installed.txt", bin_dir))
    then = {f["path"]: f for f in info["files"]}
    put = [f for p, f in then.items() if not os.path.isfile(p) or sha(p) != f["sha256"] or os.stat(p).st_mode & 0o777 != f["mode"]]
    extra = {p: h for p, h in {**info["adds"], **now}.items() if p not in then and in_scope(p, bin_dir) and os.path.isfile(p)}
    drop = [p for p, h in extra.items() if sha(p) in (h, info["adds"].get(p))]
    kept = [p for p in extra if p not in drop]
    edited = [p for p in then if os.path.isfile(p) and sha(p) not in (now.get(p), then[p]["sha256"], info["adds"].get(p))]
    ends = [root / x for x in (*LISTS, "installed-version")]
    links = [str(p) for p in dict.fromkeys([*(f["path"] for f in put), *drop, *ends]) if odd(p)]
    if links:
        return 1, ["these are links or folders, not the plain files install.sh puts there — nothing was changed:"] + ["  " + p for p in links] + [
            "  move them away and run it again"]
    out = [f"{'would go' if dry else 'went'} back to {label(name, info)}",
           f"  tools     {len(put)} put back · {len(drop)} removed (only the newer version had them) · {len(then) - len(put)} unchanged"]
    if not dry:
        undo, gone = save(root, bin_dir, undo=True, keep=(name,), adds={f["path"]: f["sha256"] for f in put}, also=drop)
        try:
            swap(root, bin_dir, info, box, put, drop)
        except OSError as exc:
            return 1, [f"stopped partway: {exc}", f"  the version that was in place is saved whole as {undo}. To put it back:", "  " + command(root, bin_dir, undo)]
        out.append(f"  undo      the version this replaced is saved as {undo}. To go forward to it again:")
        out.append(f"            {command(root, bin_dir, undo)}")
        out += [f"  removed   the old backup {x} (the last {KEEP} are kept)" for x in gone]
    out += [f"  kept      {p} — only the newer version had it, and it was edited since" for p in kept]
    out += [f"  edited    {p} — its edits since the upgrade are {'saved in that backup' if not dry else 'saved first'}" for p in edited]
    reg = bin_dir / "browsers.json"
    if (box / "browsers.json").is_file() and (not reg.is_file() or sha(reg) != sha(box / "browsers.json")):
        out.append(f"  registry  {reg} was left as it is, and differs from the one saved before the upgrade: {box / 'browsers.json'}")
    out.append("  jobs      left as they are. Open agents' browsers use these tools from their next start")
    return 0, out


def main(argv):
    dry = "--dry-run" in argv
    args = [a for a in argv if a != "--dry-run"]
    if len(args) < 3 or args[0] not in ("save", "back"):
        print(__doc__, file=sys.stderr)
        return 2
    os.umask(0o077)
    root, bin_dir = Path(args[1]), Path(args[2])
    if args[0] == "back":
        code, out = back(root, bin_dir, args[3] if len(args) > 3 else None, dry)
        print("\n".join(out), file=sys.stderr if code else sys.stdout)
        return code
    if not lines_of(root, "installed.txt", bin_dir):
        return 0
    adds = {f"{args[2]}/{f.name}": sha(f) for f in sorted(Path(args[3]).iterdir()) if f.name not in NOT_TOOLS and f.is_file()}
    if all(os.path.isfile(p) and sha(p) == h for p, h in adds.items()):
        return 0
    if dry:
        print("would")
        return 0
    name, gone = save(root, bin_dir, adds)
    print(name)
    for x in gone:
        print(x)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
