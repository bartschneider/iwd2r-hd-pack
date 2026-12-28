"""The release's bundles and lists (pack_release.py), on small made-up files.

Run from pipeline/:  python -m unittest tests.test_pack_release -v
Needs OpenSSL 3; the key is made for the test and thrown away.
"""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import pack_release  # noqa: E402


def art(start, words, size):
    data = start
    while len(data) < size:
        data += hashlib.sha256((words + str(len(data))).encode()).digest()
    return data[:size]


class Release(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        for name in ("AR1000", "AR1100", "AR1200"):
            self.put("hd/areas/%s.HDT" % name, art(b"HDT1", name, 5000))
        for i in range(20):
            self.put("creatures/C%02d.I2C" % i, art(b"I2C2", "creature %d" % i, 1000 + i))
        self.put("creatures/TWIN.I2C", art(b"I2C2", "creature 3", 1003))
        self.put("hd/movies/END.mpg", art(b"\0\0\1\xba", "end", 3000))
        self.key = os.path.join(self.root, "key.pem")
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", self.key], check=True, stderr=subprocess.DEVNULL)

    def path(self, name):
        return os.path.join(self.root, name)

    def put(self, name, data):
        os.makedirs(os.path.dirname(self.path(name)), exist_ok=True)
        with open(self.path(name), "wb") as file:
            file.write(data)

    def run_tool(self, *args):
        text = io.StringIO()
        old = sys.argv
        sys.argv = ["pack_release.py", *args]
        try:
            with contextlib.redirect_stdout(text):
                pack_release.main()
        finally:
            sys.argv = old
        return text.getvalue()

    def pack(self, out, *more):
        return self.run_tool("pack", "--hd", self.path("hd"), "--creatures", self.path("creatures"), "--out", self.path(out), *more)

    def index(self, out):
        with open(self.path(out + "/index.json"), "rb") as file:
            return {part["id"]: part for part in json.load(file)["parts"]}

    def listed(self, out, part):
        with open(self.path(out + "/" + os.path.basename(self.index(out)[part]["list"]["name"])), "rb") as file:
            return json.load(file)

    def unpacked(self, outs, part):
        """The part's files as a new player gets them."""
        listed = self.listed(outs[-1], part)
        files = {}
        for name, size, digest, bundle, at in listed["files"]:
            path = next(self.path(out + "/" + os.path.basename(listed["bundles"][bundle][0])) for out in outs
                        if os.path.exists(self.path(out + "/" + os.path.basename(listed["bundles"][bundle][0]))))
            with open(path, "rb") as file:
                file.seek(at)
                files[name] = file.read(size)
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(), digest)
        return files

    def folder(self, name):
        files = {}
        for entry in os.listdir(self.path(name)):
            with open(self.path(name + "/" + entry), "rb") as file:
                files[entry] = file.read()
        return files

    def sizes(self, out):
        return {name: os.path.getsize(self.path(out + "/" + name)) for name in os.listdir(self.path(out)) if name.endswith(".pack")}

    def test_everything(self):
        self.pack("1", "--bundle", "11000")
        self.assertEqual(self.unpacked(["1"], "maps"), self.folder("hd/areas"))
        self.assertEqual(self.unpacked(["1"], "creatures"), self.folder("creatures"))
        # Two maps fit into one bundle; the creature that is there twice goes once.
        self.assertEqual(self.sizes("1"), {"maps-1-1.pack": 10000, "maps-1-2.pack": 5000, "creatures-1-1.pack": 10045, "creatures-1-2.pack": 10145, "movies-1-1.pack": 3000})
        part = self.index("1")["creatures"]
        self.assertEqual((part["files"], part["bytes"], part["download"], part["version"], part["folder"]), (21, 21193, 20190, 1, "creatures"))

    def test_update(self):
        self.pack("1")
        self.put("creatures/C05.I2C", art(b"I2C2", "better", 1500))
        self.put("creatures/NEW.I2C", art(b"I2C2", "new", 700))
        os.remove(self.path("creatures/C06.I2C"))
        told = self.pack("2", "--before", self.path("1"))
        self.assertIn("must stay up: hd-1", told)
        self.assertEqual(self.sizes("2"), {"creatures-2-1.pack": 2200})
        self.assertEqual(self.unpacked(["1", "2"], "creatures"), self.folder("creatures"))
        self.assertEqual(self.unpacked(["1", "2"], "maps"), self.folder("hd/areas"))
        first, second = self.index("1"), self.index("2")
        self.assertEqual(second["creatures"]["version"], 2)
        self.assertEqual(second["maps"]["version"], 1)
        self.assertEqual(second["maps"]["list"]["sha256"], first["maps"]["list"]["sha256"])
        self.assertEqual(second["maps"]["list"]["name"], "download/hd-2/maps-1.json")
        # The folder of the last release is all the next one needs.
        self.put("hd/areas/AR1300.HDT", art(b"HDT1", "new map", 4000))
        self.pack("3", "--before", self.path("2"))
        self.assertEqual(self.sizes("3"), {"maps-3-1.pack": 4000})
        self.assertEqual(self.unpacked(["1", "2", "3"], "maps"), self.folder("hd/areas"))
        with self.assertRaisesRegex(SystemExit, "nothing changed"):
            self.pack("4", "--before", self.path("3"))

    def test_a_mostly_outdated_bundle_goes_out_again(self):
        self.pack("1")
        self.put("hd/areas/AR1000.HDT", art(b"HDT1", "a", 5000))
        self.put("hd/areas/AR1100.HDT", art(b"HDT1", "b", 5000))
        self.pack("2", "--before", self.path("1"))
        self.assertEqual(self.sizes("2"), {"maps-2-1.pack": 15000})
        self.assertEqual([way for way, _ in self.listed("2", "maps")["bundles"]], ["download/hd-2/maps-2-1.pack"])

    def test_signed_and_checked(self):
        self.pack("1")
        self.put("notes.txt", b"- The first maps\n\nAll creatures\n")
        self.run_tool("sign", "--key", self.key, "--notes", self.path("notes.txt"), "--out", self.path("1"))
        public = self.run_tool("public", "--key", self.key).strip()
        self.run_tool("check", "--public", public, "--out", self.path("1"))
        with open(self.path("1/iwd2r-hd-pack.txt"), "rb") as file:
            signed = file.read()
        self.assertEqual(json.loads(signed.partition(b"\n")[2])["notes"], ["The first maps", "All creatures"])
        self.put("1/iwd2r-hd-pack.txt", signed.replace(b"first maps", b"worst maps"))
        with self.assertRaises(SystemExit):
            self.run_tool("check", "--public", public, "--out", self.path("1"))
        self.put("1/iwd2r-hd-pack.txt", signed)
        bundle = bytearray(self.folder("1")["maps-1-1.pack"])
        bundle[7000] ^= 1
        self.put("1/maps-1-1.pack", bytes(bundle))
        with self.assertRaisesRegex(SystemExit, "AR1100.HDT"):
            self.run_tool("check", "--public", public, "--out", self.path("1"))

    def test_mistakes_are_refused(self):
        for name, data, why in (
                ("hd/areas/AR9.HDT.tmp", b"HDT1", "doesn't belong"), ("hd/areas/AR9.HDT", b"half", "isn't what its name says"),
                ("creatures/EMPTY.I2C", b"", "isn't what its name says"), ("creatures/c01.I2C", art(b"I2C2", "x", 9), "one file on Windows")):
            self.put(name, data)
            with self.assertRaisesRegex(SystemExit, why):
                self.pack("bad " + os.path.basename(name))
            os.remove(self.path(name))
        self.pack("1")
        with self.assertRaisesRegex(SystemExit, "isn't empty"):
            self.pack("1")
        with self.assertRaisesRegex(SystemExit, "had the part creatures"):
            self.run_tool("pack", "--hd", self.path("hd"), "--before", self.path("1"), "--out", self.path("2"))

    def test_served_as_the_release_page_does(self):
        self.pack("1")
        pack_release.Handler.folders = [self.path("1")]
        server = pack_release.http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("Quiet", (pack_release.Handler,), {"log_message": lambda *_: None}))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = "http://127.0.0.1:%d/releases/" % server.server_port
        whole = self.folder("1")["maps-1-1.pack"]
        with urllib.request.urlopen(address + "download/hd-1/maps-1-1.pack") as answer:
            self.assertEqual((answer.status, answer.read()), (200, whole))
        for span, part in (("bytes=100-199", whole[100:200]), ("bytes=14000-", whole[14000:])):
            with urllib.request.urlopen(urllib.request.Request(address + "download/hd-1/maps-1-1.pack", headers={"Range": span})) as answer:
                self.assertEqual((answer.status, answer.read()), (206, part))
        for wrong in ("download/hd-1/nothing", "../key.pem", "download/hd-1/../../key.pem"):
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(address + wrong)


if __name__ == "__main__":
    unittest.main()
