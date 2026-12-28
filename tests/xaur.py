# SPDX-License-Identifier: GPL-3.0-only
"""Offline tests for the reviewed source caches and AUR metadata reader."""
import contextlib
from dataclasses import replace
from io import StringIO
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import xaur


class AurCli(unittest.TestCase):
    def setUp(self):
        ctx = contextlib.ExitStack()
        self.addCleanup(ctx.close)
        # These tests must never spawn Git, makepkg, a shell or a real fetch.
        ctx.enter_context(patch("subprocess.Popen", side_effect=AssertionError("subprocess")))
        ctx.enter_context(patch.object(xaur, "urlopen", side_effect=AssertionError("download")))
        self.inspect = ctx.enter_context(patch.object(xaur, "inspect", side_effect=AssertionError("git")))
        self.output = ctx.enter_context(contextlib.redirect_stdout(StringIO()))
        self.steps = Mock()
        for module, func, name in ((xaur, "prepare", "prepare"), (xaur.xos, "build", "build"),
                                   (xaur.aur_repo, "build", "bundle")):
            self.steps.attach_mock(ctx.enter_context(patch.object(module, func)), name)

    def invoke(self, *args):
        with patch.object(sys, "argv", ["xaur.py", *args]):
            xaur.main()

    def test_multi_package(self):
        names = ["xdump", "hello", "urlencode", "grepcidr", "ddate", "minised"]
        sources = [Path(name + ".c") for name in names[:-1]] + [Path("minised-1.16.tar.gz")]
        recipes = [xaur.xos.XDUMP, xaur.xos.HELLO, xaur.xos.URLENCODE,
                   xaur.xos.GREPCIDR, xaur.xos.DDATE, xaur.xos.MINISED]
        self.check_batch(names, sources, recipes)
        self.steps.reset_mock()
        self.check_batch([*names, "hexd"], [*sources, Path("hexd.c")], [*recipes, xaur.xos.HEXD])
        self.steps.reset_mock()
        self.check_batch(["csvquote-git", *names, "hexd"],
                         [Path("csvquote.c"), *sources, Path("hexd.c")],
                         [xaur.xos.CSVQUOTE, *recipes, xaur.xos.HEXD])

    def test_qprint_batch(self):
        # Keep the original eight-port selection above. Substitute qprint for
        # ddate here so the repository still fits the eight-package limit.
        self.check_batch(
            ["csvquote-git", "grepcidr", "hello", "hexd", "minised", "qprint", "urlencode", "xdump"],
            [Path(name) for name in ("csvquote.c", "grepcidr.c", "hello.c", "hexd.c",
                                     "minised-1.16.tar.gz", "qprint.c", "urlencode.c", "xdump.c")],
            [xaur.xos.CSVQUOTE, xaur.xos.GREPCIDR, xaur.xos.HELLO, xaur.xos.HEXD,
             xaur.xos.MINISED, xaur.xos.QPRINT, xaur.xos.URLENCODE, xaur.xos.XDUMP])

    def check_batch(self, names, sources, recipes):
        ports = [xaur.PORTS[name] for name in names]
        self.steps.prepare.side_effect = sources
        self.invoke("-S", *names, "--offline", "--repo", "--msys", "custom")
        expected = [call.prepare(p, ROOT / "build/aur" / p.revision, True) for p in ports]
        expected += [call.build(p.recipe, Path("custom"), src) for p, src in zip(ports, sources)]
        expected.append(call.bundle(recipes))
        self.assertEqual(self.steps.mock_calls, expected)

    def test_extra_inbox_port(self):
        catalog = sorted(name for name in xaur.PORTS if name != "qprint")[:8]
        self.assertEqual(len(catalog), 8)
        names = catalog + ["qprint"]
        recipes = [xaur.PORTS[n].recipe for n in names]
        inputs = [Path(f"source-{i}") for i in range(9)]
        self.steps.prepare.side_effect = inputs
        self.invoke("-S", *catalog, "--offline", "--repo", "--inbox", "qprint", "--msys", "msys")
        expected = [call.prepare(xaur.PORTS[n], ROOT / "build/aur" / xaur.PORTS[n].revision, True)
                    for n in names]
        expected.extend(call.build(r, Path("msys"), src) for r, src in zip(recipes, inputs))
        expected.append(call.bundle(recipes[:-1]))
        self.assertEqual(self.steps.mock_calls, expected)
        self.assertIn("build/pm_qprint.elf", self.output.getvalue())

    def test_extra_inbox_list(self):
        self.steps.prepare.side_effect = [Path("hello.c"), Path("qprint.c"), Path("fex.c")]
        self.invoke("-S", "hello", "--repo", "--inbox", "qprint", "fex")
        self.assertEqual(self.steps.prepare.call_count, 3)
        self.assertEqual(self.steps.build.call_count, 3)
        self.steps.bundle.assert_called_once_with([xaur.PORTS["hello"].recipe])
        for name in ("qprint", "fex"):
            self.assertIn(f"build/pm_{name}.elf", self.output.getvalue())

    def test_last_extra_rejected_before_compilation(self):
        self.steps.prepare.side_effect = [Path("hello.c"), Path("qprint.c"), ValueError("bad final")]
        with self.assertRaisesRegex(ValueError, "bad final"):
            self.invoke("-S", "hello", "--repo", "--inbox", "qprint", "fex")
        self.steps.build.assert_not_called()
        self.steps.bundle.assert_not_called()

    def test_inbox_verification_precedes_all_compilation(self):
        self.steps.prepare.side_effect = [Path("hello.c"), ValueError("bad extra port")]
        with self.assertRaisesRegex(ValueError, "bad extra port"):
            self.invoke("-S", "hello", "--repo", "--inbox", "qprint")
        self.steps.build.assert_not_called()
        self.steps.bundle.assert_not_called()

    def test_batch_failure_stops_before_build(self):
        self.steps.prepare.side_effect = [Path("hello.c"), ValueError("unreviewed revision")]
        with self.assertRaisesRegex(ValueError, "unreviewed revision"):
            self.invoke("-S", "hello", "urlencode", "--repo")
        self.assertEqual(self.steps.prepare.call_count, 2)
        self.steps.build.assert_not_called()
        self.steps.bundle.assert_not_called()

    def test_fetch_only(self):
        self.invoke("-S", "urlencode", "xdump", "--fetch-only")
        self.assertEqual(self.steps.mock_calls, [
            call.prepare(xaur.PORTS[n], ROOT / "build/aur" / xaur.PORTS[n].revision, False)
            for n in ("urlencode", "xdump")
        ])

    def test_invalid_requests(self):
        for args in [("-S", "hello", "urlencode", "hello"),
                     ("-S", "csvquote"), ("-S", "csvquote-git", "csvquote-git"),
                     ("-S", "xdump", "xdump", "--repo"),
                     ("-S", *xaur.PORTS, "--repo"),
                     ("-S", "qprint", "--inbox", "hello"),
                     ("-S", "qprint", "--repo", "--inbox", "qprint"),
                     ("-S", "qprint", "--repo", "--inbox", "hello", "--inbox", "xdump"),
                     ("-Si", "hello", "--inbox", "qprint"),
                     ("-S", "hello", "--repo", "--inbox", "fex", "fex"),
                     ("-S", "hello", "--repo", "--inbox", "fex", "hello"),
                     ("-S", "urlencode", "-S", "urlencode"),
                     ("-S", "urlencode", "--repo", "--fetch-only"),
                     ("-Si", "hello", "--repo"), ("-Si", "hello", "--offline"),
                     ("-S", "hello", "unreviewed"), ("-S", "hello;echo", "--repo")]:
            with self.subTest(args=args), contextlib.redirect_stderr(StringIO()), \
                    self.assertRaises(SystemExit) as error:
                self.invoke(*args)
            self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.steps.mock_calls)
        self.inspect.assert_not_called()

    def test_info_only(self):
        self.inspect.side_effect = None
        self.inspect.return_value = ("123", {
            ".SRCINFO": b"pkgbase = other\npkgname = other\npkgdesc = $(echo untrusted)\n",
            "PKGBUILD": b"build() { echo untrusted; }\n",
        })
        self.invoke("-Si", "other")
        self.assertIn('"reviewed_port": false', self.output.getvalue())
        self.assertIn("$(echo untrusted)", self.output.getvalue())
        self.assertFalse(self.steps.mock_calls)


