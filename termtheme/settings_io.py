"""Safe updates of the Windows Terminal settings.json.

apply(theme, png_path) -> list of warnings
undo() -> list of warnings      (back to the values before the last apply)
reset() -> list of warnings     (back to the values before the first apply)
set_effect(effect id or None, speed) -> list of warnings
status() -> {"selected": theme id or None, "can_undo": bool, "effect": id or None, "speed": float}

Only the "TermTheme" scheme and five keys of profiles.defaults are ever changed. The fifth,
the pixel shader, is left alone while it points to a shader the user chose themselves
(until they turn an effect on here).
Comments in the file are not kept on rewrite; the timestamped backup has them.
"""
from __future__ import annotations

import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

SCHEME = "TermTheme"
KEYS = ("colorScheme", "backgroundImage", "backgroundImageOpacity", "backgroundImageStretchMode")
SHADER = "experimental.pixelShaderPath"
FX_DIR = Path(__file__).resolve().parent
# the effect and its speed (percent) are read back from our file name
_FX_NAME = re.compile(r"(?:^|[\\/])termtheme-fx-([a-z_]+)-(\d+)-[\d-]+\.hlsl$")
MAX_BACKUPS = 20
MAX_HISTORY = 20
_lock = threading.Lock()

_PATTERNS = (
    "Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json",
    "Packages/Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe/LocalState/settings.json",
    "Microsoft/Windows Terminal/settings.json",
)


class SettingsError(Exception):
    pass


def data_dir():
    return Path(os.environ.get("TERMTHEME_DATA") or "~/.local/share/termtheme").expanduser()


def find_settings(users="/mnt/c/Users"):
    override = os.environ.get("TERMTHEME_SETTINGS")
    if override:
        if not os.path.isfile(override):
            raise SettingsError("TERMTHEME_SETTINGS 파일이 없습니다: " + override)
        return Path(override)
    found = [p for tail in _PATTERNS
             for p in glob.glob(os.path.join(glob.escape(users), "*", "AppData", "Local", tail))
             if os.path.isfile(p)]
    if not found:
        raise SettingsError("Windows Terminal 설정 파일을 찾지 못했습니다. "
                            "TERMTHEME_SETTINGS 환경 변수로 경로를 지정하세요.")
    return Path(max(found, key=os.path.getmtime))


_STRING = r'"(?:\\.|[^"\\])*"'


def parse_jsonc(text):
    def strip(pattern, source):  # strings are matched first so their content survives
        return re.sub(_STRING + "|" + pattern,
                      lambda m: m.group(0) if m.group(0).startswith('"') else " ",
                      source, flags=re.DOTALL)

    text = strip(r"//[^\n]*|/\*.*?\*/", text.lstrip("\ufeff"))
    return json.loads(strip(r",(?=\s*[\]}])", text))


def _load(path):
    try:
        raw = path.read_bytes()
        data = parse_jsonc(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise SettingsError("설정 파일을 읽을 수 없습니다: %s" % error)
    profiles = data.get("profiles") if isinstance(data, dict) else None
    if isinstance(profiles, list):
        raise SettingsError("profiles가 목록인 구형 설정 형식입니다. Windows Terminal을 최신 버전으로 "
                            "업데이트해 설정을 한 번 저장한 뒤 다시 시도하세요.")
    if not isinstance(data, dict) or (profiles is not None and not isinstance(profiles, dict)) \
            or not isinstance(data.get("schemes", []), list):
        raise SettingsError("설정 파일의 구조를 알 수 없어 건드리지 않았습니다.")
    return raw, data


def _snapshot(data):
    """The values we manage, plus whether their containers existed."""
    defaults = data.get("profiles", {}).get("defaults")
    scheme = next((s for s in data.get("schemes", []) if s.get("name") == SCHEME), None)
    return {
        "defaults": {k: defaults[k] for k in KEYS + (SHADER,) if k in (defaults or {})},
        "scheme": scheme,
        "had": [name for name, present in (("profiles", "profiles" in data),
                                           ("defaults", defaults is not None),
                                           ("schemes", "schemes" in data)) if present],
    }


def _set_scheme(data, scheme):
    schemes = data.setdefault("schemes", [])
    index = next((i for i, s in enumerate(schemes) if s.get("name") == SCHEME), None)
    if scheme is None:
        if index is not None:
            del schemes[index]
    elif index is None:
        schemes.append(scheme)
    else:
        schemes[index] = scheme


def _restore(data, snap):
    defaults = data.setdefault("profiles", {}).setdefault("defaults", {})
    for key in KEYS:
        if key in snap["defaults"]:
            defaults[key] = snap["defaults"][key]
        else:
            defaults.pop(key, None)
    if not defaults.get(SHADER) or _effect(data):  # never touch a shader the user chose
        if SHADER in snap["defaults"]:
            defaults[SHADER] = snap["defaults"][SHADER]
        else:
            defaults.pop(SHADER, None)
    _set_scheme(data, snap["scheme"])
    # drop containers we created, but only if nobody else put something in them
    if "defaults" not in snap["had"] and not data["profiles"]["defaults"]:
        del data["profiles"]["defaults"]
    if "profiles" not in snap["had"] and not data["profiles"]:
        del data["profiles"]
    if "schemes" not in snap["had"] and not data["schemes"]:
        del data["schemes"]


def _atomic(path, content):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".termtheme-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows may hold the file open for a moment
                time.sleep(0.1 * (attempt + 1))
        path.write_bytes(content)  # not atomic, but a backup already exists
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _key(path):
    return hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:10]


