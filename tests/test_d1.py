"""D1:打包(pyproject.toml → plc-st 指令)、題庫隨套件安裝、serve --host、/api/version、Dockerfile。

實際「pip install 後在 repo 外執行」由 tools/check_install.py 驗證(CI package job;本機見 docs/test_report_D1.md),
這裡檢查設定一致性,並以 in-process 伺服器跑 check_install 的 --url 模式。
"""
import contextlib
import fnmatch
import io
import json
import os
import re
import subprocess
import sys
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import check_install  # noqa: E402
import plc_st  # noqa: E402
from plc_st import cli  # noqa: E402
from plc_st.benchmark import TASK_DIR, load_tasks  # noqa: E402
from plc_st.web import State, handle, make_server  # noqa: E402

try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None


def _read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


@unittest.skipIf(tomllib is None, "tomllib 需要 Python 3.11+")
class Pyproject(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
            cls.cfg = tomllib.load(f)

    def test_console_script(self):
        self.assertEqual(self.cfg["project"]["scripts"], {"plc-st": "plc_st.cli:main"})
        self.assertTrue(callable(cli.main))

    def test_version_from_package(self):
        self.assertIn("version", self.cfg["project"]["dynamic"])
        self.assertEqual(self.cfg["tool"]["setuptools"]["dynamic"]["version"], {"attr": "plc_st.__version__"})

    def test_core_has_no_dependencies_xsd_extra(self):
        self.assertEqual(self.cfg["project"]["dependencies"], [])
        self.assertTrue(any(d.startswith("lxml") for d in self.cfg["project"]["optional-dependencies"]["xsd"]))
        self.assertEqual(self.cfg["project"]["requires-python"], ">=3.10")

    def test_every_data_file_is_packaged(self):
        """plc_st/ 底下每個非 .py 檔都要被 package-data 涵蓋(否則安裝版缺 Web UI / XSD / 題庫)。"""
        st = self.cfg["tool"]["setuptools"]
        self.assertEqual(st["packages"], ["plc_st"])
        self.assertIs(st["include-package-data"], False)
        globs = st["package-data"]["plc_st"]
        pkg = os.path.join(ROOT, "plc_st")
        missing = []
        for dp, dns, fns in os.walk(pkg):
            dns[:] = [d for d in dns if d != "__pycache__"]
            for fn in fns:
                if fn.endswith((".py", ".pyc")):
                    continue
                rel = os.path.relpath(os.path.join(dp, fn), pkg).replace(os.sep, "/")
                if not any(fnmatch.fnmatchcase(rel, g) and rel.count("/") == g.count("/") for g in globs):
                    missing.append(rel)
        self.assertEqual(missing, [])

    def test_no_python_subpackages(self):
        """packages 只列 plc_st:子資料夾不可以有 .py(否則不會被安裝)。"""
        for dp, dns, fns in os.walk(os.path.join(ROOT, "plc_st")):
            dns[:] = [d for d in dns if d != "__pycache__"]
            if os.path.abspath(dp) != os.path.join(ROOT, "plc_st"):
                self.assertFalse([f for f in fns if f.endswith(".py")], dp)


class Version(unittest.TestCase):
    def test_pep440(self):
        self.assertRegex(plc_st.__version__, r"^\d+\.\d+\.\d+((a|b|rc)\d+)?$")

    def test_cli_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
            cli.main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertTrue(out.getvalue().strip().endswith(plc_st.__version__))

    def test_prog_name(self):
        with mock.patch.object(sys, "argv", ["/venv/bin/plc-st"]):
            self.assertEqual(cli._prog(), "plc-st")
        with mock.patch.object(sys, "argv", ["/repo/plc_st/__main__.py"]):
            self.assertEqual(cli._prog(), "python -m plc_st")

    def test_api_version(self):
        code, body = handle("GET", "/api/version", {}, State())
        self.assertEqual(code, 200)
        self.assertEqual(body["version"], plc_st.__version__)
        self.assertRegex(body["python"], r"^3\.\d+")

    def test_ui_about_card(self):
        html = _read("plc_st/web/index.html")
        self.assertIn('id="aboutcard"', html)
        self.assertIn("api('/api/version')", html)


class BenchmarkInPackage(unittest.TestCase):
    def test_task_dir_inside_package(self):
        self.assertEqual(os.path.dirname(TASK_DIR), os.path.dirname(os.path.abspath(plc_st.__file__)))
        self.assertEqual(len(load_tasks()), 30)

    def test_old_location_gone(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "tests", "benchmark", "tasks")))


