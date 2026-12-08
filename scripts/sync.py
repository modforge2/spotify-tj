"""Fetch the complete Spotify library, match TJ entries, atomically save a snapshot.

Only Python's standard library is required. A failed upstream request never
publishes an empty or partial library. Credentials are never included in output.
"""
import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


class SyncError(Exception):
    pass


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def equivalents(value, groups):
    normalized = normalize(value)
    values = {normalized}
    for group in groups:
        forms = {normalize(item) for item in group}
        if normalized in forms:
            values.update(forms)
    return values


def search_title(title):
    # Manana decodes path segments before routing: even an encoded slash (%2F)
    # produces HTTP 404. Search a literal substring, then match the original
    # full title below. Never send empty/dot-only paths to the API index route.
    parts = [part.strip() for part in re.split(r"[/\\]|%2f", title, flags=re.I)]
    return max((part for part in parts if normalize(part)), key=lambda part: len(normalize(part)), default=None)


def same_artist(artists, singer, aliases):
    # Full credit or delimited credit only: substring matching confuses e.g. IU/IU band.
    credits = [singer, *re.split(r"[,/&;]|\bfeat\.?\s*|[()]", singer, flags=re.I)]
    candidate = set().union(*(equivalents(c.strip(), aliases) for c in credits if c.strip()))
    return any(equivalents(artist, aliases) & candidate for artist in artists)


def clean_candidates(rows):
    if not isinstance(rows, list):
        raise SyncError("TJ 응답 형식이 바뀌었습니다. 기존 데이터를 유지합니다.")
    unique = {}
    for row in rows:
        if not isinstance(row, dict):
            raise SyncError("TJ 응답 항목이 올바르지 않습니다.")
        if row.get("brand") != "tj":
            continue
        number = str(row.get("no", ""))
        if not re.fullmatch(r"\d{1,6}", number) or not row.get("title") or not row.get("singer"):
            raise SyncError("TJ 응답에 유효하지 않은 곡이 있습니다.")
        unique[number] = {"number": number, "title": row["title"], "artist": row["singer"]}
    return list(unique.values())


def match_track(track, candidates, aliases, override=None):
    if override is not None:
        # Overrides are explicit, reviewed choices keyed by Spotify track ID.
        numbers = override.get("numbers", [])
        if not isinstance(numbers, list) or not all(isinstance(n, str) and re.fullmatch(r"\d{1,6}", n) for n in numbers):
            raise SyncError("overrides.json의 numbers는 TJ 번호 문자열 배열이어야 합니다.")
        return {"status": "matched" if numbers else "unmatched", "numbers": list(dict.fromkeys(numbers)), "method": "manual", "candidates": []}
    titles = equivalents(track["title"], aliases.get("titles", []))
    exact = [c for c in candidates if normalize(c["title"]) in titles and same_artist(track["artists"], c["artist"], aliases.get("artists", []))]
    # More than one TJ recording is intentionally left for user review.
    if len(exact) == 1:
        return {"status": "matched", "numbers": [exact[0]["number"]], "method": "exact", "candidates": exact}
    related = [c for c in candidates if normalize(c["title"]) in titles or same_artist(track["artists"], c["artist"], aliases.get("artists", []))]
    return {"status": "review" if related else "unmatched", "numbers": [], "method": None, "candidates": related[:20]}


def request_json(url, *, headers=None, form=None, timeout=30):
    data = urlencode(form).encode() if form is not None else None
    request = Request(url, data=data, headers={"Accept": "application/json", "User-Agent": "spotify-tj/1.0", **(headers or {})})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 429:
            raise SyncError(f"API 요청 한도에 도달했습니다. Retry-After: {exc.headers.get('Retry-After', '미제공')}. 나중에 다시 실행하세요.") from None
        raise SyncError(f"{urlsplit(url).hostname}에서 HTTP {exc.code}. 인증·권한·서비스 상태를 확인하세요.") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise SyncError(f"{urlsplit(url).hostname} 응답을 읽을 수 없습니다. 기존 데이터를 유지합니다.") from None


def access_token(config, env=os.environ, request=request_json):
    client_id = env.get("SPOTIFY_CLIENT_ID") or config.get("spotify_client_id")
    secret = env.get("SPOTIFY_CLIENT_SECRET")
    refresh = env.get("SPOTIFY_REFRESH_TOKEN")
    if not all((client_id, secret, refresh)):
        raise SyncError("Spotify 인증이 필요합니다. README의 최초 연결 절차를 완료하세요.")
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    result = request(config["spotify_token_url"], headers={"Authorization": f"Basic {basic}"}, form={"grant_type": "refresh_token", "refresh_token": refresh}, timeout=config["request_timeout_seconds"])
    if not isinstance(result, dict) or not result.get("access_token"):
        raise SyncError("Spotify 토큰 응답이 올바르지 않습니다.")
    if result.get("refresh_token") and result["refresh_token"] != refresh:
        # Do not leak or silently discard a rotated credential.
        raise SyncError("Spotify가 갱신 토큰을 교체했습니다. connect_spotify.py로 다시 연결하세요.")
    return result["access_token"]


