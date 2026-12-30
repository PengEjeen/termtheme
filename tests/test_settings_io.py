import json
import os

import pytest

from termtheme import settings_io as sio

SETTINGS = {
    "$help": "https://aka.ms/terminal-documentation",
    "$schema": "https://aka.ms/terminal-profiles-schema",
    "actions": [],
    "profiles": {"defaults": {}, "list": [{"name": "Ubuntu", "guid": "{1}"}]},
    "schemes": [{"name": "Mine", "background": "#000000"}],
    "themes": [],
}
THEME = {"id": "t1", "scheme": {"name": "x", "background": "#101010", "foreground": "#eeeeee"}}


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(SETTINGS, indent=4), encoding="utf-8")
    png = tmp_path / "in.png"
    png.write_bytes(b"png")
    monkeypatch.setenv("TERMTHEME_SETTINGS", str(path))
    monkeypatch.setenv("TERMTHEME_DATA", str(tmp_path / "data"))
    return path, png, tmp_path / "data"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def edit(path, fn):
    data = load(path)
    fn(data)
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")


def test_apply_changes_only_managed_keys_and_keeps_order(env):
    path, png, data_dir = env
    assert sio.apply(THEME, png) == []
    got = load(path)
    assert list(got) == list(SETTINGS)
    defaults = got["profiles"]["defaults"]
    assert defaults["colorScheme"] == "TermTheme"
    assert defaults["backgroundImageOpacity"] == 1.0
    assert defaults["backgroundImageStretchMode"] == "uniformToFill"
    assert got["schemes"][1]["name"] == "TermTheme"
    assert len(list((data_dir / "images").glob("termtheme-*.png"))) == 1
    got["profiles"]["defaults"] = {}
    got["schemes"] = got["schemes"][:1]
    assert got == SETTINGS
    assert sio.status() == {"selected": "t1", "can_undo": True, "effect": None, "speed": 1.0}


def test_undo_and_reset_keep_outside_edits(env):
    path, png, _ = env
    sio.apply(THEME, png)
    first = load(path)["profiles"]["defaults"]["backgroundImage"]
    sio.apply(dict(THEME, id="t2", scheme=dict(THEME["scheme"], background="#222222")), png)
    second = load(path)["profiles"]["defaults"]["backgroundImage"]
    assert first != second

    edit(path, lambda d: (d.update(copyOnSelect=True),
                          d["profiles"]["defaults"].update(fontSize=14),
                          d["schemes"].append({"name": "Later"})))
    sio.undo()
    got = load(path)
    assert got["profiles"]["defaults"]["backgroundImage"] == first
    assert got["schemes"][1]["background"] == "#101010"
    assert got["copyOnSelect"] is True and got["profiles"]["defaults"]["fontSize"] == 14
    assert sio.status()["selected"] == "t1"

    sio.apply(THEME, png)
    sio.reset()
    got = load(path)
    assert got["profiles"]["defaults"] == {"fontSize": 14}  # managed keys removed, not nulled
    assert [s["name"] for s in got["schemes"]] == ["Mine", "Later"]
    assert sio.status() == {"selected": None, "can_undo": False, "effect": None, "speed": 1.0}
    with pytest.raises(sio.SettingsError):
        sio.undo()


def test_undo_steps_back_to_start_and_restores_previous_values(env):
    path, png, _ = env
    edit(path, lambda d: d["profiles"]["defaults"].update(colorScheme="Mine"))
    sio.apply(THEME, png)
    sio.apply(THEME, png)
    sio.undo()
    sio.undo()
    assert load(path) == dict(SETTINGS, profiles=dict(SETTINGS["profiles"], defaults={"colorScheme": "Mine"}))


def test_missing_containers_are_removed_again(env):
    path, png, _ = env
    path.write_text('{"profiles": {"list": []}}', encoding="utf-8")
    sio.apply(THEME, png)
    sio.reset()
    assert load(path) == {"profiles": {"list": []}}


def test_jsonc_bom_and_crlf(env):
    path, png, data_dir = env
    text = ('{\r\n  // comment\r\n  "$schema": "https://a//b", /* block\r\n */\r\n'
            '  "q": "x,}\\" // not a comment",\r\n  "profiles": {"defaults": {}, "list": [],},\r\n}\r\n')
    original = b"\xef\xbb\xbf" + text.encode()
    path.write_bytes(original)
    sio.apply(THEME, png)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    got = load(path)
    assert got["$schema"] == "https://a//b" and got["q"] == 'x,}" // not a comment'
    first = next((data_dir / "backups").glob("original-*.json"))
    assert first.read_bytes() == original


def test_backup_retention_and_image_pruning(env):
    path, png, data_dir = env
    original = path.read_bytes()
    for _ in range(25):
        sio.apply(THEME, png)
    assert len(list((data_dir / "backups").glob("settings-*.json"))) == 20
    assert next((data_dir / "backups").glob("original-*.json")).read_bytes() == original
    # history (20) plus the current image
    assert len(list((data_dir / "images").glob("termtheme-*.png"))) == 21


