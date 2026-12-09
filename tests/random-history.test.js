import test from 'node:test';
import assert from 'node:assert/strict';
import { eligibleChoices, pickDifferent } from '../docs/selection.js';
import { emptyHistory, parseHistory, recordPick, remainingChoices } from '../docs/random-history.js';

const tracks = [
  { id: 'one', status: 'matched', numbers: ['12345', '67890'] },
  { id: 'duplicate', status: 'matched', numbers: ['12345'] },
  { id: 'two', status: 'matched', numbers: ['54321'] },
];
const choices = eligibleChoices(tracks);

test('a song and all its numbers stay excluded until reset, including duplicate album entries', () => {
  const history = recordPick(emptyHistory(true), choices[0]);
  assert.deepEqual(remainingChoices(choices, history).map(c => c.number), ['54321']);
  assert.equal(remainingChoices(eligibleChoices(tracks.slice(1, 2)), history).length, 0);
  assert.equal(remainingChoices(choices, emptyHistory(history.enabled)).length, 3);
});

test('drawing to exhaustion never repeats a track or TJ number and never auto-resets', () => {
  for (let trial = 0; trial < 100; trial++) {
    let history = emptyHistory(true);
    const picked = [];
    let choice;
    while ((choice = pickDifferent(remainingChoices(choices, history), null))) {
      assert.ok(!picked.some(p => p.id === choice.id || p.number === choice.number));
      picked.push(choice);
      history = recordPick(history, choice);
    }
    assert.equal(picked.length, 2);
    assert.equal(pickDifferent(remainingChoices(choices, history), null), null);
  }
});

test('refresh and filter changes preserve history; newly confirmed numbers on a drawn track stay excluded', () => {
  const history = parseHistory(JSON.stringify(recordPick(emptyHistory(true), choices[0])));
  assert.equal(remainingChoices(choices.slice(0, 1), history).length, 0);
  assert.equal(remainingChoices(choices, history).length, 1);
  assert.equal(remainingChoices([{ ...tracks[0], number: '99999' }], history).length, 0);
  assert.equal(remainingChoices([{ id: 'new', number: '11111' }], history).length, 1);
});

test('disabling exclusion preserves history but restores normal previous-number behavior', () => {
  const history = recordPick(emptyHistory(), choices[0]);
  assert.equal(remainingChoices(choices, history, '12345').length, 2);
  assert.equal(remainingChoices(choices, { ...history, enabled: true }, '12345').length, 1);
  assert.deepEqual(history.numbers, ['12345', '67890']);
});

test('single-song pool stops after one draw and reset makes it eligible again', () => {
  const single = choices.slice(0, 1);
  const history = recordPick(emptyHistory(true), single[0]);
  assert.equal(remainingChoices(single, history).length, 0);
  assert.equal(remainingChoices(single, emptyHistory(true)).length, 1);
  assert.equal(remainingChoices([], history).length, 0);
});

test('malformed saved histories fail explicitly and duplicate records are collapsed', () => {
  assert.deepEqual(parseHistory(null), emptyHistory());
  for (const value of ['null', '{}', 'broken', JSON.stringify({ ...emptyHistory(), enabled: 'yes' }), JSON.stringify({ ...emptyHistory(), numbers: [12345] })]) {
    assert.throws(() => parseHistory(value));
  }
  const history = recordPick(recordPick(emptyHistory(), choices[0]), choices[0]);
  assert.deepEqual(history.trackIds, ['one']);
  assert.deepEqual(history.numbers, ['12345', '67890']);
});
