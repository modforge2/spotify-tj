import { eligibleChoices, filterTracks, pickDifferent } from './selection.js';
import { approvalUrl, makeDecision, parseDecisions, reconcileDecisions, serializeDecisions } from './decisions.js';
import { emptyHistory, parseHistory, recordPick, remainingChoices } from './random-history.js';

const $ = selector => document.querySelector(selector);
let config = { repositoryUrl: $('#repo-link').href, libraryUrl: './data/library.json', pageSize: 50 };
let library = { tracks: [], updatedAt: null };
let sourceLibrary = library;
let decisions = {};
let decisionStorageKey;
let randomStorageKey;
let randomHistory = emptyHistory();
let status = 'all';
let selected = null;
let visibleLimit = config.pageSize;
let loaded = false;
let loading = false;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function spotifyUrl(track) {
  return `https://open.spotify.com/track/${encodeURIComponent(track.id)}`;
}

function githubApprovalLink(track, numbers) {
  const link = element('a', 'approval-link', 'GitHub에 저장 ↗');
  link.href = approvalUrl(config.repositoryUrl, track, numbers);
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.setAttribute('aria-label', `${track.title} 확정 번호를 모든 기기에 저장`);
  return link;
}

function decisionMessage(message, fallbackTrack, fallbackNumbers) {
  const node = $('#decision-message');
  node.replaceChildren(document.createTextNode(message));
  if (fallbackTrack) node.append(document.createTextNode(' '), githubApprovalLink(fallbackTrack, fallbackNumbers));
  node.hidden = false;
}

function applyDecisions() {
  const previousCount = Object.keys(decisions).length;
  const result = reconcileDecisions(sourceLibrary.tracks, decisions);
  decisions = result.pending;
  library = { ...sourceLibrary, tracks: result.tracks };
  if (result.removed) decisionMessage('후보가 바뀌거나 목록에서 삭제된 곡의 브라우저 확정을 해제했습니다. 최신 목록에서 다시 선택하세요.');
  else if (Object.keys(decisions).length < previousCount) decisionMessage('GitHub 저장이 완료된 확정 번호를 불러왔습니다. 모든 기기에 반영되었습니다.');
  // Acknowledged server decisions no longer need a local override.
  try { localStorage.setItem(decisionStorageKey, serializeDecisions(decisions)); } catch { /* A fresh click reports storage failures explicitly. */ }
}

function renderDecisions() {
  const entries = Object.entries(decisions);
  $('#pending-decisions').hidden = entries.length === 0;
  $('#pending-count').textContent = entries.length;
  const list = $('#pending-list');
  list.replaceChildren();
  for (const [id, decision] of entries) {
    const track = sourceLibrary.tracks.find(t => t.id === id);
    if (!track) continue;
    const row = element('li', 'pending-decision');
    const label = element('div', 'pending-label');
    label.append(element('strong', '', track.title), element('span', '', `TJ ${decision.numbers.join(' · ')}`));
    const actions = element('div', 'decision-actions');
    const undo = element('button', 'text-button', '브라우저 확정 취소');
    undo.setAttribute('aria-label', `${track.title} 브라우저 확정 취소`);
    undo.addEventListener('click', () => {
      const next = { ...decisions };
      delete next[id];
      try { localStorage.setItem(decisionStorageKey, serializeDecisions(next)); }
      catch { decisionMessage('브라우저 저장소에 접근할 수 없어 취소하지 못했습니다.'); return; }
      decisions = next;
      applyDecisions();
      selected = null;
      renderPick(); updateStats(); render();
      decisionMessage(`${track.title}: 브라우저 확정을 취소했습니다. GitHub에 제출한 요청은 별도로 확인하세요.`);
    });
    actions.append(githubApprovalLink(track, decision.numbers), undo);
    row.append(label, actions);
    list.append(row);
  }
}

function confirmNumbers(trackId, numbers) {
  const track = sourceLibrary.tracks.find(t => t.id === trackId);
  if (!track) return;
  try {
    const next = { ...decisions, [trackId]: makeDecision(track, numbers) };
    localStorage.setItem(decisionStorageKey, serializeDecisions(next));
    decisions = next;
  } catch {
    decisionMessage('이 브라우저에 저장하지 못했습니다. GitHub에서 직접 저장할 수 있습니다.', track, numbers);
    return;
  }
  applyDecisions();
  selected = null;
  renderPick(); updateStats(); render();
  decisionMessage(`${track.title}: TJ ${numbers.join(' · ')} 확정 완료. 이 브라우저에서 바로 사용할 수 있습니다.`);
  $('#decision-message').focus();
}

