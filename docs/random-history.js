export function emptyHistory(enabled = false) {
  return { version: 1, enabled, trackIds: [], numbers: [] };
}

export function parseHistory(value) {
  if (!value) return emptyHistory();
  const history = JSON.parse(value);
  if (!history || history.version !== 1 || typeof history.enabled !== 'boolean'
      || !Array.isArray(history.trackIds) || !history.trackIds.every(id => typeof id === 'string' && id.length > 0)
      || !Array.isArray(history.numbers) || !history.numbers.every(n => typeof n === 'string' && /^\d{1,6}$/.test(n))) {
    throw new Error('뽑기 기록 형식 오류');
  }
  return { version: 1, enabled: history.enabled, trackIds: [...new Set(history.trackIds)], numbers: [...new Set(history.numbers)] };
}

export function recordPick(history, choice) {
  return {
    ...history,
    trackIds: [...new Set([...history.trackIds, choice.id])],
    // Exclude all confirmed numbers for this song, including another recording.
    numbers: [...new Set([...history.numbers, ...choice.numbers, choice.number])],
  };
}

export function remainingChoices(choices, history, previousNumber) {
  const tracks = new Set(history.trackIds);
  const numbers = new Set(history.numbers);
  return choices.filter(choice => choice.number !== previousNumber
    && (!history.enabled || (!tracks.has(choice.id) && !numbers.has(choice.number))));
}
