from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from apply_decisions import MARKER, approve, collect, main, parse_issue
from sync import match_track, build_library

TRACK_ID = 'a' * 22
TRACK = {'id': TRACK_ID, 'title': 'Song', 'artists': ['Artist'], 'status': 'review', 'numbers': [], 'candidates': [
    {'number': '12345', 'title': 'Song', 'artist': 'Artist'},
    {'number': '67890', 'title': 'Song (Live)', 'artist': 'Artist'},
]}


def issue(number=1, numbers=None, **changes):
    payload = {'version': 1, 'trackId': TRACK_ID, 'numbers': numbers or ['12345']}
    return {'number': number, 'title': '[TJ 승인] Song', 'state': 'open', 'user': {'login': 'owner'},
            'body': f'곡: Song\n{MARKER}\n```json\n{json.dumps(payload)}\n```\n배포 후 닫힙니다.', **changes}


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.library = {'updatedAt': '2026-01-01T00:00:00Z', 'tracks': [deepcopy(TRACK)]}
        self.overrides = {}

    def test_owner_only_open_issues(self):
        self.assertEqual(parse_issue(issue(), 'OWNER')['numbers'], ['12345'])
        for changes in [{'user': {'login': 'visitor'}}, {'state': 'closed'}, {'pull_request': {'url': 'x'}}, {'title': 'Other'}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                parse_issue(issue(**changes), 'owner')

    def test_reject_malformed_payloads(self):
        for body in ['', MARKER * 2, issue()['body'].replace('12345', '123;echo'), issue()['body'].replace('"version": 1', '"version": true'), issue()['body'].replace(TRACK_ID, 'bad-id')]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                parse_issue(issue(body=body), 'owner')

    def test_approval_preserves_candidates_and_sync_timestamp(self):
        approve(self.library, self.overrides, TRACK_ID, ['12345', '67890'])
        self.assertEqual(self.library['tracks'][0]['status'], 'matched')
        self.assertEqual(self.library['updatedAt'], '2026-01-01T00:00:00Z')
        result = match_track(TRACK, [], {}, self.overrides[TRACK_ID])
        self.assertEqual(result['numbers'], ['12345', '67890'])
        self.assertEqual(result['candidates'], TRACK['candidates'])
        before = deepcopy((self.library, self.overrides))
        approve(self.library, self.overrides, TRACK_ID, ['67890', '12345'])
        self.assertEqual((self.library, self.overrides), before)

    def test_unknown_track_or_number_cannot_change_files(self):
        before = deepcopy(self.library)
        for track_id, numbers in [('b' * 22, ['12345']), (TRACK_ID, ['99999']), (TRACK_ID, [])]:
            with self.assertRaises(ValueError):
                approve(self.library, self.overrides, track_id, numbers)
            self.assertEqual(self.library, before)
            self.assertEqual(self.overrides, {})

    def test_all_pending_requests_processed_in_order_despite_invalid_request(self):
        issues = [issue(3, ['67890']), issue(2, ['99999']), issue(1), issue(4, user={'login': 'visitor'})]
        logs = []
        self.assertEqual(collect(issues, 'owner', self.library, self.overrides, logs.append), [1, 3])
        self.assertEqual(self.overrides[TRACK_ID]['numbers'], ['67890'])
        self.assertEqual(len(logs), 2)

    def test_weekly_sync_uses_approved_numbers_without_searching_again(self):
        approve(self.library, self.overrides, TRACK_ID, ['67890'])
        def request(url, **kwargs):
            self.assertIn('/me/tracks?', url)
            return {'items': [{'added_at': '2026-01-01', 'track': {'id': TRACK_ID, 'name': 'Song', 'artists': [{'name': 'Artist'}]}}], 'total': 1, 'next': None}
        config = {'spotify_api_base': 'https://example.test/v1', 'request_timeout_seconds': 5}
        result = build_library(config, 'fake', {}, self.overrides, request)
        self.assertEqual(result['tracks'][0]['numbers'], ['67890'])
        self.assertEqual(result['tracks'][0]['candidates'], TRACK['candidates'])

    def test_retry_of_older_unclosed_issue_does_not_undo_newer_approval(self):
        collect([issue(2, ['67890'])], 'owner', self.library, self.overrides)
        self.assertEqual(collect([issue(1), issue(2, ['67890'])], 'owner', self.library, self.overrides), [1, 2])
        self.assertEqual(self.overrides[TRACK_ID]['numbers'], ['67890'])
        self.assertEqual(self.overrides[TRACK_ID]['approvalIssueNumber'], 2)

    def test_actual_browser_link_is_accepted_by_backend(self):
        script = "import { approvalUrl } from './docs/decisions.js'; const t=JSON.parse(process.argv[1]); console.log(new URL(approvalUrl('https://github.com/owner/music',t,['12345'])).searchParams.get('body'));"
        body = subprocess.check_output(['node', '--input-type=module', '-e', script, json.dumps(TRACK)], cwd=Path(__file__).resolve().parents[1], text=True)
        self.assertEqual(parse_issue(issue(body=body), 'owner')['numbers'], ['12345'])

    def test_cli_collects_paginated_issues_and_saves_configured_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'config').mkdir()
            config_path = root / 'config/custom.json'
            config_path.write_text(json.dumps({'output': 'songs.json', 'overrides': 'choices.json'}))
            (root / 'songs.json').write_text(json.dumps(self.library))
            (root / 'choices.json').write_text('{}')
            output = root / 'action-output'
            response = subprocess.CompletedProcess([], 0, stdout=json.dumps([[issue()], [issue(2, ['67890'])]]))
            with patch.object(sys, 'argv', ['apply_decisions.py', '--config', str(config_path), '--repo', 'owner/music']), patch.dict(os.environ, {'GITHUB_OUTPUT': str(output)}), patch('apply_decisions.subprocess.run', return_value=response) as api:
                main()
            self.assertIn('--paginate', api.call_args.args[0])
            self.assertEqual(output.read_text(), 'applied_issue_numbers=1,2\n')
            self.assertEqual(json.loads((root / 'songs.json').read_text())['tracks'][0]['numbers'], ['67890'])
            self.assertEqual(json.loads((root / 'choices.json').read_text())[TRACK_ID]['approvalIssueNumber'], 2)


if __name__ == '__main__':
    unittest.main()