function filtered() {
  return filterTracks(library.tracks, $('#search').value, status);
}

function setMessage(title, detail, error = false) {
  const message = $('#message');
  message.replaceChildren(element('strong', '', title), document.createTextNode(detail));
  message.hidden = false;
  message.classList.toggle('error', error);
}

function renderPick() {
  $('#pick-number').textContent = selected?.number ?? '– – – – –';
  $('#pick-title').textContent = selected?.title ?? '당신의 다음 곡';
  $('#pick-artist').textContent = selected?.artists.join(', ') ?? '좋아한 노래 중에서 골라드릴게요';
  $('#copy-number').disabled = !selected;
  const link = $('#pick-spotify');
  link.hidden = !selected;
  if (selected) link.href = spotifyUrl(selected);
  else link.removeAttribute('href');
}

function updateRandomButton() {
  const choices = eligibleChoices(filtered());
  const others = remainingChoices(choices, randomHistory, selected?.number);
  $('#random-button').disabled = !others.length || loading;
  $('#no-repeat').checked = randomHistory.enabled;
  $('#no-repeat').disabled = !loaded || loading;
  $('#reset-random').disabled = !loaded || loading || !randomHistory.trackIds.length;
  $('#random-button span').textContent = selected ? '다른 곡 뽑기' : '랜덤으로 한 곡 뽑기';
  $('#random-note').textContent = choices.length === 0
    ? '현재 목록에 확정된 TJ 번호가 없습니다'
    : others.length === 0
      ? randomHistory.enabled
        ? '현재 목록의 곡을 모두 뽑았어요 · 기록 리셋 또는 필터 변경'
        : '다른 번호가 없습니다 · 필터를 바꾸면 더 고를 수 있어요'
      : randomHistory.enabled
        ? `${others.length}개 번호 남음 · 나온 곡은 리셋 전까지 제외`
        : `현재 목록의 ${choices.length}개 번호에서 선택 · 직전 번호 제외`;
}

function saveRandomHistory() {
  try {
    localStorage.setItem(randomStorageKey, JSON.stringify(randomHistory));
    $('#random-storage-note').hidden = true;
  } catch {
    $('#random-storage-note').textContent = '브라우저에 저장하지 못해 이 탭에서만 기록이 유지됩니다. 새로고침하면 최근 기록이 사라질 수 있습니다.';
    $('#random-storage-note').hidden = false;
  }
}

async function copyNumber(number, button) {
  try {
    await navigator.clipboard.writeText(number);
    $('#copy-status').textContent = `TJ 번호 ${number} 복사 완료`;
    if (button.id === 'copy-number') button.textContent = '복사 완료 ✓';
    else button.setAttribute('aria-label', `TJ ${number} 복사 완료. 다시 복사`);
  } catch {
    $('#copy-status').textContent = `복사할 수 없습니다. TJ 번호 ${number}를 직접 입력해 주세요.`;
    $('#copy-number').textContent = '복사 불가 · 직접 입력';
  }
}

