from __future__ import annotations

import argparse

from .server import create_server


def main():
    parser = argparse.ArgumentParser(prog="termtheme", description="Windows Terminal 화면 테마")
    parser.add_argument("--port", type=int, default=8790)
    server = create_server(parser.parse_args().port)
    print("화면 테마: http://127.0.0.1:%d  (끝내기: Ctrl+C)" % server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
