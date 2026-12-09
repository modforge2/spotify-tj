import test from 'node:test';
import assert from 'node:assert/strict';
import { approvalUrl, makeDecision, parseDecisions, reconcileDecisions, serializeDecisions } from '../docs/decisions.js';
import { eligibleChoices, filterTracks } from '../docs/selection.js';

const track = { id: 'a'.repeat(22), title: 'Song & <title>', artists: ['Artist'], status: 'review', method: 'candidate', numbers: [], candidates: [{ number: '12345' }, { number: '67890' }] };
const choices = numbers => ({ [track.id]: makeDecision(track, numbers) });

test('confirmation survives serialization and immediately joins matching/random selection', () => {
  const saved = parseDecisions(serializeDecisions(choices(['12345', '12345'])));
  const result = reconcileDecisions([track], saved);
  assert.deepEqual(eligibleChoices(result.tracks).map(t => t.number), ['12345']);
  assert.equal(filterTracks(result.tracks, '', 'review').length, 0);
  assert.equal(result.tracks[0].method, 'local-manual');
  assert.equal(track.status, 'review');
});

test('unknown numbers, empty choices and malformed storage are rejected', () => {
  for (const numbers of [[], ['99999'], [12345]]) assert.throws(() => makeDecision(track, numbers));
  for (const value of ['garbage', '{}', '{"version":1,"decisions":[]}']) assert.throws(() => parseDecisions(value));
  assert.deepEqual(parseDecisions(null), {});
});

test('server acknowledgement removes pending decision regardless of number order', () => {
  const server = { ...track, status: 'matched', method: 'manual', numbers: ['67890', '12345'] };
  const result = reconcileDecisions([server], choices(['12345', '67890']));
  assert.deepEqual(result.pending, {});
  assert.equal(result.tracks[0].method, 'manual');
  assert.equal(result.removed, 0);
});

test('changed candidates, removed tracks and newer server decisions invalidate stale choices', () => {
  for (const tracks of [[], [{ ...track, candidates: [] }], [{ ...track, status: 'matched', method: 'manual', numbers: ['67890'] }]]) {
    const result = reconcileDecisions(tracks, choices(['12345']));
    assert.equal(result.removed, 1);
    assert.deepEqual(result.pending, {});
  }
});

test('a user can change an existing manual decision without losing it on reload', () => {
  const server = { ...track, status: 'matched', method: 'manual', numbers: ['12345', '67890'] };
  const saved = { [track.id]: makeDecision(server, ['67890']) };
  const result = reconcileDecisions([server], saved);
  assert.equal(result.tracks[0].method, 'local-manual');
  assert.deepEqual(result.tracks[0].numbers, ['67890']);
});

test('GitHub link targets configured repository and carries validated JSON', () => {
  const url = new URL(approvalUrl('https://github.com/example/music/', track, ['12345']));
  assert.equal(url.pathname, '/example/music/issues/new');
  assert.equal(url.searchParams.get('title'), '[TJ 승인] Song & <title>');
  const payload = JSON.parse(url.searchParams.get('body').match(/```json\n(.*?)\n```/s)[1]);
  assert.deepEqual(payload, { version: 1, trackId: track.id, numbers: ['12345'] });
  assert.throws(() => approvalUrl('https://evil.test/example/music', track, ['12345']));
});
