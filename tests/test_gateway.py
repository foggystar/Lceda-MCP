"""Offline service setup tests. No real user settings, Node or EDA required."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from scripts import setup_gateway as setup


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base / "service"
        self.zip = self.base / "service.zip"
        self.files = {k: b"test" for k in setup.FILES}
        self.pin = hashlib.sha256(self.files["bridge.mjs"]).hexdigest()

    def make(self, **config):
        cfg = {"host": "127.0.0.1", "allowRemote": False, **config}
        self.files["config.json"] = json.dumps(cfg).encode()
        with zipfile.ZipFile(self.zip, "w") as z:
            for k, data in self.files.items():
                z.writestr(k, data)
            z.writestr("tokens.json", "private")
            z.writestr("../unexpected", "not an installer")

    def test_repeat_is_safe_and_only_known_files_installed(self):
        self.make()
        for _ in range(2):
            setup.provision(self.zip, self.out, self.pin)
        self.assertEqual(set(p.name for p in self.out.iterdir()), set(setup.FILES))
        self.assertFalse((self.base / "unexpected").exists())
        (self.out / "bridge.mjs").write_bytes(b"local edit")
        with self.assertRaises(ValueError):
            setup.provision(self.zip, self.out, self.pin)
        self.assertEqual((self.out / "bridge.mjs").read_bytes(), b"local edit")

    def test_remote_and_credentials_rejected(self):
        for config in ({"host": "0.0.0.0"}, {"allowRemote": True}, {"token": "fake"}):
            self.make(**config)
            with self.subTest(config=config), self.assertRaises(ValueError):
                setup.provision(self.zip, self.out, self.pin)
            self.assertFalse(self.out.exists())

    def test_changed_code_and_incomplete_package_rejected(self):
        self.make()
        with self.assertRaises(ValueError):
            setup.provision(self.zip, self.out, setup.PIN)
        del self.files["README.txt"]
        self.make()
        with self.assertRaises(ValueError):
            setup.provision(self.zip, self.out, self.pin)
        self.assertFalse(self.out.exists())

    def test_different_existing_server_is_not_replaced(self):
        config = self.base / "config.toml"
        before = '[mcp_servers.easyeda-gateway]\ncommand="another-server"\n'
        config.write_text(before, encoding="utf8")
        with patch.dict(os.environ, {"CODEX_HOME": str(self.base)}), \
             patch.object(setup.shutil, "which", side_effect=lambda cmd: cmd), \
             patch.object(setup.subprocess, "run") as run, self.assertRaises(ValueError):
            setup.register(self.out)
        run.assert_not_called()
        self.assertEqual(config.read_text(encoding="utf8"), before)