class Aur(unittest.TestCase):
    def test_name(self):
        with patch("subprocess.run", side_effect=AssertionError("unexpected subprocess")):
            for name in ("", "-option", ".git", "../hello", "hello\\x", "hello;echo",
                         "two words", "a\n", "x" * 129):
                with self.assertRaises(ValueError):
                    xaur.inspect(name, Path("."))

    def test_readonly(self):
        data = (b"pkgbase = example\npkgver = 9\narch = i686\narch = x86_64\n"
                b"pkgdesc = $(echo untrusted) \x1b[2J\npkgname = tool\npkgname = tool-debug\n")
        with self.assertRaises(ValueError):
            xaur.metadata("hello", data)
        with self.assertRaises(ValueError):
            xaur.metadata("example", data + b"invalid row")
        output = StringIO()
        with contextlib.redirect_stdout(output):
            self.assertFalse(xaur.report("example", "123", {".SRCINFO": data}))
        self.assertNotIn("\x1b", output.getvalue())
        self.assertIn("$(echo untrusted)", output.getvalue())
        self.assertEqual(xaur.metadata("example", data)["pkgname"], ["tool", "tool-debug"])

    def test_cache_entries(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            entry = Path(temp) / "commit"
            entry.write_bytes(b"0" * 65)
            with self.assertRaises(ValueError):
                xaur.cached(entry, 64)
            with self.assertRaises(ValueError):
                xaur.cached(Path(temp), 64)
            with self.assertRaises(ValueError):
                xaur.cached(Path(temp) / ".." / Path(temp).name / "commit", 65)

    def test_urlencode_source(self):
        port = xaur.PORTS["urlencode"]
        self.assertEqual(port.recipe, xaur.xos.URLENCODE)
        self.assertEqual(port.members, ("src/main.c", "LICENSE"))
        self.assertEqual(port.recipe.version, "1.6.0-1")
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(ROOT / "build/aur" / port.revision, cache)
            # Exercise the original recipe's SHA512 check independently of SHA256.
            with patch.object(xaur, "sha512") as digest, contextlib.redirect_stdout(StringIO()):
                digest.return_value.hexdigest.return_value = "0" * 128
                with self.assertRaisesRegex(ValueError, "AUR SHA512 mismatch"):
                    xaur.prepare(port, cache, True)
                digest.assert_called_once_with((cache / port.archive).read_bytes())

    def test_csvquote_source(self):
        port = xaur.PORTS["csvquote-git"]
        self.assertEqual(port.base, "csvquote-git")
        self.assertEqual(port.recipe, xaur.xos.CSVQUOTE)
        self.assertEqual(port.recipe.name, "csvquote")
        self.assertEqual(port.recipe.version, "0.r52.baf37fa-1")
        self.assertEqual(port.recipe.programs, ("csvquote",))
        self.assertEqual(port.members, ("csvquote.c", "dbg.h", "LICENSE.md"))
        self.assertEqual(port.git_commit, "baf37fa4cccc656282551db4ea7ce4ec6b9c318e")
        self.assertEqual(port.archive, f"csvquote-{port.git_commit}.tar.gz")
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(ROOT / "build/aur" / port.revision, cache)
            fields = xaur.metadata(port.base, (cache / ".SRCINFO").read_bytes())
            self.assertEqual(fields["provides"], ["csvquote"])
            # A verified cache must not make a moving upstream URL acceptable.
            moving = replace(port, download=port.download.rsplit("/", 1)[0] + "/HEAD")
            with contextlib.redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "VCS"):
                xaur.prepare(moving, cache, True)

    def test_bgrep_source(self):
        # Check upstream's legacy checksum for parity. The archive and its
        # members have independent SHA256 pins in the reviewed adapter.
        from hashlib import md5
        port = xaur.PORTS["bgrep"]
        self.assertEqual(port.recipe, xaur.xos.BGREP)
        self.assertEqual(port.recipe.version, "1.0-1")
        self.assertEqual(port.recipe.programs, ("bgrep",))
        self.assertEqual(port.members, ("src/bgrep.c", "src/bgrep.h", "src/byte_pattern.c",
                                        "src/print_output.c", "README.md"))
        self.assertTrue(port.build_archive)
        self.assertEqual(port.archive, "bgrep-1.0.tar.gz")
        self.assertEqual(port.archive_root, "bgrep-bgrep-1.0")
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(ROOT / "build/aur" / port.revision, cache)
            fields = xaur.metadata(port.base, (cache / ".SRCINFO").read_bytes())
            payload = (cache / port.archive).read_bytes()
            self.assertEqual(fields["md5sums"], [md5(payload, usedforsecurity=False).hexdigest()])
            with contextlib.redirect_stdout(StringIO()), self.assertRaises(KeyError):
                xaur.prepare(replace(port, release_tag=""), cache, True)

    def test_fex_source(self):
        port = xaur.PORTS["fex"]
        self.assertEqual(port.recipe, xaur.xos.FEX)
        self.assertEqual(port.recipe.version, "2.0.0-1")
        self.assertEqual(port.members, ("fex.c", "fex.h", "LICENSE", "VERSION"))
        self.assertEqual(port.archive, "v2.0.0.tar.gz")
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(ROOT / "build/aur" / port.revision, cache)
            with contextlib.redirect_stdout(StringIO()):
                for member in port.members:
                    # Even a verified tarball needs the audited member pins.
                    pins = dict(port.digests)
                    pins[member] = "0" * 64
                    with self.subTest(member=member), self.assertRaises(ValueError):
                        xaur.prepare(replace(port, digests=pins), cache, True)

    def test_qprint_source(self):
        port = xaur.PORTS["qprint"]
        self.assertEqual(port.recipe, xaur.xos.QPRINT)
        self.assertEqual(port.recipe.version, "1.1-1")
        self.assertEqual(port.recipe.programs, ("qprint",))
        self.assertEqual(port.members, ("qprint.c", "COPYING"))
        self.assertEqual(port.archive, "qprint-1.1.tar.gz")
        self.assertEqual(port.download, "https://www.fourmilab.ch/webtools/qprint/qprint-1.1.tar.gz")
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(ROOT / "build/aur" / port.revision, cache)
            fields = xaur.metadata(port.base, (cache / ".SRCINFO").read_bytes())
            # Invalidate one AUR digest at a time, keeping the local pins intact.
            for algorithm, size in (("SHA256", 64), ("SHA512", 128)):
                with self.subTest(algorithm=algorithm):
                    key = algorithm.lower() + "sums"
                    self.assertEqual(len(fields[key][0]), size)
                    altered = {**fields, key: ["0" * size]}
                    with patch.object(xaur, "metadata", return_value=altered), \
                            contextlib.redirect_stdout(StringIO()), \
                            self.assertRaisesRegex(ValueError, f"AUR {algorithm} mismatch"):
                        xaur.prepare(port, cache, True)

    def test_offline(self):
        self.assertEqual(xaur.PORTS["hexd"].members, ("hexd.c", "LICENSE"))
        self.assertEqual(xaur.PORTS["hexd"].recipe.version, "1.1.0-1")
        for name, port in xaur.PORTS.items():
            with self.subTest(port=name):
                self.check_port(port)

    def check_port(self, port):
        original_cache = ROOT / "build/aur" / port.revision
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(original_cache, cache)
            with patch.object(xaur, "urlopen", side_effect=AssertionError("network")), \
                    patch.object(xaur, "inspect", side_effect=AssertionError("git")), \
                    contextlib.redirect_stdout(StringIO()):
                src = xaur.prepare(port, cache, True)
                expected = port.archive if port.build_archive else port.recipe.name + ".c"
                self.assertEqual(src.name, expected)
                self.assertEqual(src.read_bytes(), (original_cache / expected).read_bytes())
                for name in ("commit", *port.digests):
                    with self.subTest(name=name):
                        target = cache / name
                        original = target.read_bytes()
                        target.write_bytes(original + b"bad")
                        with self.assertRaises(ValueError):
                            xaur.prepare(port, cache, True)
                        self.assertEqual(target.read_bytes(), original + b"bad")
                        target.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
