"""Local web app. Binds 127.0.0.1 only."""
from __future__ import annotations

import functools
import io
import json
import os
import re
import tempfile
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageOps

from . import ai, palette, patterns, settings_io, store

WEB = Path(__file__).resolve().parent.parent / "web"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
MAX_UPLOAD = 20 * 1024 * 1024
MAX_JSON = 64 * 1024
MAX_PIXELS = 40_000_000
SCREEN = (2560, 1440)
# animated backgrounds; one is offered once termtheme/fx_<id>.hlsl exists
EFFECTS = {"night_sky": "밤하늘", "ink": "먹 번짐", "sakura": "벚꽃 흩날림", "rain": "비 오는 기와집",
           "fireflies": "반딧불 대숲", "mist": "수묵 산 안개", "aurora": "오로라", "ripple": "잔물결",
           "hologram": "홀로그램 격자"}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def load_upload(data):
    try:
        img = Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP", "GIF"))
        if img.width * img.height > MAX_PIXELS:
            raise ApiError(413, "그림이 너무 큽니다 (4천만 화소까지).")
        img.load()
        img = ImageOps.exif_transpose(img).convert("RGBA")
    except ApiError:
        raise
    except Exception:
        raise ApiError(415, "PNG, JPEG, WebP, GIF 그림만 올릴 수 있습니다.")
    img.thumbnail(SCREEN[:1] * 2)
    return img


def render(theme, size):
    return patterns.render(theme["pattern"], theme["scheme"], size,
                           store.load_source(theme), theme["background"])