function renderTrack(track, index) {
  const row = element('li', 'track-row');
  row.append(element('span', 'track-index', String(index + 1).padStart(2, '0')));
  const cover = element('span', 'track-cover', '♪');
  cover.setAttribute('aria-hidden', 'true');
  row.append(cover);
  const info = element('div', 'track-info');
  const link = element('a', 'track-title', track.title);
  link.href = spotifyUrl(track);
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  info.append(link, element('p', 'track-artist', track.artists.join(', ')));
  if (['manual', 'local-manual'].includes(track.method)) {
    info.append(element('span', 'manual-badge', track.method === 'manual' ? '직접 확정' : '이 브라우저에서 확정'));
  }
  row.append(info);
  if (track.status === 'matched') {
    const numbers = element('div', 'track-numbers');
    for (const number of track.numbers) {
      const button = element('button', 'number-button', number);
      button.title = 'TJ 번호 복사';
      button.setAttribute('aria-label', `${track.title} TJ 번호 ${number} 복사`);
      button.addEventListener('click', () => copyNumber(number, button));
      numbers.append(button);
    }
    row.append(numbers);
  } else {
    row.append(element('span', `track-status ${track.status}`, track.status === 'review' ? '확인 필요' : '미확인'));
  }
  if ((track.status === 'review' || ['manual', 'local-manual'].includes(track.method)) && track.candidates?.length) {
    const details = element('details', 'candidate-detail');
    details.append(element('summary', '', track.status === 'review' ? '후보 보기 · 맞는 번호 확정하기' : '확정 번호 보기 / 다시 선택'));
    const list = element('ul', 'candidate-list');
    for (const candidate of track.candidates) {
      const item = element('li', 'candidate-option');
      const label = element('div', 'candidate-label');
      label.append(element('strong', '', `TJ ${candidate.number}`), element('span', '', `${candidate.title} / ${candidate.artist}`));
      const isChosen = track.status === 'matched' && track.numbers.length === 1 && track.numbers[0] === candidate.number;
      const button = element('button', 'confirm-button', isChosen ? '확정됨 ✓' : '이 번호 확정');
      button.disabled = isChosen;
      button.setAttribute('aria-label', `${track.title} TJ ${candidate.number} ${isChosen ? '확정됨' : '확정'}`);
      button.addEventListener('click', () => confirmNumbers(track.id, [candidate.number]));
      item.append(label, button);
      list.append(item);
    }
    details.append(list);
    if (track.candidates.length > 1) {
      const allNumbers = [...new Set(track.candidates.map(c => c.number))];
      const allChosen = track.status === 'matched' && allNumbers.length === track.numbers.length && allNumbers.every(n => track.numbers.includes(n));
      const all = element('button', 'confirm-button confirm-all', allChosen ? '모두 확정됨 ✓' : '후보 번호 모두 확정');
      all.disabled = allChosen;
      all.addEventListener('click', () => confirmNumbers(track.id, allNumbers));
      details.append(all);
    }
    details.append(element('p', 'candidate-hint', '확정은 이 브라우저에 저장됩니다. 모든 기기에 반영하려면 GitHub에 저장하세요.'));
    row.append(details);
  }
  return row;
}

function render() {
  renderDecisions();
  const tracks = filtered();
  $('#visible-count').textContent = tracks.length;
  $('#track-list').replaceChildren(...tracks.slice(0, visibleLimit).map(renderTrack));
  $('#load-more').hidden = tracks.length <= visibleLimit;
  if (tracks.length) $('#message').hidden = true;
  else if (!library.updatedAt) setMessage('아직 연결된 곡이 없어요', '아래 연결 안내를 따라 Spotify 좋아요 목록을 가져오세요.');
  else if (!library.tracks.length) setMessage('좋아요 목록이 비어 있어요', 'Spotify에서 곡에 좋아요를 표시하면 다음 동기화에 반영됩니다.');
  else setMessage('찾는 곡이 없어요', '다른 검색어를 입력하거나 필터를 바꿔 보세요.');
  updateRandomButton();
}

function updateStats() {
  const counts = { all: library.tracks.length, matched: 0, review: 0, unmatched: 0 };
  for (const track of library.tracks) counts[track.status]++;
  $('#total-count').textContent = counts.all;
  $('#matched-count').textContent = counts.matched;
  $('#review-count').textContent = counts.review;
  for (const [key, value] of Object.entries(counts)) $(`#filter-${key}`).textContent = value;
  const date = library.updatedAt ? new Date(library.updatedAt) : null;
  $('#last-updated').textContent = date ? new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).format(date) : '연결 대기';
  $('#sync-note').textContent = date ? `${new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false }).format(date)} KST${library.skipped ? ` · 제외 ${library.skipped}곡` : ''}` : 'SPOTIFY → TJ';
  $('#setup').hidden = Boolean(date);
}

function validateLibrary(data) {
  if (data.schemaVersion !== 1 || !Array.isArray(data.tracks) || (data.updatedAt !== null && !Number.isFinite(Date.parse(data.updatedAt)))) throw new Error('목록 형식 오류');
  for (const track of data.tracks) {
    if (typeof track.id !== 'string' || typeof track.title !== 'string' || !Array.isArray(track.artists) || !track.artists.every(a => typeof a === 'string') || !['matched', 'review', 'unmatched'].includes(track.status) || !Array.isArray(track.numbers) || !track.numbers.every(n => typeof n === 'string' && /^\d{1,6}$/.test(n)) || (track.status === 'matched' && !track.numbers.length)) throw new Error('곡 형식 오류');
  }
  return data;
}

