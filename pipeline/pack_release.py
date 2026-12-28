#!/usr/bin/env python3
"""Cuts the finished pack into the files a release needs, for iwd2r's launcher.

    pack_release.py pack   --hd PACK --creatures DIR [--creatures DIR2] --out OUT [--before OLDOUT]
    pack_release.py sign   --key KEYFILE --notes NOTES --out OUT
    pack_release.py check  --public HEX --out OUT [--before OLDOUT ...]
    pack_release.py public --key KEYFILE
    pack_release.py serve  --out OUT [--out OLDOUT ...] [--port 8000]

pack takes the folders the game reads: PACK with areas, ui, portraits, chapters
and movies in it, and the creature files (a file in a later --creatures folder
replaces one of the same name). Each kind is a part the player can pick. It
writes bundles, many files one after the other, and a list per part. With
--before, the OUT folder of the release before, only new and changed files go
into new bundles; for everything else the lists point to the old bundles, which
must stay on the release page. A bundle that is mostly outdated is sent again.
The old folder's bundles aren't needed for this, only its lists and index.json.

sign writes iwd2r-hd-pack.txt, the signed index: the only file the launcher asks
for by itself. NOTES is a text file, one line for each thing that changed.
Everything in OUT but index.json then goes to a release with the tag hd-<number>
(--tag for another). Nothing here talks to a network but serve, and that only to
this computer.

The key is an Ed25519 key in a PEM file outside of the repository, made with
openssl genpkey -algorithm ed25519 -out KEYFILE. It needs OpenSSL 3. The
launcher needs its public half (launcher/CMakeLists.txt, IWD2R_PACK_KEY).

Why it is done this way: docs/launcher-hd-pack.md in thierbig/iwd2r. What the
files look like: launcher/core/pack.h there. Only Python's own library is used.
"""

import argparse
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile

INDEX = "iwd2r-hd-pack.txt"
PLAIN = "index.json"
FIRST = b"iwd2r-signature-1 "
# What precedes the 32 bytes of the key in its DER form (RFC 8410).
DER = bytes.fromhex("302a300506032b6570032100")
# The oldest launcher that can read this, and the oldest iwd2r that shows the
# files. Raise them when the lists or the art's formats change.
OLDEST_LAUNCHER = "0.1.0"
OLDEST_GAME = "0.1.0"
BUNDLE = 1_000_000_000  # GitHub takes files below 2 GiB
BLOCK = 1 << 20

# id: name, what it says about n files, folder of the installed pack, folder
# below --hd, and how its files begin.
PARTS = {
    "maps": ("Maps", lambda n: "The ground of %d areas, four times as sharp." % n, "hd/areas", "areas", {".HDT": b"HDT1"}),
    "creatures": ("Creatures and effects", lambda n: "People, monsters, items on the ground, spells.", "creatures", None, {".I2C": b"I2C"}),
    "interface": ("Interface", lambda n: "Panels, buttons, icons, item and spell pictures.", "hd/ui", "ui", {".HDM": b"HDU1", ".HDB": b"HDU1"}),
    "portraits": ("Portraits", lambda n: "The faces of your party, large and small.", "hd/portraits", "portraits", {".BMP": b"BM", ".md": b""}),
    "chapters": ("Chapter screens", lambda n: "The pictures between the chapters, in 16:9.", "hd/chapters", "chapters", {".png": b"\x89PNG"}),
    "movies": ("Movies", lambda n: "Intro, middle and end in 1080p.", "hd/movies", "movies", {".mpg": b"\0\0\1"}),
}


def fail(text):
    sys.exit("pack_release: " + text)


def read(path):
    with open(path, "rb") as file:
        return file.read()


def write(path, data):
    with open(path, "wb") as file:
        file.write(data)


def size_text(count):
    return "%.1f GB" % (count / 1e9) if count >= 1e9 else "%.1f MB" % (count / 1e6)


def files_of(part, folders):
    """{name: path} of what the game reads there; anything else is a mistake."""
    starts = PARTS[part][4]
    files = {}
    for folder in folders:
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            start = starts.get(os.path.splitext(name)[1])
            if start is None or not os.path.isfile(path):
                fail("%s doesn't belong into the part %s" % (path, part))
            if not re.fullmatch(r"[A-Za-z0-9_!#$&'()+,.=@^`{}~-]{1,80}", name):
                fail("%s: this name isn't safe on every system" % path)
            with open(path, "rb") as file:
                head = file.read(max(1, len(start)))
            if not head or not head.startswith(start):
                fail("%s isn't what its name says, or only half of it" % path)
            files[name] = path
    lower = {}
    for name in files:
        if lower.setdefault(name.lower(), name) != name:
            fail("%s and %s are one file on Windows" % (name, lower[name.lower()]))
    return files


