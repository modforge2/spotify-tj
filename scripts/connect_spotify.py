"""Run on your own computer to authorize Spotify and store GitHub Secrets.

No third-party Python packages. Secrets are read with getpass and passed to gh
on standard input, never displayed or written into the working tree.
"""
import argparse
import base64
import getpass
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from sync import ROOT, SyncError, request_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/settings.json")
    parser.add_argument("--repo", help="GitHub owner/repo; defaults to settings.json")
    parser.add_argument("--redirect-uri", help="Must exactly match the Spotify app redirect URI")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    repo = args.repo or config["repository"]
    redirect = args.redirect_uri or config["redirect_uri"]
    parsed = urlsplit(redirect)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port or parsed.query or parsed.fragment:
        raise SyncError("redirect URI는 http://127.0.0.1:PORT/callback 형식이어야 합니다.")
    if not shutil.which("gh"):
        raise SyncError("GitHub CLI를 설치하고 gh auth login을 먼저 실행하세요.")
    subprocess.run(["gh", "auth", "status"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Spotify 앱 Redirect URI에 {redirect} 를 먼저 등록하세요.")
    print(f"저장 위치: {repo} / GitHub Actions Secrets")
    client_id = input(f"Client ID [{config.get('spotify_client_id', '')}]: ").strip() or config.get("spotify_client_id")
    client_secret = getpass.getpass("Client Secret (입력 내용 숨김): ").strip()
    if not client_id or not client_secret:
        raise SyncError("Client ID와 Client Secret이 필요합니다.")
    state = secrets.token_urlsafe(32)
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Authorization codes must not appear in HTTP access logs.

        def do_GET(self):
            url = urlsplit(self.path)
            params = parse_qs(url.query)
            if url.path != parsed.path:
                self.send_error(404)
                return
            supplied_state = params.get("state", [""])[0]
            if not secrets.compare_digest(supplied_state, state):
                self.send_error(400, "Invalid OAuth state")
                return
            if params.get("error"):
                result["error"] = True
            elif params.get("code"):
                result["code"] = params["code"][0]
            else:
                self.send_error(400, "Missing authorization code")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write("<!doctype html><meta charset='utf-8'><title>Spotify 연결</title><h1>터미널로 돌아가세요.</h1><p>인증 결과를 받았습니다. 이 창은 닫아도 됩니다.</p>".encode())

    class AuthorizationServer(HTTPServer):
        def handle_timeout(self):
            result["timeout"] = True

    with AuthorizationServer(("127.0.0.1", parsed.port), Callback) as server:
        server.timeout = 300
        auth_url = config["spotify_authorize_url"] + "?" + urlencode({"client_id": client_id, "response_type": "code", "redirect_uri": redirect, "scope": "user-library-read", "state": state})
        print("브라우저에서 Spotify 좋아요 목록 읽기를 허용하세요.")
        print(f"자동으로 열리지 않으면 이 주소를 여세요:\n{auth_url}")
        webbrowser.open(auth_url)
        # Requests drive this loop; there is no heartbeat or background polling.
        while not result:
            server.handle_request()
    if result.get("timeout"):
        raise SyncError("인증 대기 시간이 지났습니다. 다시 실행하세요.")
    if result.get("error"):
        raise SyncError("Spotify 인증이 취소되었습니다.")
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    token = request_json(config["spotify_token_url"], headers={"Authorization": f"Basic {basic}"}, form={"grant_type": "authorization_code", "code": result["code"], "redirect_uri": redirect}, timeout=config["request_timeout_seconds"])
    if not token.get("refresh_token") or "user-library-read" not in token.get("scope", "").split():
        raise SyncError("좋아요 목록 읽기 권한 또는 갱신 토큰이 없습니다.")
    for name, value in {"SPOTIFY_CLIENT_ID": client_id, "SPOTIFY_CLIENT_SECRET": client_secret, "SPOTIFY_REFRESH_TOKEN": token["refresh_token"]}.items():
        subprocess.run(["gh", "secret", "set", name, "--repo", repo], input=value, text=True, check=True, stdout=subprocess.DEVNULL)
        print(f"{name} 저장 완료")
    print("Spotify 연결 완료. 첫 동기화를 실행합니다.")
    subprocess.run(["gh", "workflow", "run", "site.yml", "--repo", repo], check=True)
    print(f"진행 확인: https://github.com/{repo}/actions")


if __name__ == "__main__":
    try:
        main()
    except (SyncError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"연결 실패: {error}", file=sys.stderr)
        sys.exit(1)