async function load() {
  if (loading) return;
  loading = true;
  $('#reload-button').disabled = true;
  updateRandomButton();
  try {
    const response = await fetch(config.libraryUrl, { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const nextLibrary = validateLibrary(await response.json());
    sourceLibrary = nextLibrary;
    applyDecisions();
    loaded = true;
    selected = null;
    visibleLimit = config.pageSize;
    $('#copy-number').textContent = '번호 복사';
    updateStats();
    renderPick();
    render();
  } catch {
    setMessage('목록을 불러오지 못했어요', loaded ? '기존 목록은 유지됩니다. 새로고침 버튼으로 다시 시도하세요.' : '네트워크 상태를 확인하고 새로고침 버튼으로 다시 시도하세요.', true);
  } finally {
    loading = false;
    $('#reload-button').disabled = false;
    updateRandomButton();
  }
}

$('#random-button').addEventListener('click', () => {
  const next = pickDifferent(remainingChoices(eligibleChoices(filtered()), randomHistory, selected?.number), selected?.number);
  if (!next) return;
  selected = next;
  randomHistory = recordPick(randomHistory, next);
  saveRandomHistory();
  $('#copy-number').textContent = '번호 복사';
  renderPick();
  updateRandomButton();
});
$('#no-repeat').addEventListener('change', event => {
  randomHistory = { ...randomHistory, enabled: event.target.checked };
  saveRandomHistory();
  updateRandomButton();
});
$('#reset-random').addEventListener('click', () => {
  randomHistory = emptyHistory(randomHistory.enabled);
  saveRandomHistory();
  selected = null;
  $('#copy-number').textContent = '번호 복사';
  $('#copy-status').textContent = '뽑기 기록을 리셋했습니다. 모든 곡을 다시 뽑을 수 있습니다.';
  renderPick();
  updateRandomButton();
});
$('#copy-number').addEventListener('click', () => { if (selected) copyNumber(selected.number, $('#copy-number')); });
$('#search').addEventListener('input', () => { visibleLimit = config.pageSize; if (loaded) render(); });
document.querySelectorAll('.filter').forEach(button => button.addEventListener('click', () => {
  status = button.dataset.status;
  visibleLimit = config.pageSize;
  document.querySelectorAll('.filter').forEach(filter => {
    const active = filter === button;
    filter.classList.toggle('active', active);
    filter.setAttribute('aria-pressed', String(active));
  });
  if (loaded) render();
}));
$('#load-more').addEventListener('click', () => { visibleLimit += config.pageSize; render(); });
$('#reload-button').addEventListener('click', load);
window.addEventListener('storage', event => {
  if (event.key === randomStorageKey && loaded) {
    try { randomHistory = parseHistory(event.newValue); }
    catch {
      $('#random-storage-note').textContent = '다른 탭의 뽑기 기록을 읽지 못했습니다. 현재 탭의 기록은 유지됩니다.';
      $('#random-storage-note').hidden = false;
      return;
    }
    // A reset in another tab should also make the displayed number eligible.
    if (!randomHistory.trackIds.length) { selected = null; renderPick(); }
    updateRandomButton();
    return;
  }
  if (event.key !== decisionStorageKey || !loaded) return;
  try { decisions = parseDecisions(event.newValue); }
  catch { decisionMessage('다른 탭의 확정 내역을 읽지 못했습니다.'); return; }
  applyDecisions();
  selected = null;
  renderPick(); updateStats(); render();
});
document.addEventListener('keydown', event => {
  if (event.key === '/' && !event.ctrlKey && !event.metaKey && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
    event.preventDefault(); $('#search').focus();
  }
});

try {
  const response = await fetch('./config.json');
  if (!response.ok) throw new Error('설정 로드 실패');
  config = { ...config, ...await response.json() };
  if (!Number.isInteger(config.pageSize) || config.pageSize < 1) throw new Error('pageSize 설정 오류');
  const repo = new URL(config.repositoryUrl);
  if (repo.protocol !== 'https:') throw new Error('저장소 주소 오류');
  $('#repo-link').href = repo.href;
  $('#setup-link').href = `${repo.href}#최초-연결`;
  decisionStorageKey = config.decisionStorageKey ?? `spotify-tj:decisions:${repo.href}`;
  randomStorageKey = config.randomStorageKey ?? `spotify-tj:random-history:${repo.href}`;
  try { randomHistory = parseHistory(localStorage.getItem(randomStorageKey)); }
  catch {
    $('#random-storage-note').textContent = '저장된 뽑기 기록을 읽지 못해 새 기록으로 시작합니다.';
    $('#random-storage-note').hidden = false;
  }
  try { decisions = parseDecisions(localStorage.getItem(decisionStorageKey)); }
  catch { decisionMessage('브라우저 확정 내역을 읽지 못했습니다. GitHub에 저장된 목록은 정상적으로 불러옵니다.'); }
  visibleLimit = config.pageSize;
  await load();
} catch {
  setMessage('사이트 설정을 불러오지 못했어요', '페이지를 새로고침해 주세요.', true);
}
