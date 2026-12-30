# termtheme

이미지나 글로 Windows Terminal 테마를 만드는 로컬 웹 앱.

![밤하늘 셰이더](docs/images/night-sky.jpg)

- 이미지에서 ANSI 색 추출, 대비 자동 보정
- 배경 문양 15종 (Pillow, NumPy)
- 움직이는 배경 3종 (HLSL)
- 설정 자동 백업, undo

## 실행

Windows Terminal, WSL, Python 3.9+

```bash
git clone https://github.com/PengEjeen/termtheme.git
cd termtheme
pip install -r requirements.txt
python3 -m termtheme    # http://127.0.0.1:8790
```

- 카드를 클릭하면 `settings.json`에 바로 적용된다.
- 글로 만들려면 [Claude Code](https://claude.com/claude-code) CLI가 필요하다. 이미지는 전송하지 않고 색 코드만 보낸다.

## 화면

![미색 한지 테마](docs/images/ui-light.png)

| 먹 번짐 | 벚꽃 흩날림 |
|---|---|
| ![먹 번짐](docs/images/ink.jpg) | ![벚꽃 흩날림](docs/images/sakura.jpg) |

## 구조

```text
termtheme/
  palette.py      색 추출, 대비 보정
  patterns.py     문양 렌더링
  settings_io.py  설정 적용, 백업, undo
  ai.py           claude CLI 호출
  store.py        테마 저장
  server.py       HTTP API
  fx_*.hlsl       터미널 셰이더
preview/          셰이더 WebGL 미리보기
web/              UI
```

## 개발

```bash
pip install pytest
python3 -m pytest -q

# 실제 설정 대신 복사본 사용
TERMTHEME_SETTINGS=copy.json TERMTHEME_DATA=/tmp/termtheme python3 -m termtheme
```

## 라이선스

[MIT](LICENSE)