def copy_hash(path, out=None):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(BLOCK):
            digest.update(block)
            if out:
                out.write(block)
    return digest.hexdigest()


class Old:
    """The release before: its index, and where each part's files lie."""

    def __init__(self, folder):
        self.number = 0
        self.parts = {}
        self.places = {}
        self.files = {}
        if folder is None:
            return
        index = json.loads(read(os.path.join(folder, PLAIN)))
        self.number = index["number"]
        for part in index["parts"]:
            text = read(os.path.join(folder, os.path.basename(part["list"]["name"])))
            if hashlib.sha256(text).hexdigest() != part["list"]["sha256"]:
                fail("the list of %s in %s isn't the one in its index" % (part["id"], folder))
            listed = json.loads(text)
            self.parts[part["id"]] = part
            self.places[part["id"]] = {digest: (*listed["bundles"][bundle], at) for _, _, digest, bundle, at in listed["files"]}
            self.files[part["id"]] = {name: digest for name, _, digest, _, _ in listed["files"]}


def pack_part(part, files, old, args, number, address):
    """Writes the part's new bundles and its list.

    Its entry in the index, the bundles it needs, and whether it changed."""
    sizes = {name: os.path.getsize(path) for name, path in files.items()}
    hashes = {name: copy_hash(path) for name, path in files.items()}
    before = old.parts.get(part)
    size_of = {hashes[name]: sizes[name] for name in files}
    places = {digest: place for digest, place in old.places.get(part, {}).items() if digest in size_of}
    live = {}
    for digest, (way, _, _) in places.items():
        live[way] = live.get(way, 0) + size_of[digest]
    # From a bundle that is mostly outdated, what is still used goes out again.
    places = {digest: place for digest, place in places.items() if live[place[0]] * 2 >= place[1]}
    changed = before is None or hashes != old.files[part]
    if not changed and len(places) == len(size_of):
        # The list as it is. Each release has all lists, so that the next one
        # needs only its folder.
        listed = os.path.basename(before["list"]["name"])
        write(os.path.join(args.out, listed), read(os.path.join(args.before, listed)))
        print("%-10s %5d files, %8s, as before" % (part, len(files), size_text(before["bytes"])))
        return dict(before, list=dict(before["list"], name=address + listed)), {way for way, _, _ in places.values()}, False

    bundles = []  # [name, size]
    out = None
    for name in sorted(files):
        if hashes[name] in places:
            continue
        if sizes[name] >= 1 << 31:
            fail("%s is too large for a release page" % files[name])
        if out is None or bundles[-1][1] + sizes[name] > args.bundle:
            if out:
                out.close()
            bundles.append(["%s-%d-%d.pack" % (part, number, len(bundles) + 1), 0])
            out = open(os.path.join(args.out, bundles[-1][0]), "wb")
        # A file that something else is still writing must not slip in.
        if copy_hash(files[name], out) != hashes[name]:
            fail("%s changed while it was packed" % files[name])
        places[hashes[name]] = (bundles[-1], None, bundles[-1][1])
        bundles[-1][1] += sizes[name]
    if out:
        out.close()
    places = {digest: (way, total, at) if total else (address + way[0], way[1], at) for digest, (way, total, at) in places.items()}
    used = sorted({(way, total) for way, total, _ in places.values()})
    where = {way: i for i, (way, _) in enumerate(used)}
    lines = [json.dumps([name, sizes[name], hashes[name], where[places[hashes[name]][0]], places[hashes[name]][2]]) for name in sorted(files)]
    data = ('{ "bundles": %s,\n"files": [\n%s\n] }\n' % (json.dumps(used), ",\n".join(lines))).encode()
    listed = "%s-%d.json" % (part, number)
    write(os.path.join(args.out, listed), data)

    title, about, folder, _, _ = PARTS[part]
    entry = {"id": part, "name": title, "about": about(len(files)), "folder": folder,
             "version": number if changed else before["version"], "game": OLDEST_GAME if changed else before["game"],
             "files": len(files), "bytes": sum(sizes.values()), "download": sum(size_of.values()),
             "list": {"name": address + listed, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}}
    known = set(old.files.get(part, {}).values())
    update = sum(size for digest, size in size_of.items() if digest not in known)
    print("%-10s %5d files, %8s, %s; to upload: %s in %d bundles" % (
        part, len(files), size_text(entry["bytes"]), "new" if before is None else size_text(update) + " to fetch for who has it", size_text(sum(size for _, size in bundles)), len(bundles)))
    return entry, set(where), changed


