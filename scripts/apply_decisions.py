"""Persist owner-approved TJ candidates from GitHub issues without exposing secrets."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlencode

from sync import ROOT, read_json, save_atomic

MARKER = '<!-- spotify-tj-decision -->'


def parse_issue(issue, owner):
    if issue.get('pull_request') or issue.get('state') != 'open' or issue.get('user', {}).get('login', '').casefold() != owner.casefold():
        raise ValueError('저장소 소유자의 열린 승인 요청만 처리합니다.')
    if not issue.get('title', '').startswith('[TJ 승인]'):
        raise ValueError('승인 요청이 아닙니다.')
    body = issue.get('body') or ''
    if body.count(MARKER) != 1:
        raise ValueError('승인 데이터 표식이 올바르지 않습니다.')
    match = re.fullmatch(r'\s*```json\s*\n(.*?)\n```\s*(?:[^`]*?)', body.split(MARKER, 1)[1], flags=re.S)
    if not match:
        raise ValueError('승인 JSON 블록이 올바르지 않습니다.')
    value = json.loads(match[1])
    if not isinstance(value, dict) or set(value) != {'version', 'trackId', 'numbers'} or type(value['version']) is not int or value['version'] != 1:
        raise ValueError('지원하지 않는 승인 데이터입니다.')
    if not isinstance(value['trackId'], str) or not re.fullmatch(r'[A-Za-z0-9]{22}', value['trackId']):
        raise ValueError('Spotify 트랙 ID가 올바르지 않습니다.')
    numbers = value['numbers']
    if not isinstance(numbers, list) or not numbers or not all(isinstance(n, str) and re.fullmatch(r'\d{1,6}', n) for n in numbers):
        raise ValueError('TJ 번호가 올바르지 않습니다.')
    return value


def approve(library, overrides, track_id, numbers):
    """Validate before mutating; keep candidate metadata for future re-selection."""
    track = next((t for t in library['tracks'] if t['id'] == track_id), None)
    if not track:
        raise ValueError('현재 좋아요 목록에 없는 곡입니다.')
    candidates = track.get('candidates', [])
    allowed = {c['number'] for c in candidates} | set(track['numbers'])
    if not numbers or not all(isinstance(n, str) and re.fullmatch(r'\d{1,6}', n) and n in allowed for n in numbers):
        raise ValueError('현재 목록에 없는 후보 번호입니다. 사이트에서 새로고침 후 다시 선택하세요.')
    numbers = list(dict.fromkeys(numbers))
    if track.get('method') == 'manual' and set(track['numbers']) == set(numbers) and set(overrides.get(track_id, {}).get('numbers', [])) == set(numbers):
        return
    confirmed_at = datetime.now(timezone.utc).isoformat()
    overrides[track_id] = {'numbers': numbers, 'candidates': deepcopy(candidates), 'confirmedAt': confirmed_at}
    track.update(status='matched', numbers=numbers, method='manual')
    library['decisionsUpdatedAt'] = confirmed_at


def collect(issues, owner, library, overrides, report=print):
    applied = []
    for issue in sorted(issues, key=lambda item: item['number']):
        if not issue.get('title', '').startswith('[TJ 승인]'):
            continue
        try:
            value = parse_issue(issue, owner)
            # A failed close must not let an older request overwrite a newer
            # approval on the next run. Issue numbers are repository-monotonic.
            previous_issue = overrides.get(value['trackId'], {}).get('approvalIssueNumber', 0)
            if issue['number'] <= previous_issue:
                applied.append(int(issue['number']))
                continue
            approve(library, overrides, value['trackId'], value['numbers'])
            overrides[value['trackId']]['approvalIssueNumber'] = int(issue['number'])
            applied.append(int(issue['number']))
        except (ValueError, KeyError, TypeError) as error:
            report(f"승인 요청 #{issue['number']} 보류: {error}")
    return applied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'config/settings.json')
    parser.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY'))
    args = parser.parse_args()
    if not args.repo or not re.fullmatch(r'[\w.-]+/[\w.-]+', args.repo):
        raise ValueError('GitHub 저장소 owner/name이 필요합니다.')
    owner = args.repo.split('/')[0]
    # Fetch all pending owner approvals so concurrent issue events cannot drop
    # decisions when GitHub replaces a pending workflow run in the same group.
    endpoint = f'repos/{args.repo}/issues?' + urlencode({'state': 'open', 'creator': owner, 'per_page': 100})
    response = subprocess.run(['gh', 'api', '--paginate', '--slurp', endpoint], check=True, capture_output=True, text=True)
    issues = [issue for page in json.loads(response.stdout) for issue in page]
    config = read_json(args.config)
    base = args.config.resolve().parent.parent
    library_path, overrides_path = base / config['output'], base / config['overrides']
    library, overrides = read_json(library_path), read_json(overrides_path)
    applied = collect(issues, owner, library, overrides)
    if applied:
        save_atomic(overrides_path, overrides)
        save_atomic(library_path, library)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            output.write('applied_issue_numbers=' + ','.join(map(str, applied)) + '\n')
    print(f'Applied {len(applied)} owner approval(s).')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f'Approval failed: {error}', file=sys.stderr)
        sys.exit(1)