class ServeHost(unittest.TestCase):
    def _serve(self, *args):
        p = subprocess.Popen([sys.executable, "-m", "plc_st", "serve", "--port", "0", *args], cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        try:
            out = p.stdout.readline()
            err = p.stderr.readline() if "0.0.0.0" in out else ""
        finally:
            p.terminate()
            p.communicate(timeout=10)
        return out, err

    def test_default_loopback(self):
        out, _ = self._serve()
        self.assertRegex(out, r"^serving on http://127\.0\.0\.1:\d+$")

    def test_all_interfaces_warns(self):
        out, err = self._serve("--host", "0.0.0.0")
        self.assertIn("serving on http://0.0.0.0:", out)
        self.assertIn("沒有登入驗證", err)
        self.assertIn("API 金鑰", err)

    def test_make_server_host(self):
        srv = make_server(host="0.0.0.0", port=0)
        try:
            self.assertEqual(srv.server_address[0], "0.0.0.0")
        finally:
            srv.server_close()


class CheckInstallUrl(unittest.TestCase):
    """tools/check_install.py --url 對 in-process 伺服器:全部通過。"""

    def test_url_mode(self):
        srv = make_server(port=0)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = check_install.main(["--url", f"http://127.0.0.1:{srv.server_address[1]}"])
            self.assertEqual(rc, 0, out.getvalue())
            self.assertIn("失敗 0", out.getvalue())
            self.assertIn("/api/version", out.getvalue())
        finally:
            srv.shutdown()
            srv.server_close()

    def test_url_unreachable(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = check_install.main(["--url", "http://127.0.0.1:9", "--wait", "0.5"])
        self.assertEqual(rc, 1)


class Docker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df = _read("Dockerfile")
        cls.ignore = [l.strip() for l in _read(".dockerignore").splitlines() if l.strip() and not l.startswith("#")]

    def test_serve_all_interfaces_in_container(self):
        cmd = json.loads(re.search(r"^CMD (\[.*\])$", self.df, re.M).group(1))
        self.assertEqual(cmd[:2], ["plc-st", "serve"])
        self.assertEqual(cmd[cmd.index("--host") + 1], "0.0.0.0")
        port = cmd[cmd.index("--port") + 1]
        self.assertIn(f"EXPOSE {port}", self.df)
        self.assertIn(f"127.0.0.1:{port}:{port}", self.df)  # 說明建議只綁本機

    def test_installs_wheel_with_xsd_non_root(self):
        self.assertIn("pip wheel", self.df)
        self.assertIn("[xsd]", self.df)
        self.assertRegex(self.df, r"(?m)^USER (?!root)\w+")
        self.assertIn("HEALTHCHECK", self.df)
        self.assertIn("/api/profiles", self.df)

    def test_copy_sources_exist_and_not_ignored(self):
        for line in re.findall(r"(?m)^COPY (?!--from)(.+)$", self.df):
            for src in line.split()[:-1]:
                self.assertTrue(os.path.exists(os.path.join(ROOT, src)), src)
                self.assertNotIn(src.rstrip("/"), self.ignore, src)

    def test_context_excludes_repo_noise(self):
        for x in (".git", "tests", "docs", "tools"):
            self.assertIn(x, self.ignore)


class CiPackageJob(unittest.TestCase):
    def test_ci_builds_installs_and_docker(self):
        yml = _read(".github/workflows/ci.yml")
        self.assertIn("python -m build", yml)
        self.assertIn("tools/check_install.py --bin", yml)
        self.assertIn("docker build", yml)
        self.assertIn("tools/check_install.py --url", yml)
        self.assertIn("node tests/ui_d1.js", yml)


if __name__ == "__main__":
    unittest.main()