def pack(args):
    if os.path.isdir(args.out) and os.listdir(args.out):
        fail("%s isn't empty" % args.out)
    os.makedirs(args.out, exist_ok=True)
    old = Old(args.before)
    number = old.number + 1
    tag = args.tag or "hd-%d" % number
    if not re.fullmatch(r"[a-z0-9.-]{1,40}", tag):
        fail("the tag may have small letters, digits, dots and dashes")
    address = "download/%s/" % tag
    entries = []
    changed = False
    needed = set()
    for part, (_, _, _, below, _) in PARTS.items():
        folders = args.creatures if below is None else [os.path.join(args.hd, below)] if args.hd and os.path.isdir(os.path.join(args.hd, below)) else []
        files = files_of(part, folders) if folders and part not in args.without else {}
        if not files:
            if part in old.parts and part not in args.without:
                fail("the release before had the part %s. Say --without %s to leave it out." % (part, part))
            continue
        entry, bundles, news = pack_part(part, files, old, args, number, address)
        entries.append(entry)
        changed = changed or news
        needed.update(bundles)
    if not entries:
        fail("no part was found. Give --hd and --creatures.")
    if not changed and set(old.parts) == {entry["id"] for entry in entries}:
        fail("nothing changed since the release before")
    write(os.path.join(args.out, PLAIN), json.dumps({"what": "iwd2r hd pack", "format": 1, "number": number, "launcher": OLDEST_LAUNCHER, "notes": [], "parts": entries}, indent=1).encode() + b"\n")
    tags = sorted({way.split("/")[1] for way in needed} - {tag})
    print("pack %d, for the tag %s. %s" % (number, tag, "These older releases must stay up: %s." % ", ".join(tags) if tags else "It needs no older release."))