def test_profile_override_warning(env):
    path, png, _ = env
    edit(path, lambda d: d["profiles"]["list"][0].update(colorScheme="Mine"))
    warnings = sio.apply(THEME, png)
    assert len(warnings) == 1 and "Ubuntu" in warnings[0]
    assert load(path)["profiles"]["list"][0]["colorScheme"] == "Mine"


@pytest.mark.parametrize("content", ['{"profiles": []}', "{broken"])
def test_unusable_file_is_left_alone(env, content):
    path, png, _ = env
    path.write_text(content, encoding="utf-8")
    with pytest.raises(sio.SettingsError):
        sio.apply(THEME, png)
    assert path.read_text(encoding="utf-8") == content


def test_locate_prefers_newest_and_handles_spaces(tmp_path, monkeypatch):
    monkeypatch.delenv("TERMTHEME_SETTINGS", raising=False)
    with pytest.raises(sio.SettingsError):
        sio.find_settings(str(tmp_path))
    made = []
    for i, tail in enumerate(sio._PATTERNS):
        path = tmp_path / "A B" / "AppData" / "Local" / tail
        path.parent.mkdir(parents=True)
        path.write_text("{}")
        os.utime(path, (1000 + i, 1000 + i))
        made.append(path)
    os.utime(made[1], (5000, 5000))
    assert sio.find_settings(str(tmp_path)) == made[1]


def test_windows_path():
    assert sio.windows_path("/mnt/c/Users/A B/x.png") == "C:\\Users\\A B\\x.png"


SHADER = "experimental.pixelShaderPath"


def shader_file(env):
    """The shader Windows Terminal is told to load, found by name in our folder."""
    value = load(env[0])["profiles"]["defaults"][SHADER]
    return env[2] / "images" / value.replace("\\", "/").rsplit("/", 1)[-1]


def test_effect_on_off_undo_reset(env):
    path, png, _ = env
    assert sio.set_effect("night_sky", 1.5) == []
    got = shader_file(env)
    text = got.read_text(encoding="ascii")
    assert text.startswith("#define SPEED 1.50\n#define THEME_BG float3(")
    assert text.endswith((sio.FX_DIR / "fx_night_sky.hlsl").read_text(encoding="ascii"))
    assert sio.status() == {"selected": None, "can_undo": True, "effect": "night_sky", "speed": 1.5}
    sio.set_effect(None)
    assert load(path) == SETTINGS
    sio.undo()
    assert shader_file(env) == got and got.is_file()  # kept for the history, so undo can use it
    sio.reset()
    assert load(path) == SETTINGS


def test_effect_follows_the_theme_background(env):
    path, png, _ = env
    sio.set_effect("ink", 0.5)
    assert "float3(0.0471, 0.0471, 0.0471)" in shader_file(env).read_text(encoding="ascii")
    sio.apply(dict(THEME, scheme=dict(THEME["scheme"], background="#ffffff")), png)
    text = shader_file(env).read_text(encoding="ascii")
    assert "#define SPEED 0.50" in text and "float3(1.0000, 1.0000, 1.0000)" in text
    assert sio.status()["effect"] == "ink"
    sio.undo()
    assert "float3(0.0471" in shader_file(env).read_text(encoding="ascii")


def test_users_own_shader_is_protected(env):
    path, png, _ = env
    own = "C:\\me\\my.hlsl"
    sio.apply(THEME, png)  # the first snapshot knows nothing about a shader
    edit(path, lambda d: d["profiles"]["defaults"].update({SHADER: own}))
    for step in (lambda: sio.apply(THEME, png), lambda: sio.set_effect(None), sio.undo, sio.reset):
        step()
        assert load(path)["profiles"]["defaults"][SHADER] == own

    sio.apply(THEME, png)
    assert any("셰이더" in w for w in sio.set_effect("sakura"))
    assert load(path)["profiles"]["defaults"][SHADER] != own
    sio.undo()
    assert load(path)["profiles"]["defaults"][SHADER] == own
    sio.set_effect("sakura")
    sio.reset()
    assert load(path)["profiles"]["defaults"] == {SHADER: own}


def test_snapshot_from_before_effects_still_turns_ours_off(env):
    path, png, data_dir = env
    sio.apply(THEME, png)
    sio.set_effect("ink")
    state = next(data_dir.glob("state-*.json"))
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert SHADER not in saved["original"]["defaults"]
    sio.reset()
    assert load(path) == SETTINGS


def test_old_shader_files_are_pruned(env):
    path, png, data_dir = env
    for _ in range(25):
        sio.set_effect("ink")
    assert len(list((data_dir / "images").glob("*.hlsl"))) == 21  # history (20) plus current
