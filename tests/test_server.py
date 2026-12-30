import http.client
import io
import json
import subprocess
import threading

import pytest
from PIL import Image

from termtheme import ai, palette, patterns, server, store

REAL_RUN = subprocess.run


def mock_claude(monkeypatch, fake):
    """Replace only `claude`; other subprocesses (wslpath) keep working."""
    def run(command, **kwargs):
        return (fake if command[0] == "claude" else REAL_RUN)(command, **kwargs)

    monkeypatch.setattr(ai.subprocess, "run", run)


@pytest.fixture
def app(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    settings.write_text('{"profiles": {"defaults": {}, "list": []}, "schemes": []}')
    monkeypatch.setenv("TERMTHEME_SETTINGS", str(settings))
    monkeypatch.setenv("TERMTHEME_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(server, "SCREEN", (320, 180))

    def no_cli(*args, **kwargs):
        raise FileNotFoundError("claude")

    mock_claude(monkeypatch, no_cli)
    httpd = server.create_server(0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    def call(method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        if response.getheader("Content-Type", "").startswith("application/json"):
            data = json.loads(data)
        return response.status, data

    call.port, call.settings = port, settings
    yield call
    httpd.shutdown()
    httpd.server_close()


def png(fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", (64, 40), (30, 90, 160)).save(out, fmt)
    return out.getvalue()


def fake_claude(monkeypatch, answer, seen=None):
    def run(command, **kwargs):
        if seen is not None:
            seen.append((command, kwargs))
        reply = {"type": "result", "is_error": False, "structured_output": answer}
        return subprocess.CompletedProcess(command, 0, json.dumps(reply), "")

    mock_claude(monkeypatch, run)


def defaults(call):
    return json.loads(call.settings.read_text())["profiles"]["defaults"]


def test_builtins_and_static(app):
    status, data = app("GET", "/api/themes")
    assert status == 200 and len(data["themes"]) >= 8 and data["selected"] is None
    kinds = [t["pattern"]["kind"] for t in data["themes"]]
    assert kinds.count("hanji") == 3
    assert len(set(kinds)) == len(kinds) - 2  # only the hanji themes share a kind
    for path in ("/", "/app.js", "/style.css"):
        assert app("GET", path)[0] == 200
    status, image = app("GET", "/api/themes/cherry/preview.png?w=160&kind=waves")
    assert status == 200 and Image.open(io.BytesIO(image)).size == (160, 90)
    assert app("GET", "/../README.md")[0] == 404
    assert app("GET", "/api/themes/..%2f..%2fx/preview.png")[0] == 404
    assert app("DELETE", "/api/themes/cherry")[0] == 400
    assert app("GET", "/api/themes", headers={"Host": "evil.example"})[0] == 403


def test_apply_options_undo_reset(app):
    assert app("POST", "/api/themes/cherry/apply")[0] == 200
    first = defaults(app)["backgroundImage"]
    status, data = app("POST", "/api/themes/cherry/options",
                       {"pattern": {"kind": "waves", "scale": 99, "seed": 5}, "background": "bogus"})
    assert status == 200
    assert data["theme"]["pattern"]["kind"] == "waves" and data["theme"]["pattern"]["scale"] == 2.0
    assert data["theme"]["pattern"]["seed"] == 5 and data["theme"]["background"] == "pattern"
    assert defaults(app)["backgroundImage"] != first  # selected theme is re-applied
    assert app("GET", "/api/themes")[1]["selected"] == "cherry"
    assert app("POST", "/api/undo")[0] == 200
    assert defaults(app)["backgroundImage"] == first
    assert app("POST", "/api/reset")[0] == 200
    assert defaults(app) == {}
    assert app("POST", "/api/undo")[0] == 409


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Host": "localhost:1"},
                                     {"Origin": "http://evil.example"}, {"Origin": "null"}])
def test_foreign_host_and_origin_rejected(app, headers):
    before = app.settings.read_text()
    assert app("POST", "/api/themes/cherry/apply", {}, headers)[0] == 403
    assert app.settings.read_text() == before


def test_own_host_and_origin_accepted(app):
    headers = {"Host": "localhost:%d" % app.port, "Origin": "http://localhost:%d" % app.port}
    assert app("POST", "/api/themes/cherry/apply", {}, headers)[0] == 200


def test_bad_uploads(app):
    assert app("POST", "/api/themes/image", b"not an image")[0] == 415
    assert app("POST", "/api/themes/image", png("BMP"))[0] == 415
    conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    conn.putrequest("POST", "/api/themes/image")
    conn.putheader("Content-Length", str(server.MAX_UPLOAD + 1))
    conn.endheaders()
    assert conn.getresponse().status == 413
    conn.close()


def test_pixel_cap(app, monkeypatch):
    monkeypatch.setattr(server, "MAX_PIXELS", 100)
    assert app("POST", "/api/themes/image", png())[0] == 413


def test_image_theme_with_ai_then_delete(app, monkeypatch):
    seen = []
    fake_claude(monkeypatch, {"name": "푸른 창", "kind": "stars"}, seen)
    status, data = app("POST", "/api/themes/image", png())
    theme = data["theme"]
    assert status == 200 and data["ai"] is True
    assert (theme["name"], theme["pattern"]["kind"], theme["background"]) == ("푸른 창", "stars", "both")
    command, kwargs = seen[0]
    assert command[0] == "claude" and command[command.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in command and "--no-session-persistence" in command
    assert kwargs["timeout"] == 60 and "shell" not in kwargs and len(kwargs["input"]) < 300
    assert app("POST", "/api/themes/%s/apply" % theme["id"])[0] == 200
    assert app("DELETE", "/api/themes/" + theme["id"])[0] == 200
    assert store.get(theme["id"]) is None
    assert not list((store.data_dir() / "sources").iterdir())


def test_image_theme_without_ai(app):
    status, data = app("POST", "/api/themes/image", png("WEBP"))
    assert status == 200 and data["ai"] is False and data["theme"]["name"] == "그림 테마"
    assert data["theme"]["pattern"]["kind"] in patterns.KINDS


def test_text_theme_clamps_bad_ai_values(app, monkeypatch):
    fake_claude(monkeypatch, {"name": "  " + "가" * 80, "mode": "dark", "background": "#ffffff",
                              "foreground": "red", "accents": ["#000000", 5], "kind": "nope",
                              "scale": 100, "density": "x", "strength": -3})
    status, data = app("POST", "/api/themes/text", {"text": "밤바다"})
    theme = data["theme"]
    assert status == 200 and len(theme["name"]) == 24
    assert theme["pattern"]["kind"] == "waves" and theme["pattern"]["scale"] == 2.0
    assert theme["pattern"]["strength"] == 0.0 and len(theme["pattern"]["colors"]) >= 2
    scheme = theme["scheme"]
    assert palette.contrast(scheme["foreground"], scheme["background"]) >= 7


def test_text_theme_ai_failure_is_reported(app, monkeypatch):
    status, data = app("POST", "/api/themes/text", {"text": "밤바다"})
    assert status == 502 and "claude" in data["error"]

    def slow(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 60)

    mock_claude(monkeypatch, slow)
    status, data = app("POST", "/api/themes/text", {"text": "밤바다"})
    assert status == 502 and "60초" in data["error"]
    assert app("POST", "/api/themes/text", {"text": " "})[0] == 400


def test_effect_api(app):
    status, data = app("GET", "/api/themes")
    assert data["effect"] is None and data["speed"] == 1.0
    offered = [e["id"] for e in data["effects"]]
    assert {"night_sky", "ink", "sakura"} <= set(offered) <= set(server.EFFECTS)
    for ident in offered:
        status, data = app("POST", "/api/effect", {"effect": ident, "speed": 0.5})
        assert status == 200 and (data["effect"], data["speed"]) == (ident, 0.5)
    before = app.settings.read_text()
    for body in ({"effect": "../x"}, {"effect": ["ink"]}, {"effect": "ink", "speed": 9},
                 {"effect": "ink", "speed": "1"}, {"effect": "ink", "speed": float("nan")}):
        assert app("POST", "/api/effect", body)[0] == 400
    assert app("POST", "/api/effect", {"effect": None}, {"Origin": "http://evil.example"})[0] == 403
    assert app.settings.read_text() == before
    assert app("POST", "/api/effect", {"effect": None})[1]["effect"] is None
    assert "experimental.pixelShaderPath" not in defaults(app)
