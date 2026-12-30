# 화면 테마 (termtheme)

그림 한 장이나 말 한마디로 **Windows Terminal**의 색, 문양, 움직이는 배경을 바꾸는 로컬 웹 앱입니다. WSL에서 실행합니다.

![밤하늘 배경](docs/images/night-sky.jpg)

- **그림으로**: 붙여넣거나 끌어다 놓으면 색을 뽑아 테마를 만들고 바로 적용합니다.
- **글로**: "새벽 바다처럼 차분하게"라고 쓰면 AI가 색과 문양을 고릅니다.
- **문양 15가지**: 한지, 기와, 단청, 창살, 수묵 산, 청해파 등. 코드로 그린 PNG이고, 세기와 크기를 조절할 수 있습니다.
- **움직이는 배경**: 밤하늘, 먹 번짐, 벚꽃 흩날림 (HLSL 픽셀 셰이더)
- **되돌리기**: 한 단계씩, 또는 처음 상태로. 설정 파일은 바꾸기 전에 매번 백업합니다.

## 화면

| 미색 한지 | 쪽빛 한지 |
|---|---|
| ![밝은 테마를 고른 화면](docs/images/ui-light.png) | ![어두운 테마를 고른 화면](docs/images/ui-dark.png) |

### 기본 테마 15개

![기본 테마 모음](docs/images/themes.jpg)

### 움직이는 배경

| 먹 번짐 | 벚꽃 흩날림 |
|---|---|
| ![먹 번짐](docs/images/ink.jpg) | ![벚꽃 흩날림](docs/images/sakura.jpg) |

배경 그림들은 브라우저 미리보기에서 찍은 것이라, 실제 터미널에서는 조금 다르게 보일 수 있습니다.

## 실행

Windows Terminal, WSL, Python 3.9 이상이 필요합니다.

```bash
git clone https://github.com/PengEjeen/termtheme.git
cd termtheme
pip install -r requirements.txt
python3 -m termtheme
```

Windows 브라우저에서 http://127.0.0.1:8790 을 엽니다. 포트는 `--port`로 바꿀 수 있습니다.

카드를 누르거나 테마를 만들면 확인 없이 **바로 적용**됩니다. 마음에 안 들면 "이전 테마로"나 "처음 상태로"를 누르세요.

글로 테마를 만들려면 로그인된 [Claude Code](https://claude.com/claude-code)의 `claude` 명령이 필요합니다. 나머지 기능은 없어도 됩니다.

## AI와 개인 정보

| 작업 | 밖으로 나가는 것 |
|---|---|
| 글로 만들기 | 입력한 문장 |
| 그림으로 만들기 | 뽑아낸 색 코드만 (이름과 문양을 고르는 데 씀). 그림은 보내지 않습니다 |
| 그 밖의 모든 것 | 없음 |

서버는 `127.0.0.1`에서만 열리고, 다른 사이트에서 온 요청은 거절합니다.

## 바뀌는 것

`settings.json`에서 아래 항목만 바꿉니다.

- `schemes`의 `TermTheme`
- `profiles.defaults`의 `colorScheme`, `backgroundImage`, `backgroundImageOpacity`, `backgroundImageStretchMode`, `experimental.pixelShaderPath`

| 저장되는 곳 | 내용 |
|---|---|
| `~/.local/share/termtheme/` | 만든 테마, 넣은 그림, 설정 백업(최근 20개와 최초 원본) |
| `%LOCALAPPDATA%\termtheme\` | 터미널이 읽는 배경 그림과 셰이더 |

- 프로필에 같은 항목을 따로 지정해 두었다면 그 프로필은 그대로 두고 알려 줍니다.
- 설정 파일의 주석은 저장할 때 사라집니다. 백업에는 남습니다.

## 움직이는 배경을 켜면

- 화면을 계속 다시 그려서 전력을 더 씁니다. 글꼴은 ClearType 대신 회색조로 다듬어집니다.
- 먹 번짐과 벚꽃은 테마 위에 겹칩니다. 먹 번짐은 밝은 테마에서 더 좋습니다.
- 밤하늘은 화면 전체를 덮어 문양이 보이지 않고, 밝은 테마에서는 글자색의 밝기를 뒤집습니다.

터미널에 적용하지 않고 먼저 볼 수도 있습니다.

```bash
python3 -m http.server 8811 --bind 127.0.0.1 --directory preview
```

- 밤하늘: http://127.0.0.1:8811/night_sky.html
- 벚꽃 흩날림: http://127.0.0.1:8811/night_sky.html?shader=sakura&bg=light
- 먹 번짐: http://127.0.0.1:8811/night_sky.html?shader=ink&bg=light

## 개발

```bash
pip install pytest
python3 -m pytest -q
```

실제 터미널을 건드리지 않고 써 보려면 설정 파일의 복사본을 지정합니다.

```bash
TERMTHEME_SETTINGS=/path/to/copy.json TERMTHEME_DATA=/tmp/termtheme python3 -m termtheme
```

| 파일 | 하는 일 |
|---|---|
| `termtheme/palette.py` | 그림에서 색 뽑기, 글자 대비 맞추기 |
| `termtheme/patterns.py` | 문양 그리기 |
| `termtheme/settings_io.py` | 설정 파일 수정, 백업, 되돌리기 |
| `termtheme/ai.py` | `claude` 명령 호출 |
| `termtheme/store.py`, `server.py` | 테마 저장, 로컬 서버 |
| `termtheme/fx_*.hlsl` | 터미널용 셰이더 |
| `preview/*.frag` | 같은 셰이더의 브라우저용 |
| `web/` | 화면 |

## 라이선스

[MIT](LICENSE)