def _backup(path, raw):
    folder = data_dir() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    original = folder / ("original-%s.json" % _key(path))
    if not original.exists():
        _atomic(original, raw)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    prefix = "settings-%s-" % _key(path)
    (folder / (prefix + stamp + ".json")).write_bytes(raw)
    for old in sorted(folder.glob(prefix + "*.json"))[:-MAX_BACKUPS]:
        old.unlink()


def _write(path, raw, data):
    text = raw.decode("utf-8-sig")
    out = json.dumps(data, indent=4, ensure_ascii=all(ord(c) < 128 for c in text))
    if text.endswith("\n"):
        out += "\n"
    if "\r\n" in text:
        out = out.replace("\n", "\r\n")
    content = out.encode("utf-8")
    if raw.startswith(b"\xef\xbb\xbf"):
        content = b"\xef\xbb\xbf" + content
    json.loads(content.decode("utf-8-sig"))  # never replace the file with something unreadable
    _backup(path, raw)
    _atomic(path.resolve(), content)


def _state_file(path):
    return data_dir() / ("state-%s.json" % _key(path))


def _read_state(path):
    try:
        return json.loads(_state_file(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"original": None, "history": [], "current": None}
    except (OSError, ValueError) as error:  # do not silently lose the undo history
        raise SettingsError("되돌리기 기록을 읽을 수 없습니다: %s" % error)


def _save_state(path, state):
    data_dir().mkdir(parents=True, exist_ok=True)
    _atomic(_state_file(path), json.dumps(state).encode("utf-8"))


def _image_dir(path):
    if not os.environ.get("TERMTHEME_SETTINGS"):
        head, sep, _ = str(path).partition("/AppData/Local/")
        if sep:
            return Path(head) / "AppData" / "Local" / "termtheme"
    return data_dir() / "images"


def windows_path(path):
    path = os.path.abspath(str(path))
    drive = re.match(r"/mnt/([a-z])/(.*)", path)
    if drive:
        return "%s:\\%s" % (drive.group(1).upper(), drive.group(2).replace("/", "\\"))
    if shutil.which("wslpath"):
        done = subprocess.run(["wslpath", "-w", path], capture_output=True, text=True, timeout=10)
        if done.returncode == 0:
            return done.stdout.strip()
    return path


def _effect(data):
    """(effect id, speed) when the pixel shader is one of ours, else None."""
    defaults = data.get("profiles", {}).get("defaults") or {}
    match = _FX_NAME.search(str(defaults.get(SHADER) or ""))
    return (match.group(1), int(match.group(2)) / 100) if match else None


def _set_shader(path, data, effect, speed):
    """Copy the effect next to the images with its speed and the theme background baked in."""
    defaults = data.setdefault("profiles", {}).setdefault("defaults", {})
    scheme = next((s for s in data.get("schemes", [])
                   if s.get("name") == defaults.get("colorScheme")), {})
    match = re.fullmatch(r"#([0-9a-fA-F]{6})", str(scheme.get("background")))
    value = int(match.group(1) if match else "0c0c0c", 16)  # built-in schemes are taken as dark
    percent = round(speed * 100)
    head = "#define SPEED %.2f\n#define THEME_BG float3(%.4f, %.4f, %.4f)\n" % (
        percent / 100, (value >> 16) / 255, (value >> 8 & 255) / 255, (value & 255) / 255)
    source = (FX_DIR / ("fx_%s.hlsl" % effect)).read_bytes()
    folder = _image_dir(path)
    folder.mkdir(parents=True, exist_ok=True)
    # a new name each time makes Windows Terminal load it again
    shader = folder / ("termtheme-fx-%s-%d-%s.hlsl" % (
        effect, percent, datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")))
    shader.write_bytes(head.encode("ascii") + source)
    defaults[SHADER] = windows_path(shader)


def _prune_files(folder, data, state):
    snaps = [s for s in state["history"] + [state["original"]] if s] + [_snapshot(data)]
    keep = {re.split(r"[\\/]", str(s["defaults"].get(key, "")))[-1]
            for s in snaps for key in ("backgroundImage", SHADER)}
    for pattern in ("termtheme-*.png", "termtheme-fx-*.hlsl"):
        for old in folder.glob(pattern):
            if old.name not in keep:
                try:
                    old.unlink()
                except OSError:  # still open in Windows Terminal; try again next time
                    pass


def _overrides(data):
    warnings = []
    for profile in data.get("profiles", {}).get("list", []):
        keys = [k for k in KEYS + (SHADER,) if k in profile]
        if keys:
            warnings.append("'%s' 프로필이 %s 값을 따로 지정하고 있어 테마가 다 적용되지 않을 수 있습니다."
                            % (profile.get("name", profile.get("guid", "?")), ", ".join(keys)))
    return warnings


def apply(theme, png_path):
    with _lock:
        path = find_settings()
        raw, data = _load(path)
        state = _read_state(path)
        before = _snapshot(data)
        before["theme_id"] = state["current"]
        if state["original"] is None:
            state["original"] = before
            _save_state(path, state)  # must be on disk before the first write

        folder = _image_dir(path)
        folder.mkdir(parents=True, exist_ok=True)
        image = folder / ("termtheme-%s.png" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        shutil.copyfile(str(png_path), str(image))

        _set_scheme(data, dict(theme["scheme"], name=SCHEME))
        data.setdefault("profiles", {}).setdefault("defaults", {}).update(
            colorScheme=SCHEME, backgroundImage=windows_path(image),
            backgroundImageOpacity=1.0, backgroundImageStretchMode="uniformToFill")
        active = _effect(data)
        if active and (FX_DIR / ("fx_%s.hlsl" % active[0])).is_file():
            _set_shader(path, data, *active)  # the effect has to know the new background
        _write(path, raw, data)

        state["history"] = (state["history"] + [before])[-MAX_HISTORY:]
        state["current"] = theme.get("id")
        _save_state(path, state)
        _prune_files(folder, data, state)
        return _overrides(data)


def set_effect(effect, speed=1.0):
    """Turn an animated background on, or off with None. The caller validates both values."""
    with _lock:
        path = find_settings()
        raw, data = _load(path)
        if effect is None and not _effect(data):
            return _overrides(data)
        state = _read_state(path)
        before = _snapshot(data)
        before["theme_id"] = state["current"]
        theirs = None if _effect(data) else before["defaults"].get(SHADER)
        if state["original"] is None:
            state["original"] = before
        elif theirs:  # so that "reset" can bring their shader back
            state["original"]["defaults"].setdefault(SHADER, theirs)
        _save_state(path, state)  # must be on disk before the first write

        if effect is None:
            del data["profiles"]["defaults"][SHADER]
        else:
            _set_shader(path, data, effect, speed)
        _write(path, raw, data)

        state["history"] = (state["history"] + [before])[-MAX_HISTORY:]
        _save_state(path, state)
        _prune_files(_image_dir(path), data, state)
        warnings = _overrides(data)
        if theirs:
            warnings.append("직접 지정해 둔 셰이더를 바꿨습니다. '이전 테마로'를 누르면 되돌아옵니다.")
        return warnings


def _go_back(to_original):
    with _lock:
        path = find_settings()
        state = _read_state(path)
        if to_original:
            snap = state["original"]
            if snap is None:
                raise SettingsError("아직 적용한 테마가 없습니다.")
        elif state["history"]:
            snap = state["history"].pop()
        else:
            raise SettingsError("되돌릴 이전 테마가 없습니다.")
        raw, data = _load(path)
        _restore(data, snap)
        _write(path, raw, data)
        if to_original:
            state["history"] = []
        state["current"] = snap.get("theme_id")
        _save_state(path, state)
        _prune_files(_image_dir(path), data, state)
        return _overrides(data)


def undo():
    return _go_back(False)


def reset():
    return _go_back(True)


def status():
    with _lock:
        path = find_settings()
        state = _read_state(path)
        try:
            active = _effect(_load(path)[1])
        except SettingsError:  # apply() reports an unreadable file
            active = None
        effect, speed = active or (None, 1.0)
        return {"selected": state["current"], "can_undo": bool(state["history"]),
                "effect": effect, "speed": speed}