def fetch_tracks(config, token, request=request_json):
    api = config["spotify_api_base"].rstrip("/")
    url = f"{api}/me/tracks?limit=50"
    seen_pages, seen_tracks, tracks = set(), set(), []
    skipped = 0
    total_seen = 0
    expected_total = None
    while url:
        if url in seen_pages or not url.startswith(api + "/me/tracks?"):
            raise SyncError("Spotify 페이지 주소가 올바르지 않습니다.")
        seen_pages.add(url)
        page = request(url, headers={"Authorization": f"Bearer {token}"}, timeout=config["request_timeout_seconds"])
        if not isinstance(page, dict) or not isinstance(page.get("items"), list) or not isinstance(page.get("total"), int):
            raise SyncError("Spotify 라이브러리 응답 형식이 올바르지 않습니다.")
        if expected_total is None:
            expected_total = page["total"]
        if page["total"] != expected_total:
            raise SyncError("조회 도중 좋아요 목록이 바뀌었습니다. 다시 실행하세요.")
        for item in page["items"]:
            total_seen += 1
            track = item.get("track") if isinstance(item, dict) else None
            if not track or track.get("is_local") or not track.get("id"):
                skipped += 1
                continue
            if track["id"] in seen_tracks:
                raise SyncError("Spotify 페이지가 중복되었습니다. 다시 실행하세요.")
            seen_tracks.add(track["id"])
            artists = [a["name"] for a in track.get("artists", []) if a.get("name")]
            if not track.get("name") or not artists:
                skipped += 1
                continue
            tracks.append({"id": track["id"], "title": track["name"], "artists": artists, "addedAt": item.get("added_at"), "url": f"https://open.spotify.com/track/{quote(track['id'], safe='')}"})
        url = page.get("next")
    if total_seen != expected_total:
        raise SyncError("Spotify 목록을 끝까지 받지 못했습니다. 기존 데이터를 유지합니다.")
    return tracks, skipped


def build_library(config, token, aliases, overrides, request=request_json, report=None):
    tracks, skipped = fetch_tracks(config, token, request)
    if report:
        report(f"Spotify 조회 완료: {len(tracks)}곡, 제외 {skipped}곡. TJ 번호 검색 시작.")
    cache = {}
    for position, track in enumerate(tracks, 1):
        override = overrides.get(track["id"])
        if override is not None:
            candidates = []
        else:
            queries = [track["title"]]
            for group in aliases.get("titles", []):
                if normalize(track["title"]) in {normalize(v) for v in group}:
                    queries.extend(group)
            candidates_by_number = {}
            for query in dict.fromkeys(search_title(title) for title in queries):
                if query is None:
                    continue
                if query not in cache:
                    url = config["karaoke_search_url"].format(title=quote(query, safe=""))
                    try:
                        cache[query] = clean_candidates(request(url, timeout=config["request_timeout_seconds"]))
                    except SyncError as exc:
                        raise SyncError(f"TJ 검색 실패 (곡 {position}/{len(tracks)}, 제목 {track['title']!r}, 검색어 {query!r}): {exc}") from None
                candidates_by_number.update({c["number"]: c for c in cache[query]})
            candidates = list(candidates_by_number.values())
        track.update(match_track(track, candidates, aliases, override))
        if report and (position % 50 == 0 or position == len(tracks)):
            report(f"TJ 검색 진행: {position}/{len(tracks)}곡")
    return {"schemaVersion": 1, "updatedAt": datetime.now(timezone.utc).isoformat(), "source": "spotify", "skipped": skipped, "tracks": tracks}


def save_atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temp_path = Path(output.name)
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
        temp_path.replace(path)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/settings.json")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    config = read_json(args.config)
    base = args.config.resolve().parent.parent
    aliases = read_json(base / config["aliases"])
    overrides = read_json(base / config["overrides"])
    library = build_library(config, access_token(config), aliases, overrides, report=lambda message: print(message, flush=True))
    save_atomic(args.output or base / config["output"], library)
    print(f"Saved {len(library['tracks'])} tracks; matched {sum(t['status'] == 'matched' for t in library['tracks'])}; skipped {library['skipped']}.")


if __name__ == "__main__":
    try:
        main()
    except (SyncError, ValueError, KeyError, OSError) as error:
        print(f"Sync failed: {error}", file=sys.stderr)
        sys.exit(1)
