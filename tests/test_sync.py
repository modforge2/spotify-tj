import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from sync import SyncError, access_token, build_library, clean_candidates, fetch_tracks, match_track, normalize, save_atomic, search_title

CONFIG = {'spotify_api_base': 'https://api.spotify.com/v1', 'spotify_token_url': 'https://accounts.spotify.com/api/token', 'karaoke_search_url': 'https://example.test/song/{title}/tj.json', 'request_timeout_seconds': 5}
TRACK = {'id': 'bts-track', 'title': 'Dynamite', 'artists': ['BTS']}
ALIASES = {'artists': [['BTS', '방탄소년단']], 'titles': []}
CANDIDATES = [
    {'number': '22107', 'title': 'Dynamite', 'artist': 'Taio Cruz'},
    {'number': '75520', 'title': 'Dynamite', 'artist': '방탄소년단'},
]


def spotify_item(index):
    return {'added_at': '2026-01-01T00:00:00Z', 'track': {'id': str(index), 'name': f'Song {index}', 'artists': [{'name': 'Artist'}]}}


class MatchingTests(unittest.TestCase):
    def test_same_title_different_artist_does_not_match(self):
        result = match_track(TRACK, CANDIDATES[:1], ALIASES)
        self.assertEqual(result['status'], 'unmatched')
        self.assertEqual(result['numbers'], [])

    def test_artist_alias_selects_correct_number(self):
        self.assertEqual(match_track(TRACK, CANDIDATES, ALIASES)['numbers'], ['75520'])

    def test_multiple_recordings_need_review(self):
        duplicate = {**CANDIDATES[1], 'number': '99999'}
        self.assertEqual(match_track(TRACK, CANDIDATES + [duplicate], ALIASES)['status'], 'review')

    def test_live_version_is_not_silently_original(self):
        live = {**TRACK, 'title': 'Dynamite - Live'}
        self.assertEqual(match_track(live, CANDIDATES, ALIASES)['numbers'], [])

    def test_substring_artist_is_not_match(self):
        track = {**TRACK, 'artists': ['AI']}
        self.assertEqual(match_track(track, [{'number': '123', 'title': 'Dynamite', 'artist': 'Aimer'}], {})['numbers'], [])

    def test_punctuation_and_unicode_are_normalized(self):
        self.assertEqual(normalize(' ＡＰＴ. '), normalize('APT'))

    def test_manual_override_and_explicit_no_match(self):
        self.assertEqual(match_track(TRACK, [], {}, {'numbers': ['75520']})['method'], 'manual')
        self.assertEqual(match_track(TRACK, CANDIDATES, ALIASES, {'numbers': []})['status'], 'unmatched')
        with self.assertRaises(SyncError):
            match_track(TRACK, [], {}, {'numbers': [75520]})

    def test_api_schema_change_is_failure_not_empty_library(self):
        with self.assertRaises(SyncError):
            clean_candidates({'error': 'unavailable'})
        self.assertEqual(clean_candidates([]), [])
        with self.assertRaises(SyncError):
            clean_candidates([{'brand': 'tj', 'no': 'NaN'}])


class PaginationTests(unittest.TestCase):
    def test_more_than_fifty_and_unavailable_tracks(self):
        next_url = CONFIG['spotify_api_base'] + '/me/tracks?offset=50&limit=50'
        pages = iter([
            {'items': [spotify_item(i) for i in range(50)], 'total': 53, 'next': next_url},
            {'items': [spotify_item(50), {'track': None}, {'track': {'id': 'local', 'is_local': True}}], 'total': 53, 'next': None},
        ])
        calls = []
        def request(url, **kwargs):
            calls.append(url)
            return next(pages)
        tracks, skipped = fetch_tracks(CONFIG, 'fake-token', request)
        self.assertEqual(len(tracks), 51)
        self.assertEqual(skipped, 2)
        self.assertEqual(calls[1], next_url)

    def test_empty_library_can_be_saved(self):
        tracks, skipped = fetch_tracks(CONFIG, 'fake', lambda *a, **k: {'items': [], 'total': 0, 'next': None})
        self.assertEqual((tracks, skipped), ([], 0))

    def test_reject_cross_origin_page_before_sending_token(self):
        count = 0
        def request(*args, **kwargs):
            nonlocal count
            count += 1
            return {'items': [spotify_item(1)], 'total': 2, 'next': 'https://evil.test/me/tracks?offset=1'}
        with self.assertRaises(SyncError):
            fetch_tracks(CONFIG, 'fake', request)
        self.assertEqual(count, 1)

    def test_truncated_library_fails(self):
        with self.assertRaises(SyncError):
            fetch_tracks(CONFIG, 'fake', lambda *a, **k: {'items': [spotify_item(1)], 'total': 3, 'next': None})

    def test_changed_library_fails(self):
        pages = iter([
            {'items': [spotify_item(1)], 'total': 2, 'next': CONFIG['spotify_api_base'] + '/me/tracks?offset=1'},
            {'items': [], 'total': 1, 'next': None},
        ])
        with self.assertRaises(SyncError):
            fetch_tracks(CONFIG, 'fake', lambda *a, **k: next(pages))


