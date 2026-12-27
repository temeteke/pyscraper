"""Unit tests for servers/playwright_node.py.

The node is stateless: launch-server config for any browser, headed for
noVNC, with proxy env reflected and endpoints rewritten to the advertised
host.

The entrypoint tests execute the real shell script with stubbed binaries,
and ``subprocess.run`` is mocked by an autouse conftest fixture, so the
module opts out with ``no_mock_subprocess``.
"""

import importlib.util
import os
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.no_mock_subprocess

SERVER_PATH = Path(__file__).resolve().parent.parent / "servers" / "playwright_node.py"


def _load_server(monkeypatch, env=None):
    for key in (
        "PLAYWRIGHT_BROWSER",
        "PLAYWRIGHT_PORT",
        "PLAYWRIGHT_NODE_NAME",
        "PLAYWRIGHT_ADVERTISE_HOST",
        "PLAYWRIGHT_HUB_URL",
        "PLAYWRIGHT_HUB_REGISTER_INTERVAL",
        "PLAYWRIGHT_SCREEN_WIDTH",
        "PLAYWRIGHT_SCREEN_HEIGHT",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "NO_PROXY",
        "no_proxy",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PLAYWRIGHT_HUB_URL", "")
    for key, value in (env or {}).items():
        monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location("playwright_node", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestLaunchConfig:
    def test_defaults_stateless_headed(self, monkeypatch):
        server = _load_server(monkeypatch)
        config = server._launch_config()
        assert config["port"] == 3000
        assert config["host"] == "0.0.0.0"
        assert config["headless"] is False
        assert "proxy" not in config

    def test_chromium_automation_flags(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_BROWSER": "chromium"})
        config = server._launch_config()
        assert config["args"] == [
            "--disable-blink-features=AutomationControlled",
            "--window-size=1280,720",
            "--window-position=0,0",
        ]
        assert config["ignoreDefaultArgs"] == ["--enable-automation"]
        assert "--start-maximized" not in config["args"]

    def test_chromium_window_follows_screen_env(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_BROWSER": "chromium",
                "PLAYWRIGHT_SCREEN_WIDTH": "1920",
                "PLAYWRIGHT_SCREEN_HEIGHT": "1080",
            },
        )
        config = server._launch_config()
        assert "--window-size=1920,1080" in config["args"]
        assert "--window-position=0,0" in config["args"]

    def test_firefox_has_no_chromium_flags(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_BROWSER": "firefox"})
        config = server._launch_config()
        assert config["args"] == ["-width", "1280", "-height", "720"]
        assert config["ignoreDefaultArgs"] == ["-foreground"]

    def test_firefox_window_follows_screen_env(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_BROWSER": "firefox",
                "PLAYWRIGHT_SCREEN_WIDTH": "1920",
                "PLAYWRIGHT_SCREEN_HEIGHT": "1080",
            },
        )
        config = server._launch_config()
        assert config["args"] == ["-width", "1920", "-height", "1080"]

    def test_webkit_has_no_window_flags(self, monkeypatch):
        # MiniBrowser has no window-size flag and --full-screen only applies
        # to a startup window, which never exists (Playwright launches with
        # --no-startup-window). The WebKit window follows the session
        # viewport instead, so no launch flags are set here.
        server = _load_server(monkeypatch, {"PLAYWRIGHT_BROWSER": "webkit"})
        config = server._launch_config()
        assert "args" not in config
        assert "ignoreDefaultArgs" not in config

    def test_proxy_https_preferred(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {
                "HTTP_PROXY": "http://http-proxy:8080",
                "HTTPS_PROXY": "http://https-proxy:8080",
                "NO_PROXY": "localhost",
            },
        )
        config = server._launch_config()
        assert config["proxy"]["server"] == "http://https-proxy:8080"
        assert config["proxy"]["bypass"] == "localhost"

    def test_port_from_env(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_PORT": "3002"})
        assert server._launch_config()["port"] == 3002
        assert server.PORT == 3002


class TestRewriteEndpoint:
    def test_ws_endpoint_line(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_ADVERTISE_HOST": "pw-chromium"})
        out = server._rewrite_endpoint("WS_ENDPOINT=ws://0.0.0.0:3000/abc123")
        assert out == "ws://pw-chromium:3000/abc123"

    def test_bare_ws_line(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_ADVERTISE_HOST": "pw-firefox"})
        out = server._rewrite_endpoint("ws://127.0.0.1:3000/def456")
        assert out == "ws://pw-firefox:3000/def456"

    def test_missing_port_falls_back(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {"PLAYWRIGHT_ADVERTISE_HOST": "pw-webkit", "PLAYWRIGHT_PORT": "3000"},
        )
        out = server._rewrite_endpoint("ws://127.0.0.1/abc")
        assert out == "ws://pw-webkit:3000/abc"

    def test_bad_scheme_rejected(self, monkeypatch):
        import pytest

        server = _load_server(monkeypatch, {"PLAYWRIGHT_ADVERTISE_HOST": "pw-x"})
        with pytest.raises(ValueError, match="scheme"):
            server._rewrite_endpoint("http://127.0.0.1:3000/abc")

    def test_invalid_port_rejected(self, monkeypatch):
        import pytest

        server = _load_server(monkeypatch, {"PLAYWRIGHT_ADVERTISE_HOST": "pw-x"})
        with pytest.raises(ValueError, match="port"):
            server._rewrite_endpoint("ws://127.0.0.1:999999/abc")

    def test_invalid_port_env_fails_fast(self, monkeypatch):
        import pytest

        with pytest.raises(SystemExit, match="PLAYWRIGHT_PORT"):
            _load_server(monkeypatch, {"PLAYWRIGHT_PORT": "bogus"})

    def test_out_of_range_port_fails_fast(self, monkeypatch):
        import pytest

        for bad in ("0", "-1", "65536"):
            with pytest.raises(SystemExit, match="PLAYWRIGHT_PORT"):
                _load_server(monkeypatch, {"PLAYWRIGHT_PORT": bad})

    def test_launch_config_without_proxy(self, monkeypatch):
        server = _load_server(monkeypatch)
        assert "proxy" not in server._launch_config()


class TestScreenSize:
    @pytest.mark.parametrize(
        "env, expected",
        [
            (None, (1280, 720)),
            (
                {"PLAYWRIGHT_SCREEN_WIDTH": "1920", "PLAYWRIGHT_SCREEN_HEIGHT": "1080"},
                (1920, 1080),
            ),
        ],
    )
    def test_screen_size_from_env(self, monkeypatch, env, expected):
        server = _load_server(monkeypatch, env)
        assert server._screen_size() == expected

    @pytest.mark.parametrize(
        "env",
        [
            {"PLAYWRIGHT_SCREEN_WIDTH": "bogus"},
            {"PLAYWRIGHT_SCREEN_HEIGHT": "bogus"},
            {"PLAYWRIGHT_SCREEN_WIDTH": "0"},
            {"PLAYWRIGHT_SCREEN_HEIGHT": "-1"},
            {"PLAYWRIGHT_SCREEN_WIDTH": ""},
        ],
    )
    def test_invalid_screen_size_fails_fast(self, monkeypatch, env):
        server = _load_server(monkeypatch, env)
        with pytest.raises(SystemExit, match="PLAYWRIGHT_SCREEN"):
            server._screen_size()


class TestNodeEntrypointGeometry:
    """Run the real entrypoint with stubbed X11/noVNC/python binaries.

    The script ends with ``exec python``; a stub ``python`` on PATH records
    its args and exits 0, while ``sh -x`` exposes the expanded Xvfb line.
    """

    ENTRYPOINT = (
        Path(__file__).resolve().parent.parent / "servers" / "playwright-entrypoint-node.sh"
    )

    def _run(self, tmp_path, monkeypatch, env=None):
        import os
        import subprocess

        bindir = tmp_path / "bin"
        bindir.mkdir(exist_ok=True)
        for name in ("Xvfb", "x11vnc", "sleep", "python"):
            stub = bindir / name
            stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{tmp_path}/calls.log"\n')
            stub.chmod(0o755)
        run_env = {k: v for k, v in os.environ.items() if k.startswith("PLAYWRIGHT_")}
        run_env["PATH"] = str(bindir) + os.pathsep + "/usr/bin" + os.pathsep + "/bin"
        run_env.update(env or {})
        calls_path = tmp_path / "calls.log"
        calls_path.unlink(missing_ok=True)
        proc = subprocess.run(
            ["sh", "-x", str(self.ENTRYPOINT)],
            env=run_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode == 0:
            # The real entrypoint backgrounds Xvfb/x11vnc and the tests
            # stub `sleep` to exit immediately. Wait for those background
            # stubs to record their invocations before reading the log.
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                calls = calls_path.read_text() if calls_path.exists() else ""
                if all(marker in calls for marker in ("Xvfb ", "x11vnc ", "python ")):
                    break
                time.sleep(0.01)
        calls = calls_path.read_text() if calls_path.exists() else ""
        return proc, proc.stderr, calls

    def test_default_geometry(self, tmp_path, monkeypatch):
        proc, trace, calls = self._run(tmp_path, monkeypatch)
        assert proc.returncode == 0, trace
        assert "Xvfb :99 -screen 0 1280x720x24" in calls
        assert "python /app/playwright_node.py" in calls

    def test_custom_geometry(self, tmp_path, monkeypatch):
        proc, trace, calls = self._run(
            tmp_path,
            monkeypatch,
            {"PLAYWRIGHT_SCREEN_WIDTH": "1920", "PLAYWRIGHT_SCREEN_HEIGHT": "1080"},
        )
        assert proc.returncode == 0, trace
        assert "Xvfb :99 -screen 0 1920x1080x24" in calls

    @pytest.mark.parametrize(
        "env",
        [
            {"PLAYWRIGHT_SCREEN_WIDTH": "bogus"},
            {"PLAYWRIGHT_SCREEN_HEIGHT": "0"},
            {"PLAYWRIGHT_SCREEN_WIDTH": ""},
        ],
    )
    def test_invalid_geometry_fails_fast(self, tmp_path, monkeypatch, env):
        proc, trace, calls = self._run(tmp_path, monkeypatch, env)
        assert proc.returncode != 0
        assert "PLAYWRIGHT_SCREEN" in trace
        assert "Xvfb " not in calls

    def test_no_window_manager_started(self, tmp_path, monkeypatch):
        # No WM is used for any browser: Chromium uses explicit size
        # flags, Firefox sizes its startup window with -width/-height
        # while per-page windows follow the session viewport, and WebKit
        # follows the session viewport. openbox must never be launched
        # by the entrypoint.
        for browser in ("chromium", "firefox", "webkit"):
            proc, trace, calls = self._run(tmp_path, monkeypatch, {"PLAYWRIGHT_BROWSER": browser})
            assert proc.returncode == 0, trace
            assert "openbox " not in calls

    def test_stale_x11_lock_removed(self, tmp_path, monkeypatch):
        # A restart reuses the container filesystem: a stale X11 lock from
        # the previous Xvfb must be removed before the new one binds :99,
        # or it exits with "Server is already active". /tmp paths are fixed
        # by X11 convention, so skip when a real local :99 exists.
        import os

        lock, socket = "/tmp/.X99-lock", "/tmp/.X11-unix/X99"
        if os.path.exists(lock) or os.path.exists(socket):
            pytest.skip("local X display :99 in use")
        os.makedirs("/tmp/.X11-unix", exist_ok=True)
        Path(lock).write_text("stale")
        Path(socket).write_text("stale")
        try:
            proc, trace, calls = self._run(tmp_path, monkeypatch)
            assert proc.returncode == 0, trace
            assert "Xvfb :99" in calls
            assert not os.path.exists(lock)
            assert not os.path.exists(socket)
        finally:
            for stale in (lock, socket):
                try:
                    os.remove(stale)
                except OSError:
                    pass


class TestPlainNodeLaunchWait:
    def _fake_proc(self, stdout):
        from unittest.mock import MagicMock

        proc = MagicMock()
        proc.stdout = stdout
        return proc

    def test_reports_endpoint(self, monkeypatch):
        import os
        from unittest.mock import patch

        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_ADVERTISE_HOST": "pw-chromium-node",
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
            },
        )
        r, w = os.pipe()
        os.write(w, b"WS_ENDPOINT=ws://0.0.0.0:3000/abc\n")
        os.close(w)
        registered = []
        monkeypatch.setattr(server, "_register", lambda *a, **k: registered.append((a, k)))
        monkeypatch.setattr(server, "_unregister", lambda: None)
        with open(r, "r") as stdout:
            with patch.object(server.subprocess, "Popen", return_value=self._fake_proc(stdout)):
                server._plain_node()
        assert [c[0][0] for c in registered] == ["ws://pw-chromium-node:3000/abc"]

    def test_silent_launch_server_times_out(self, monkeypatch):
        import os
        from unittest.mock import patch

        import pytest

        server = _load_server(monkeypatch)
        monkeypatch.setattr(server, "LAUNCH_WAIT_TIMEOUT", 1)
        r, w = os.pipe()  # writer held open: no data, no EOF -> select must time out
        try:
            proc = self._fake_proc(os.fdopen(r, "r"))
            monkeypatch.setattr(server, "_register", lambda *a: None)
            monkeypatch.setattr(server, "_unregister", lambda: None)
            with patch.object(server.subprocess, "Popen", return_value=proc):
                with pytest.raises(RuntimeError, match="did not report WS_ENDPOINT"):
                    server._plain_node()
            proc.terminate.assert_called_once_with()
            proc.wait.assert_called_once_with(timeout=5)
        finally:
            os.close(w)

    def test_stubborn_launch_server_killed(self, monkeypatch):
        import os
        from unittest.mock import patch

        import pytest

        server = _load_server(monkeypatch)
        monkeypatch.setattr(server, "LAUNCH_WAIT_TIMEOUT", 1)
        r, w = os.pipe()
        try:
            proc = self._fake_proc(os.fdopen(r, "r"))
            proc.wait.side_effect = server.subprocess.TimeoutExpired("cmd", 5)
            monkeypatch.setattr(server, "_register", lambda *a: None)
            monkeypatch.setattr(server, "_unregister", lambda: None)
            with patch.object(server.subprocess, "Popen", return_value=proc):
                with pytest.raises(RuntimeError, match="did not report WS_ENDPOINT"):
                    server._plain_node()
            proc.kill.assert_called_once_with()
        finally:
            os.close(w)


class TestHeartbeat:
    def test_interval_default(self, monkeypatch):
        server = _load_server(monkeypatch)
        assert server.REGISTER_INTERVAL == 10

    def test_interval_env(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_HUB_REGISTER_INTERVAL": "3"})
        assert server.REGISTER_INTERVAL == 3

    @pytest.mark.parametrize("bad", ["bogus", "0", "-1", ""])
    def test_invalid_interval_fails_fast(self, monkeypatch, bad):
        import pytest

        with pytest.raises(SystemExit, match="PLAYWRIGHT_HUB_REGISTER_INTERVAL"):
            _load_server(monkeypatch, {"PLAYWRIGHT_HUB_REGISTER_INTERVAL": bad})

    def test_disabled_without_hub_url(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_HUB_URL": ""})
        assert server._start_heartbeat("ws://x:3000/y") is None

    def test_registers_immediately(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
                "PLAYWRIGHT_HUB_REGISTER_INTERVAL": "3600",
            },
        )
        calls = []
        monkeypatch.setattr(server, "_register", lambda *a, **k: calls.append((a, k)))
        # The first registration is synchronous: it lands before
        # _start_heartbeat returns (no sleep needed).
        stop, thread = server._start_heartbeat("ws://node:3000/abc")
        try:
            assert [c[0][0] for c in calls] == ["ws://node:3000/abc"]
            assert calls[0][1] == {"retries": 5}
        finally:
            stop.set()
            thread.join(timeout=5)

    def test_heartbeat_repeats_on_interval(self, monkeypatch):
        import threading
        import time

        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
                "PLAYWRIGHT_BROWSER": "chromium",
                "PLAYWRIGHT_NODE_NAME": "chromium",
            },
        )
        monkeypatch.setattr(server, "REGISTER_INTERVAL", 0.01)
        calls = []
        lock = threading.Lock()

        def _record(endpoint, retries=1):
            with lock:
                calls.append(((endpoint,), {"retries": retries}))

        monkeypatch.setattr(server, "_register", _record)
        stop, thread = server._start_heartbeat("ws://node:3000/abc")
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with lock:
                    if len(calls) >= 3:
                        break
                time.sleep(0.01)
            with lock:
                assert len(calls) >= 3
                assert {a[0] for (a, _) in calls} == {"ws://node:3000/abc"}
                # Periodic beats are single-attempt; only the first
                # synchronous registration retries.
                assert calls[0][1] == {"retries": 5}
                assert all(k == {"retries": 1} for (_, k) in calls[1:])
        finally:
            stop.set()
            thread.join(timeout=5)

    def test_heartbeat_survives_register_failure(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
                "PLAYWRIGHT_HUB_REGISTER_INTERVAL": "3600",
            },
        )
        calls = []

        def _flaky(endpoint, retries=1):
            calls.append(endpoint)
            raise RuntimeError("boom")

        monkeypatch.setattr(server, "_register", _flaky)
        # Synchronous first registration must not propagate the failure
        # to the caller, and must still arm the background thread.
        stop, thread = server._start_heartbeat("ws://node:3000/abc")
        try:
            assert calls == ["ws://node:3000/abc"]
            assert stop is not None
        finally:
            stop.set()
            thread.join(timeout=5)

    def test_heartbeat_stops_when_signalled(self, monkeypatch):
        import time

        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
                "PLAYWRIGHT_HUB_REGISTER_INTERVAL": "3600",
            },
        )
        calls = []
        monkeypatch.setattr(server, "_register", lambda *a, **k: calls.append((a, k)))
        stop, thread = server._start_heartbeat("ws://node:3000/abc")
        assert stop is not None
        stop.set()
        thread.join(timeout=5)
        count = len(calls)
        time.sleep(0.05)
        assert len(calls) == count  # no further registrations after stop+join

    def test_register_payload_shape(self, monkeypatch):
        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_BROWSER": "firefox",
                "PLAYWRIGHT_NODE_NAME": "firefox",
            },
        )
        assert server._register_payload("ws://node:3000/abc") == {
            "name": "firefox",
            "browser": "firefox",
            "ws_endpoint": "ws://node:3000/abc",
        }

    def test_plain_node_starts_and_stops_heartbeat(self, monkeypatch):
        import os
        from unittest.mock import patch

        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
                "PLAYWRIGHT_ADVERTISE_HOST": "pw-chromium-node",
            },
        )
        r, w = os.pipe()
        os.write(w, b"WS_ENDPOINT=ws://0.0.0.0:3000/abc\n")
        os.close(w)
        registered = []
        monkeypatch.setattr(server, "_register", lambda *a, **k: registered.append((a, k)))
        unregistered = []
        monkeypatch.setattr(server, "_unregister", lambda: unregistered.append(True))
        heartbeats = []
        real_start = server._start_heartbeat

        def _track(endpoint):
            heartbeat = real_start(endpoint)
            heartbeats.append(heartbeat)
            return heartbeat

        monkeypatch.setattr(server, "_start_heartbeat", _track)
        from unittest.mock import MagicMock

        proc = MagicMock()
        with open(r, "r") as stdout:
            proc.stdout = stdout
            with patch.object(server.subprocess, "Popen", return_value=proc):
                server._plain_node()
        assert [c[0][0] for c in registered] == ["ws://pw-chromium-node:3000/abc"]
        assert unregistered == [True]
        assert len(heartbeats) == 1
        stop, thread = heartbeats[0]
        assert stop.is_set()
        assert not thread.is_alive()

    def test_shutdown_join_prevents_post_unregister_register(self, monkeypatch):
        """Regression: no registration may land after /unregister.

        Simulates a beat blocked inside _register while shutdown runs:
        the stop+join in _plain_node must hold _unregister until the
        in-flight beat completes.
        """
        import threading
        import time

        server = _load_server(
            monkeypatch,
            {
                "PLAYWRIGHT_HUB_URL": "http://hub:4001",
                "PLAYWRIGHT_HUB_REGISTER_INTERVAL": "3600",
            },
        )
        entered = threading.Event()
        release = threading.Event()
        order = []
        lock = threading.Lock()
        calls = []

        def _blocking_register(endpoint, retries=1):
            with lock:
                calls.append((endpoint, retries))
                if len(calls) == 1:
                    return  # first synchronous beat passes through
                order.append(("register-start", endpoint))
            entered.set()
            assert release.wait(timeout=5)
            with lock:
                order.append(("register-done", endpoint))

        monkeypatch.setattr(server, "_register", _blocking_register)
        monkeypatch.setattr(server, "REGISTER_INTERVAL", 0.01)
        stop, thread = server._start_heartbeat("ws://node:3000/abc")
        assert entered.wait(timeout=5)  # a periodic beat is now in flight
        finished = []

        def _shutdown():
            stop.set()
            thread.join(timeout=10)
            finished.append(True)
            with lock:
                order.append(("unregister", None))

        shutdown_thread = threading.Thread(target=_shutdown)
        shutdown_thread.start()
        time.sleep(0.05)
        # While the beat is blocked, shutdown must not have proceeded.
        with lock:
            assert ("unregister", None) not in order
        release.set()
        shutdown_thread.join(timeout=10)
        assert finished == [True]
        with lock:
            # Strict order: in-flight register completes, then unregister.
            assert order == [
                ("register-start", "ws://node:3000/abc"),
                ("register-done", "ws://node:3000/abc"),
                ("unregister", None),
            ]

    def test_register_logged_reports_unexpected_errors(self, monkeypatch, capsys):
        server = _load_server(
            monkeypatch,
            {"PLAYWRIGHT_HUB_URL": "http://hub:4001"},
        )

        def _broken(endpoint, retries=1):
            raise ValueError("bad hub url")

        monkeypatch.setattr(server, "_register", _broken)
        server._register_logged("ws://node:3000/abc", retries=1)
        err = capsys.readouterr().err
        assert "hub /register failed" in err
        assert "bad hub url" in err


