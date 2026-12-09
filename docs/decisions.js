const numberPattern = /^\d{1,6}$/;
const trackPattern = /^[A-Za-z0-9]{22}$/;

export function candidateNumbers(track) {
  return [...new Set([...(track.candidates ?? []).map(c => c.number), ...track.numbers])]
    .filter(n => typeof n === 'string' && numberPattern.test(n));
}

function sameNumbers(left, right) {
  return JSON.stringify([...left].sort()) === JSON.stringify([...right].sort());
}

function basis(track) {
  return JSON.stringify([track.method ?? null, [...track.numbers].sort()]);
}

export function makeDecision(track, numbers) {
  const allowed = new Set(candidateNumbers(track));
  if (!trackPattern.test(track.id) || !Array.isArray(numbers) || !numbers.length || numbers.some(n => !allowed.has(n))) {
    throw new Error('목록에 있는 후보 번호를 선택해 주세요.');
  }
  return { numbers: [...new Set(numbers)], basis: basis(track) };
}

export function parseDecisions(value) {
  if (!value) return {};
  const parsed = JSON.parse(value);
  if (parsed.version !== 1 || !parsed.decisions || typeof parsed.decisions !== 'object' || Array.isArray(parsed.decisions)) throw new Error('저장된 확정 내역 형식이 올바르지 않습니다.');
  const decisions = {};
  for (const [id, decision] of Object.entries(parsed.decisions)) {
    if (!trackPattern.test(id) || !decision || typeof decision.basis !== 'string' || !Array.isArray(decision.numbers) || !decision.numbers.length || !decision.numbers.every(n => typeof n === 'string' && numberPattern.test(n))) throw new Error('저장된 확정 내역 형식이 올바르지 않습니다.');
    decisions[id] = { numbers: [...new Set(decision.numbers)], basis: decision.basis };
  }
  return decisions;
}

export function serializeDecisions(decisions) {
  return JSON.stringify({ version: 1, decisions });
}

export function reconcileDecisions(tracks, decisions) {
  const pending = {};
  let removed = 0;
  const seen = new Set();
  const effective = tracks.map(track => {
    const decision = decisions[track.id];
    if (!decision) return track;
    seen.add(track.id);
    if (track.method === 'manual' && sameNumbers(track.numbers, decision.numbers)) return track;
    const allowed = new Set(candidateNumbers(track));
    if (decision.numbers.some(n => !allowed.has(n)) || (track.method === 'manual' && decision.basis !== basis(track))) {
      removed++;
      return track;
    }
    pending[track.id] = decision;
    return { ...track, status: 'matched', numbers: decision.numbers, method: 'local-manual' };
  });
  removed += Object.keys(decisions).filter(id => !seen.has(id)).length;
  return { tracks: effective, pending, removed };
}

export function approvalUrl(repositoryUrl, track, numbers) {
  const repo = new URL(repositoryUrl);
  if (repo.protocol !== 'https:' || repo.hostname !== 'github.com' || !/^\/[\w.-]+\/[\w.-]+\/?$/.test(repo.pathname)) throw new Error('GitHub 저장소 주소가 올바르지 않습니다.');
  const decision = makeDecision(track, numbers);
  const payload = { version: 1, trackId: track.id, numbers: decision.numbers };
  const url = new URL(`${repo.pathname.replace(/\/$/, '')}/issues/new`, repo.origin);
  url.searchParams.set('title', `[TJ 승인] ${track.title.slice(0, 100)}`);
  url.searchParams.set('body', `사이트에서 선택한 TJ 번호를 저장합니다. 아래 JSON은 수정하지 마세요.\n\n곡: ${track.title}\n아티스트: ${track.artists.join(', ')}\n\n<!-- spotify-tj-decision -->\n\`\`\`json\n${JSON.stringify(payload, null, 2)}\n\`\`\`\n\n저장소 소유자가 제출하면 자동 반영됩니다. 배포 완료 후 이 이슈가 닫힙니다.`);
  return url.href;
}