class SafetyTests(unittest.TestCase):
    def test_slash_title_uses_substring_but_matches_full_title(self):
        item = spotify_item(1)
        item['track']['name'] = 'Dynamite / Live'
        searched = []
        def request(url, **kwargs):
            if '/me/tracks?' in url:
                return {'items': [item], 'total': 1, 'next': None}
            searched.append(url)
            self.assertNotIn('%2F', url)
            return [
                {'brand': 'tj', 'no': '12345', 'title': 'Dynamite', 'singer': 'Artist'},
                {'brand': 'tj', 'no': '54321', 'title': 'Dynamite / Live', 'singer': 'Artist'},
            ]
        result = build_library(CONFIG, 'fake', {}, {}, request)
        self.assertEqual(searched, ['https://example.test/song/Dynamite/tj.json'])
        self.assertEqual(result['tracks'][0]['numbers'], ['54321'])
        self.assertEqual(result['tracks'][0]['title'], 'Dynamite / Live')

    def test_substring_search_does_not_match_another_version(self):
        item = spotify_item(1)
        item['track']['name'] = 'Dynamite / Live'
        def request(url, **kwargs):
            if '/me/tracks?' in url:
                return {'items': [item], 'total': 1, 'next': None}
            return [{'brand': 'tj', 'no': '12345', 'title': 'Dynamite', 'singer': 'Artist'}]
        track = build_library(CONFIG, 'fake', {}, {}, request)['tracks'][0]
        self.assertEqual(track['status'], 'review')
        self.assertEqual(track['numbers'], [])

    def test_route_sensitive_titles_do_not_use_empty_or_dot_segments(self):
        for title in ['', ' / ', '.', '..', '../..']:
            self.assertIsNone(search_title(title))
        self.assertEqual(search_title('A/B-side'), 'B-side')
        self.assertEqual(search_title('A%2fB-side'), 'B-side')
        self.assertEqual(search_title('A\\B-side'), 'B-side')
        self.assertEqual(search_title('밤편지'), '밤편지')

    def test_unsearchable_title_never_requests_catalog_index(self):
        item = spotify_item(1)
        item['track']['name'] = '/'
        def request(url, **kwargs):
            self.assertIn('/me/tracks?', url)
            return {'items': [item], 'total': 1, 'next': None}
        track = build_library(CONFIG, 'fake', {}, {}, request)['tracks'][0]
        self.assertEqual(track['status'], 'unmatched')

    def test_upstream_failure_reports_track_context_and_remains_fatal(self):
        def request(url, **kwargs):
            if '/me/tracks?' in url:
                return {'items': [spotify_item(1)], 'total': 1, 'next': None}
            raise SyncError('HTTP 404')
        with self.assertRaisesRegex(SyncError, r"곡 1/1.*Song 1.*HTTP 404"):
            build_library(CONFIG, 'fake', {}, {}, request)

    def test_missing_credentials_never_requests(self):
        with self.assertRaises(SyncError):
            access_token(CONFIG, env={}, request=lambda *a, **k: self.fail('request made'))

    def test_rotated_token_is_not_silently_discarded(self):
        env = {'SPOTIFY_CLIENT_ID': 'id', 'SPOTIFY_CLIENT_SECRET': 'secret', 'SPOTIFY_REFRESH_TOKEN': 'old'}
        with self.assertRaises(SyncError):
            access_token(CONFIG, env, request=lambda *a, **k: {'access_token': 'new', 'refresh_token': 'rotated'})

    def test_tj_outage_preserves_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'library.json'
            previous = {'tracks': ['previous']}
            save_atomic(path, previous)
            def request(url, **kwargs):
                if '/me/tracks?' in url:
                    return {'items': [spotify_item(1)], 'total': 1, 'next': None}
                raise SyncError('upstream unavailable')
            with self.assertRaises(SyncError):
                snapshot = build_library(CONFIG, 'fake', {}, {}, request)
                save_atomic(path, snapshot)
            self.assertEqual(json.loads(path.read_text()), previous)

    def test_atomic_write_failure_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'library.json'
            save_atomic(path, {'old': True})
            with patch.object(Path, 'replace', side_effect=OSError('disk error')):
                with self.assertRaises(OSError):
                    save_atomic(path, {'new': True})
            self.assertEqual(json.loads(path.read_text()), {'old': True})
            self.assertEqual([p.name for p in Path(folder).iterdir()], ['library.json'])

    def test_title_alias_is_queried_and_matched(self):
        track = spotify_item(1)
        track['track']['name'] = 'English title'
        def request(url, **kwargs):
            if '/me/tracks?' in url:
                return {'items': [track], 'total': 1, 'next': None}
            if 'English' in url:
                return []
            return [{'brand': 'tj', 'no': '12345', 'title': '한국어 제목', 'singer': 'Artist'}]
        result = build_library(CONFIG, 'fake', {'titles': [['English title', '한국어 제목']]}, {}, request)
        self.assertEqual(result['tracks'][0]['numbers'], ['12345'])


if __name__ == '__main__':
    unittest.main()