@functools.lru_cache(maxsize=256)
def _thumbnail(key, width):
    out = io.BytesIO()
    render(json.loads(key), (width, width * 9 // 16)).save(out, "PNG")
    return out.getvalue()


def apply_theme(theme):
    folder = settings_io.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(folder)) as tmp:
        png = os.path.join(tmp, "background.png")
        render(theme, SCREEN).save(png)
        return settings_io.apply(theme, png)


def create_from_image(data):
    img = load_upload(data)
    scheme, mode, accents = palette.extract_scheme(img)
    used_ai = True
    try:
        name, kind = ai.for_image(mode, scheme, accents)
    except ai.AIError:
        used_ai = False
        kinds = ("image_tile", "seigaiha", "waves", "contours", "triangles")
        name, kind = "그림 테마", kinds[sum(int(a[1:], 16) for a in accents) % len(kinds)]
    ident = store.new_id()
    theme = {"id": ident, "name": name, "builtin": False, "mode": mode, "scheme": scheme,
             "pattern": store.clean_pattern({"kind": kind, "colors": accents, "strength": 0.45,
                                             "seed": int(accents[0][1:], 16)}),
             "source_image": store.save_source(ident, img), "background": "both"}
    store.save(theme)
    return {"theme": theme, "ai": used_ai}


def create_from_text(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        raise ApiError(400, "분위기를 1~500자로 적어 주세요.")
    theme = dict(ai.from_text(text.strip()), id=store.new_id(), builtin=False,
                 source_image=None, background="pattern")
    store.save(theme)
    return {"theme": theme}


def effects():
    return [{"id": k, "label": v} for k, v in EFFECTS.items()
            if (settings_io.FX_DIR / ("fx_%s.hlsl" % k)).is_file()]


def set_effect(body):
    effect, speed = body.get("effect"), body.get("speed", 1.0)
    if effect is not None and effect not in [e["id"] for e in effects()]:
        raise ApiError(400, "없는 움직이는 배경입니다.")
    if type(speed) not in (int, float) or not 0.25 <= speed <= 2:
        raise ApiError(400, "속도는 0.25~2 사이여야 합니다.")
    warnings = settings_io.set_effect(effect, speed)
    return dict(settings_io.status(), warnings=warnings)


def listing():
    result = {"themes": store.list_themes(), "selected": None, "can_undo": False, "warning": None,
              "effects": effects(), "effect": None, "speed": 1.0,
              "kinds": [{"id": k, "label": patterns.LABELS[k]} for k in patterns.KINDS]}
    try:
        result.update(settings_io.status())
    except settings_io.SettingsError as error:
        result["warning"] = str(error)
    return result


def update_options(theme, body):
    if body.get("background") in store.BACKGROUNDS:
        theme["background"] = body["background"]
    wanted = body.get("pattern")
    if isinstance(wanted, dict):
        wanted = {k: v for k, v in wanted.items() if k in ("kind", "scale", "density", "strength")}
        theme["pattern"] = store.clean_pattern(wanted, theme["pattern"])
    store.save(theme)
    selected = settings_io.status()["selected"] == theme["id"]
    return {"theme": theme, "warnings": apply_theme(theme) if selected else []}


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, *args):
        pass

    def send(self, status, body, content_type="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if not content_type.startswith("image/"):
            content_type += "; charset=utf-8"
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def check_origin(self):
        port = self.server.server_address[1]
        hosts = ("localhost:%d" % port, "127.0.0.1:%d" % port)
        if self.headers.get("Host") not in hosts:
            raise ApiError(403, "허용되지 않은 Host 입니다.")
        origin = self.headers.get("Origin")
        if self.command != "GET" and origin is not None and origin not in ["http://" + h for h in hosts]:
            raise ApiError(403, "허용되지 않은 Origin 입니다.")

    def body(self, limit):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            raise ApiError(400, "잘못된 요청입니다.")
        if length > limit:
            raise ApiError(413, "파일이 너무 큽니다 (20MB까지).")
        self.unread = False
        return self.rfile.read(length)

    def json_body(self):
        try:
            value = json.loads(self.body(MAX_JSON) or b"{}")
        except ValueError:
            raise ApiError(400, "잘못된 JSON 입니다.")
        if not isinstance(value, dict):
            raise ApiError(400, "잘못된 JSON 입니다.")
        return value

    def theme(self, ident):
        theme = store.get(ident)
        if theme is None:
            raise ApiError(404, "없는 테마입니다.")
        return theme

    def route(self):
        url = urlsplit(self.path)
        path, method = url.path, self.command
        if method == "GET" and path in STATIC:
            name, content_type = STATIC[path]
            return self.send(200, (WEB / name).read_bytes(), content_type)
        if method == "GET" and path == "/favicon.ico":
            return self.send(204, b"", "image/png")
        if method == "GET" and path == "/api/themes":
            return self.send(200, listing())
        match = re.fullmatch(r"/api/themes/([a-z0-9-]+)(/[a-z.]+)?", path)
        ident, action = match.groups() if match else (None, None)
        if method == "GET" and action == "/preview.png":
            return self.preview(self.theme(ident), parse_qs(url.query))
        if method == "POST" and path == "/api/themes/image":
            data = self.body(MAX_UPLOAD)  # slow parts stay outside the lock
            return self.send(200, create_from_image(data))
        if method == "POST" and path == "/api/themes/text":
            return self.send(200, create_from_text(self.json_body().get("text")))
        body = self.json_body() if method == "POST" else {}
        with self.server.lock:
            if method == "POST" and action == "/apply":
                return self.send(200, {"warnings": apply_theme(self.theme(ident))})
            if method == "POST" and path == "/api/effect":
                return self.send(200, set_effect(body))
            if method == "POST" and action == "/options":
                return self.send(200, update_options(self.theme(ident), body))
            if method == "POST" and path in ("/api/undo", "/api/reset"):
                step = settings_io.undo if path == "/api/undo" else settings_io.reset
                warnings = step()
                return self.send(200, dict(settings_io.status(), warnings=warnings))
            if method == "DELETE" and match and not action:
                theme = self.theme(ident)
                if theme["builtin"]:
                    raise ApiError(400, "내장 테마는 지울 수 없습니다.")
                store.delete(theme)
                return self.send(200, {})
        raise ApiError(404, "없는 주소입니다.")

    def preview(self, theme, query):
        try:
            width = min(640, max(80, int(query.get("w", ["320"])[0])))
        except ValueError:
            width = 320
        kind = query.get("kind", [None])[0]
        if kind in patterns.KINDS:  # pattern picker: this theme with another pattern
            theme = dict(theme, pattern=dict(theme["pattern"], kind=kind), background="pattern")
        key = json.dumps({k: theme[k] for k in ("scheme", "pattern", "source_image", "background")},
                         sort_keys=True)
        self.send(200, _thumbnail(key, width), "image/png")

    def handle_request(self):
        self.unread = True
        try:
            self.check_origin()
            self.route()
        except ApiError as error:
            self.fail(error.status, str(error))
        except settings_io.SettingsError as error:
            self.fail(409, str(error))
        except ai.AIError as error:
            self.fail(502, str(error))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.fail(500, "처리하지 못했습니다. 터미널의 오류 내용을 확인해 주세요.")

    def fail(self, status, message):
        # drain a small unread body so closing does not reset the connection
        length = self.headers.get("Content-Length") or "0"
        if self.unread and length.isdigit() and int(length) <= MAX_JSON:
            self.rfile.read(int(length))
        self.send(status, {"error": message})

    do_GET = do_POST = do_DELETE = handle_request


def create_server(port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.lock = threading.Lock()
    return server
