export function eligibleChoices(tracks) {
  const unique = new Map();
  for (const track of tracks) {
    if (track.status !== 'matched') continue;
    for (const number of track.numbers) {
      if (!unique.has(number)) unique.set(number, { ...track, number });
    }
  }
  return [...unique.values()];
}

export function pickDifferent(choices, previousNumber, random = Math.random) {
  const pool = choices.filter(choice => choice.number !== previousNumber);
  if (!pool.length) return null;
  return pool[Math.floor(random() * pool.length)];
}

export function filterTracks(tracks, query, status) {
  const needle = query.normalize('NFKC').toLocaleLowerCase().replace(/\s/g, '');
  return tracks.filter(track => {
    const haystack = [track.title, ...track.artists, ...track.numbers].join(' ').normalize('NFKC').toLocaleLowerCase().replace(/\s/g, '');
    return (status === 'all' || track.status === status) && haystack.includes(needle);
  });
}
