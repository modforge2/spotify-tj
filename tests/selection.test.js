import test from 'node:test';
import assert from 'node:assert/strict';
import { eligibleChoices, filterTracks, pickDifferent } from '../docs/selection.js';

const tracks = [
  { id: 'one', title: 'Dynamite', artists: ['BTS'], status: 'matched', numbers: ['75520'] },
  { id: 'two', title: 'Dynamite (duplicate album)', artists: ['BTS'], status: 'matched', numbers: ['75520'] },
  { id: 'three', title: '밤편지', artists: ['아이유'], status: 'matched', numbers: ['46716'] },
  { id: 'review', title: 'Unknown', artists: ['Singer'], status: 'review', numbers: [] },
];

test('random pool deduplicates TJ numbers and excludes unconfirmed entries', () => {
  assert.deepEqual(eligibleChoices(tracks).map(c => c.number), ['75520', '46716']);
});
test('never returns the previous number, across repeated clicks', () => {
  let previous = null;
  for (let i = 0; i < 1000; i++) {
    const picked = pickDifferent(eligibleChoices(tracks), previous);
    assert.notEqual(picked.number, previous);
    previous = picked.number;
  }
});
test('empty and single-number libraries do not loop or repeat', () => {
  assert.equal(pickDifferent([], null), null);
  const choices = eligibleChoices(tracks.slice(0, 1));
  assert.equal(pickDifferent(choices, null).number, '75520');
  assert.equal(pickDifferent(choices, '75520'), null);
});
test('searches title, artist, and number and respects filters', () => {
  assert.equal(filterTracks(tracks, '밤 편지', 'all')[0].id, 'three');
  assert.equal(filterTracks(tracks, 'bTs', 'matched').length, 2);
  assert.equal(filterTracks(tracks, '75520', 'review').length, 0);
  assert.equal(filterTracks(tracks, '', 'review')[0].id, 'review');
});
