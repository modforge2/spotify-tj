import { eligibleChoices, filterTracks, pickDifferent } from './selection.js';

const $ = selector => document.querySelector(selector);
let config = { repositoryUrl: $('#repo-link').href, libraryUrl: './data/library.json', pageSize: 50 };
let library = { tracks: [], updatedAt: null };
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
  const others = choices.filter(choice => choice.number !== selected?.number);
  $('#random-button').disabled = !others.length || loading;
  $('#random-button span').textContent = selected ? '다른 곡 뽑기' : '랜덤으로 한 곡 뽑기';
  $('#random-note').textContent = choices.length === 0
    ? '현재 목록에 확정된 TJ 번호가 없습니다'
    : others.length === 0
      ? '다른 번호가 없습니다 · 필터를 바꾸면 더 고를 수 있어요'
      : `현재 목록의 ${choices.length}개 번호에서 선택 · 직전 번호 제외`;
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
  if (track.status === 'review' && track.candidates?.length) {
    const details = element('details', 'candidate-detail');
    details.append(element('summary', '', '후보 보기 · 아직 확정되지 않은 번호'));
    const list = element('ul');
    for (const candidate of track.candidates) {
      list.append(element('li', '', `${candidate.title} / ${candidate.artist} · TJ ${candidate.number}`));
    }
    details.append(list);
    row.append(details);
  }
  return row;
}

function render() {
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
    library = nextLibrary;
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
  const next = pickDifferent(eligibleChoices(filtered()), selected?.number);
  if (!next) return;
  selected = next;
  $('#copy-number').textContent = '번호 복사';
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
  visibleLimit = config.pageSize;
  await load();
} catch {
  setMessage('사이트 설정을 불러오지 못했어요', '페이지를 새로고침해 주세요.', true);
}