class TestEnvDefaults:
    def test_node_name_default(self, monkeypatch):
        server = _load_server(monkeypatch, {"PLAYWRIGHT_BROWSER": "webkit"})
        assert server.NODE_NAME == "webkit-node"

    def test_no_profile_or_cdp_settings(self, monkeypatch):
        server = _load_server(monkeypatch)
        assert not hasattr(server, "PROFILE")
        assert not hasattr(server, "CDP_PORT")
        assert "PLAYWRIGHT_PROFILE" not in os.environ


class TestNodeSelfContained:
    def test_no_pyscraper_import(self):
        # The node image ships only playwright: importing pyscraper would
        # pull fake_useragent/lxml/etc. and crash at container boot.
        source = SERVER_PATH.read_text()
        assert "from pyscraper" not in source
        assert "import pyscraper" not in source

    def test_no_pyscraper_copy_in_dockerfile(self):
        node_docker = (
            Path(__file__).resolve().parent.parent / "Dockerfile.playwright-node"
        ).read_text()
        assert "COPY pyscraper" not in node_docker

    def test_loads_without_pyscraper_installed(self, monkeypatch, tmp_path):
        # Simulate the node image: playwright_node.py alone on sys.path,
        # with any pyscraper package hidden.
        import shutil
        import sys

        target = tmp_path / "playwright_node.py"
        shutil.copy(SERVER_PATH, target)
        monkeypatch.syspath_prepend(str(tmp_path))
        hidden = {
            k: v for k, v in sys.modules.items() if k == "pyscraper" or k.startswith("pyscraper.")
        }
        for k in hidden:
            del sys.modules[k]
        try:
            assert "pyscraper" not in sys.modules
            spec = importlib.util.spec_from_file_location("pw_server_isolated", target)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            assert module._get_env_anycase("HTTP_PROXY") is None
            assert "pyscraper" not in sys.modules
        finally:
            sys.modules.update(hidden)

    def test_helper_matches_client(self, monkeypatch):
        # The vendored helper must behave like the client original.
        from pyscraper.webpage.helpers import _get_env_anycase as client_helper

        server = _load_server(monkeypatch)
        for key, value in (("HTTP_PROXY", "http://proxy:8080"), ("NO_PROXY", "localhost")):
            monkeypatch.setenv(key, value)
            monkeypatch.setenv(key.lower(), value + "-lower")
            assert server._get_env_anycase(key) == client_helper(key)
            monkeypatch.delenv(key.lower())
            assert server._get_env_anycase(key) == client_helper(key)