def openssl(*args):
    try:
        done = subprocess.run(["openssl", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        fail("the openssl program is needed")
    if done.returncode != 0:
        fail("openssl %s: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout


def public_half(key):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.realpath(key).startswith(os.path.realpath(root) + os.sep):
        fail("the key lies in the repository. Keep it somewhere else.")
    der = openssl("pkey", "-in", key, "-pubout", "-outform", "DER")
    if len(der) != len(DER) + 32 or not der.startswith(DER):
        fail("%s isn't an Ed25519 key" % key)
    return der[len(DER):].hex()


def sign(args):
    notes = [line.strip().lstrip("-* ") for line in read(args.notes).decode("utf-8").splitlines() if line.strip()]
    if not notes:
        fail("%s says nothing about what changed" % args.notes)
    index = json.loads(read(os.path.join(args.out, PLAIN)))
    index["notes"] = notes
    text = json.dumps(index, indent=1, ensure_ascii=False).encode("utf-8") + b"\n"
    public = public_half(args.key)
    with tempfile.TemporaryDirectory() as folder:
        plain = os.path.join(folder, "index")
        write(plain, text)
        signature = openssl("pkeyutl", "-sign", "-rawin", "-inkey", args.key, "-in", plain)
    write(os.path.join(args.out, INDEX), FIRST + signature.hex().encode() + b"\n" + text)
    check_signature(args.out, public)
    print("signed; the public key is %s" % public)


def check_signature(out, public):
    line, _, text = read(os.path.join(out, INDEX)).partition(b"\n")
    if not line.startswith(FIRST) or not re.fullmatch(r"[0-9a-f]{64}", public):
        fail("no signature, or the public key isn't 64 hexadecimal digits")
    with tempfile.TemporaryDirectory() as folder:
        paths = [os.path.join(folder, name) for name in ("index", "signature", "key")]
        for path, data in zip(paths, (text, bytes.fromhex(line[len(FIRST):].decode()), DER + bytes.fromhex(public))):
            write(path, data)
        openssl("pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER", "-inkey", paths[2], "-sigfile", paths[1], "-in", paths[0])
    return json.loads(text)


def check(args):
    """What the launcher checks, on the files as they lie here."""
    index = check_signature(args.out, args.public)
    here = {name: os.path.join(folder, name) for folder in reversed([args.out] + args.before) for name in os.listdir(folder)}
    for part in index["parts"]:
        text = read(os.path.join(args.out, os.path.basename(part["list"]["name"])))
        if len(text) != part["list"]["size"] or hashlib.sha256(text).hexdigest() != part["list"]["sha256"]:
            fail("the list of %s isn't the signed one" % part["id"])
        listed = json.loads(text)
        missing = set()
        open_files = {}
        for name, size, digest, bundle, at in sorted(listed["files"], key=lambda item: item[3:]):
            way, total = listed["bundles"][bundle]
            path = here.get(os.path.basename(way))
            if path is None:
                missing.add(way)
                continue
            if way not in open_files:
                if os.path.getsize(path) != total:
                    fail("%s doesn't have its size" % path)
                open_files[way] = open(path, "rb")
            open_files[way].seek(at)
            if at + size > total or hashlib.sha256(open_files[way].read(size)).hexdigest() != digest:
                fail("%s in %s isn't the signed one" % (name, path))
        for file in open_files.values():
            file.close()
        print("%-10s version %d, %d files, good%s" % (part["id"], part["version"], len(listed["files"]), "; not looked at: " + ", ".join(sorted(missing)) if missing else ""))


class Handler(http.server.BaseHTTPRequestHandler):
    """The release page's addresses, with byte ranges as GitHub has them."""
    folders = []

    def do_GET(self):
        match = re.fullmatch(r"/releases/(?:latest/download|download/[a-z0-9.-]+)/([A-Za-z0-9.-]+)", self.path)
        paths = [os.path.join(folder, match.group(1)) for folder in self.folders] if match else []
        path = next((path for path in paths if os.path.isfile(path)), None)
        if path is None:
            self.send_error(404)
            return
        size = os.path.getsize(path)
        span = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        first = int(span.group(1)) if span else 0
        last = min(int(span.group(2)), size - 1) if span and span.group(2) else size - 1
        if first > last:
            self.send_error(416)
            return
        self.send_response(206 if span else 200)
        if span:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (first, last, size))
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        self.send_body(path, first, last - first + 1)

    def send_body(self, path, first, count):
        with open(path, "rb") as file:
            file.seek(first)
            while count > 0 and (block := file.read(min(BLOCK, count))):
                self.wfile.write(block)
                count -= len(block)


def serve(args):
    Handler.folders = args.out
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print("for the launcher: -DIWD2R_PACK_URL=http://127.0.0.1:%d/releases" % server.server_port, flush=True)
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    step = steps.add_parser("pack", help="make the bundles and the lists")
    step.add_argument("--hd", help="the folder with areas, ui, portraits, chapters, movies")
    step.add_argument("--creatures", action="append", default=[], help="a folder with .I2C files")
    step.add_argument("--without", action="append", default=[], choices=list(PARTS), help="leave this part out")
    step.add_argument("--before", help="OUT of the release before")
    step.add_argument("--tag", help="the release's tag, hd-<number> without it")
    step.add_argument("--bundle", type=int, default=BUNDLE, help="the most bytes in one bundle")
    step.add_argument("--out", required=True)
    step = steps.add_parser("sign", help="write the signed index")
    step.add_argument("--key", required=True, help="the private key's file, outside of the repository")
    step.add_argument("--notes", required=True, help="what changed, a line each")
    step.add_argument("--out", required=True)
    step = steps.add_parser("check", help="verify the index, the lists and the bundles")
    step.add_argument("--public", required=True, help="the public key, 64 hexadecimal digits")
    step.add_argument("--before", action="append", default=[], help="folders of older releases, to look into their bundles too")
    step.add_argument("--out", required=True)
    step = steps.add_parser("public", help="print the public half of a key")
    step.add_argument("--key", required=True)
    step = steps.add_parser("serve", help="act as the release page on this computer, for a try")
    step.add_argument("--port", type=int, default=8000)
    step.add_argument("--out", action="append", required=True)
    args = parser.parse_args()
    if args.step == "public":
        print(public_half(args.key))
    else:
        {"pack": pack, "sign": sign, "check": check, "serve": serve}[args.step](args)


if __name__ == "__main__":
    main()
