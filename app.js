const list = document.querySelector('#downloadList');
const empty = document.querySelector('#emptyState');
const notice = document.querySelector('#notice');
const connection = document.querySelector('#connection');
const queueCount = document.querySelector('#queueCount');
const queueLabel = document.querySelector('#queueLabel');
const heroStatus = document.querySelector('#heroStatus');
const heroCard = document.querySelector('.hero-card');
const heroProgress = document.querySelector('#heroProgress');
const currentSpeed = document.querySelector('#currentSpeed');
const peakSpeed = document.querySelector('#peakSpeed');
const diskUsed = document.querySelector('#diskUsed');
const diskPeak = document.querySelector('#diskPeak');
const diskWriteSpeed = document.querySelector('#diskWriteSpeed');
const diskSummary = document.querySelector('#diskSummary');
const diskPeakSummary = document.querySelector('#diskPeakSummary');
const diskMeter = document.querySelector('#diskMeter');
const updatedAt = document.querySelector('#updatedAt');
const pauseAll = document.querySelector('#pauseAll');
const resumeAll = document.querySelector('#resumeAll');
const refreshButton = document.querySelector('#refresh');
const shareButton = document.querySelector('#shareButton');
const shareDialog = document.querySelector('#shareDialog');
const shareLinks = document.querySelector('#shareLinks');
const toast = document.querySelector('#toast');
const newDownloadForm = document.querySelector('#newDownloadForm');
const downloadUrl = document.querySelector('#downloadUrl');
const steamSearchForm = document.querySelector('#steamSearchForm');
const steamSearch = document.querySelector('#steamSearch');
const steamResults = document.querySelector('#steamResults');
let toastTimer;
let pollTimer;
let refreshing = false;
let accessToken = '';
let shareAddresses = [];

try {
  const linkToken = new URLSearchParams(location.hash.slice(1)).get('access');
    accessToken = linkToken || localStorage.getItem('liveDownloadAccess') || '';
  if (linkToken) {
    localStorage.setItem('liveDownloadAccess', linkToken);
    history.replaceState(null, '', `${location.pathname}${location.search}`);
  }
} catch { accessToken = ''; }

const icon = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 17v3h16v-3"/></svg>`;
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const bytes = value => {
  const n = Number(value || 0);
  if (n < 1024) return `${n} B`;
  const units = ['KB','MB','GB','TB']; let amount = n / 1024; let i = 0;
  while (amount >= 1024 && i < units.length - 1) { amount /= 1024; i++; }
  return `${amount >= 100 ? amount.toFixed(0) : amount >= 10 ? amount.toFixed(1) : amount.toFixed(2)} ${units[i]}`;
};
const speed = value => `${bytes(value)}/s`;
const eta = value => {
  const n = Number(value || 0);
  if (!n || n > 86400 * 30) return '';
  if (n < 60) return `${Math.round(n)} sec left`;
  if (n < 3600) return `${Math.floor(n / 60)} min left`;
  return `${Math.floor(n / 3600)} hr ${Math.floor((n % 3600) / 60)} min left`;
};

function showToast(message, error = false) {
  toast.textContent = message;
  toast.classList.toggle('toast-error', error);
  toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('show'), 3300);
}

function authorizedHeaders(headers = {}) {
  const result = new Headers(headers);
  if (accessToken) result.set('Authorization', `Bearer ${accessToken}`);
  return result;
}

async function copyText(value) {
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    const field = document.createElement('textarea');
    field.value = value;
    field.style.position = 'fixed'; field.style.opacity = '0';
    document.body.append(field); field.select();
    document.execCommand('copy'); field.remove();
  }
  showToast('Network address copied');
}

async function loadShareLinks() {
  try {
    const response = await fetch('/api/network', {cache:'no-store'});
    if (!response.ok) return;
    const data = await response.json();
    shareAddresses = data.addresses || [];
    shareLinks.replaceChildren();
    shareAddresses.forEach((host, index) => {
      const addressText = `http://${host}:${data.port || 8765}`;
      const row = document.createElement('div');
      row.className = 'share-link-row';
      const address = document.createElement('div');
      address.className = 'share-link-address';
      const name = document.createElement('strong');
      name.textContent = `Network address ${index + 1}`;
      const code = document.createElement('code');
      code.textContent = addressText;
      code.title = addressText;
      const access = document.createElement('span');
      access.className = 'share-link-address';
      access.innerHTML = `<strong>4-digit access code</strong><code>${escapeHtml(data.pairCode || '----')}</code>`;
      const copy = document.createElement('button');
      copy.className = 'button button-blue';
      copy.type = 'button';
      copy.textContent = 'Copy address';
      copy.addEventListener('click', () => copyText(addressText));
      address.append(name, code);
      row.append(address, access, copy);
      shareLinks.append(row);
    });
    shareButton.hidden = shareAddresses.length === 0;
  } catch { shareButton.hidden = true; }
}

function createCard() {
  const article = document.createElement('article');
  article.className = 'download-card';
  article.innerHTML = `<div class="download-top">
    <div class="game"><div class="game-icon">${icon}</div><div class="game-copy"><div class="game-name"></div><div class="game-sub"></div></div></div>
    <div class="item-actions"><span class="status-tag"></span><button class="button button-outline item-pause" data-action="pause" type="button" hidden>Pause</button><button class="button button-soft item-resume" data-action="resume" type="button" hidden>Resume</button><button class="button button-soft item-retry" data-action="retry" type="button" hidden>Retry</button></div>
  </div>
  <div class="progress-area"><div class="progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100"><div class="progress-fill"></div></div>
    <div class="progress-meta"><span class="meta-left"><strong class="percent-value">0%</strong><span class="meta-divider">·</span><span class="downloaded-text"></span></span><span class="speed-text"></span></div>
  </div><div class="download-error" hidden></div>`;
  return article;
}

function updateCard(element, item, connected) {
  const percent = Math.max(0, Math.min(100, Number(item.percent || 0)));
  const paused = item.paused || /^paused/i.test(item.phase || '');
  const installing = /install|stage/i.test(item.phase || '');
  const hadPreviousFrame = element.dataset.ready === 'true';
  const fill = element.querySelector('.progress-fill');
  const oldPercent = Number(fill.dataset.percent || 0);
  const canControl = !!item.controllable && item.id !== 'steam-client-update' && (item.source === 'http-download' || connected);
  element.querySelector('.game-name').textContent = item.name || 'Steam download';
  element.querySelector('.game-sub').textContent = item.phase || 'Downloading';
  const tag = element.querySelector('.status-tag');
  const failed = /^failed/i.test(item.phase || '');
  const complete = /^complete/i.test(item.phase || '');
  tag.className = `status-tag${paused ? ' paused' : installing ? ' installing' : failed ? ' failed' : complete ? ' complete' : ''}`;
  tag.textContent = paused ? 'Paused' : installing ? 'Installing' : item.phase || 'Downloading';
  const pause = element.querySelector('.item-pause');
  const resume = element.querySelector('.item-resume');
  const retry = element.querySelector('.item-retry');
  pause.hidden = !canControl || item.source !== 'http-download' || paused || failed || complete;
  resume.hidden = !canControl || !paused;
  retry.hidden = !canControl || !failed;
  for (const button of [pause, resume, retry]) {
    button.dataset.appid = item.id;
    button.setAttribute('aria-label', `${button.textContent} ${item.name || 'download'}`);
  }
  const track = element.querySelector('.progress-track');
  track.setAttribute('aria-valuenow', String(Math.round(percent)));
  track.setAttribute('aria-label', `${item.name || 'Download'} progress`);
  fill.classList.toggle('paused', !!paused);
  fill.style.width = `${percent}%`;
  fill.dataset.percent = String(percent);
  const percentValue = element.querySelector('.percent-value');
  percentValue.textContent = `${percent.toFixed(percent % 1 ? 1 : 0)}%`;
  const downloaded = item.total ? `${bytes(item.downloaded || 0)} of ${bytes(item.total)}` : item.phase || 'In queue';
  element.querySelector('.downloaded-text').textContent = downloaded;
  element.querySelector('.speed-text').textContent = [item.speed > 0 ? speed(item.speed) : '', eta(item.etaSeconds)].filter(Boolean).join(' · ');
  const error = element.querySelector('.download-error');
  error.hidden = !item.error;
  error.textContent = item.error || '';
  if (percent > oldPercent + 0.05 && hadPreviousFrame) {
    element.classList.remove('progressing');
    percentValue.classList.remove('percent-bump');
    void element.offsetWidth;
    element.classList.add('progressing');
    percentValue.classList.add('percent-bump');
    setTimeout(() => {
      element.classList.remove('progressing');
      percentValue.classList.remove('percent-bump');
    }, 1050);
  }
  element.dataset.ready = 'true';
}

function paint(data) {
  const items = data.items || [];
  const connected = !!data.controlAvailable;
  const active = items.find(item => item.phase && !item.paused) || items[0];
  connection.classList.toggle('online', connected);
  connection.classList.toggle('offline', !connected && !data.connectionMessage);
  connection.querySelector('span').textContent = data.remote ? 'Remote view' : connected ? 'Steam connected' : 'Local monitor';
  queueCount.textContent = String(items.length);
  queueLabel.textContent = items.length === 1 ? 'item in queue' : 'items in queue';
  const activePercent = active ? Math.max(0, Math.min(100, Number(active.percent || 0))) : 0;
  heroProgress.textContent = active ? `${activePercent.toFixed(activePercent % 1 ? 1 : 0)}%` : '—';
  heroStatus.textContent = active ? `${active.paused ? 'Paused' : active.phase || 'Active'} · ${active.name || 'Steam download'}` : 'Ready for downloads';
  heroCard.classList.toggle('is-idle', !active);
  const metrics = data.metrics || {};
  const disk = metrics.disk || {};
  currentSpeed.textContent = `${bytes(metrics.currentSpeed || 0)}/s`;
  peakSpeed.textContent = `${bytes(metrics.peakSpeed || 0)}/s`;
  diskUsed.textContent = disk.total ? bytes(disk.used) : 'Not available';
  diskSummary.textContent = disk.total ? `${disk.percent}% used · ${bytes(disk.free)} free` : 'Steam library drive space';
  diskPeak.textContent = disk.total ? bytes(disk.peakUsed) : 'Not available';
  diskPeakSummary.textContent = disk.total ? `Highest observed · ${disk.peakPercent}% used` : 'Highest observed drive use';
  diskWriteSpeed.textContent = `${bytes(disk.writeSpeed || 0)}/s`;
  diskMeter.style.width = `${Math.max(0, Math.min(100, Number(disk.percent || 0)))}%`;
  updatedAt.textContent = `Updated ${new Date().toLocaleTimeString([], {hour:'numeric',minute:'2-digit'})}`;
  document.querySelector('#footerTime').textContent = new Date().toLocaleDateString([], {weekday:'short',month:'short',day:'numeric'});

  const wanted = new Set(items.map(item => String(item.id)));
  for (const element of [...list.children]) {
    if (!wanted.has(element.dataset.id)) {
      element.classList.add('leaving');
      setTimeout(() => { if (element.classList.contains('leaving')) element.remove(); }, 220);
    }
  }
  const elements = items.map(item => {
    const id = String(item.id);
    let element = [...list.children].find(child => child.dataset.id === id);
    if (!element) {
      element = createCard();
      element.dataset.id = id;
      list.append(element);
      requestAnimationFrame(() => element.classList.add('entered'));
    }
    element.classList.remove('leaving');
    updateCard(element, item, connected);
    return element;
  });
  elements.forEach((element, index) => {
    const current = list.children[index];
    if (current !== element) list.insertBefore(element, current || null);
  });
  empty.hidden = items.length > 0;
  list.hidden = items.length === 0;
  notice.hidden = !data.connectionMessage;
  notice.textContent = data.connectionMessage || '';
  pauseAll.hidden = !items.some(item => item.controllable && !item.paused);
  resumeAll.hidden = !items.some(item => item.controllable && item.paused);
  if (data.remote) shareButton.hidden = true;
}

async function refresh() {
  if (refreshing) return;
  refreshing = true;
  refreshButton.classList.add('loading');
  try {
    const response = await fetch('/api/status', {cache:'no-store',headers:authorizedHeaders()});
    if (response.status === 401) {
      connection.classList.remove('online'); connection.classList.add('offline');
      connection.querySelector('span').textContent = 'Pairing required';
      heroStatus.textContent = 'Open your private dashboard link';
      queueCount.textContent = '—'; queueLabel.textContent = 'not paired'; heroProgress.textContent = '—';
      currentSpeed.textContent = '—'; peakSpeed.textContent = '—'; diskUsed.textContent = '—'; diskPeak.textContent = '—';
      list.hidden = true; empty.hidden = true;
      notice.hidden = false; notice.textContent = 'Open the private Live Download pairing link shared from your computer.';
      return;
    }
    if (!response.ok) throw new Error(`Dashboard server returned ${response.status}`);
    paint(await response.json());
  } catch (error) {
    connection.classList.remove('online'); connection.classList.add('offline');
    connection.querySelector('span').textContent = 'Offline';
    notice.hidden = false; notice.textContent = `Could not reach the local dashboard: ${error.message}`;
  } finally {
    refreshing = false;
    refreshButton.classList.remove('loading');
    clearTimeout(pollTimer);
    pollTimer = setTimeout(refresh, document.hidden ? 15000 : 4500);
  }
}

async function command(action, appid) {
  const buttons = [...document.querySelectorAll('button[data-action], #pauseAll, #resumeAll')];
  buttons.forEach(button => button.disabled = true);
  try {
    const response = await fetch('/api/control', {method:'POST',headers:authorizedHeaders({'Content-Type':'application/json'}),body:JSON.stringify({action,appid})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Steam did not accept the command');
    const message = action === 'install' ? 'Install request sent to Steam on your PC' : action === 'retry' ? 'Retry requested' : action === 'pause' ? 'Download paused' : 'Download resumed';
    showToast(message);
    clearTimeout(pollTimer);
    pollTimer = setTimeout(refresh, 650);
  } catch (error) { showToast(error.message, true); }
  finally { buttons.forEach(button => button.disabled = false); }
}

newDownloadForm.addEventListener('submit', async event => {
  event.preventDefault();
  const button = newDownloadForm.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const response = await fetch('/api/download', {
      method:'POST',
      headers:authorizedHeaders({'Content-Type':'application/json'}),
      body:JSON.stringify({url:downloadUrl.value.trim()}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Could not start this download');
    downloadUrl.value = '';
    showToast(`Started ${result.name || 'download'}`);
    clearTimeout(pollTimer);
    pollTimer = setTimeout(refresh, 100);
  } catch (error) { showToast(error.message, true); }
  finally { button.disabled = false; }
});

steamSearchForm.addEventListener('submit', async event => {
  event.preventDefault();
  steamResults.replaceChildren();
  const searching = document.createElement('div');
  searching.className = 'steam-search-note';
  searching.textContent = 'Searching Steam Store…';
  steamResults.append(searching);
  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(steamSearch.value.trim())}`, {cache:'no-store',headers:authorizedHeaders()});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Steam search is unavailable');
    steamResults.replaceChildren();
    if (!result.items?.length) {
      const emptyResult = document.createElement('div');
      emptyResult.className = 'steam-search-note';
      emptyResult.textContent = 'No games found. Try a shorter search.';
      steamResults.append(emptyResult);
      return;
    }
    for (const game of result.items) {
      const row = document.createElement('article');
      row.className = 'steam-result';
      const imageUrl = (() => {
        try {
          const parsed = new URL(game.image);
          return parsed.protocol === 'https:' && parsed.hostname.endsWith('.steamstatic.com') ? parsed.href : '';
        } catch { return ''; }
      })();
      if (imageUrl) {
        const image = document.createElement('img');
        image.src = imageUrl;
        image.alt = '';
        image.loading = 'lazy';
        row.append(image);
      }
      const copy = document.createElement('div');
      copy.className = 'steam-result-copy';
      const name = document.createElement('strong');
      name.textContent = game.name;
      const price = document.createElement('small');
      price.textContent = game.price || `Steam app ${game.id}`;
      copy.append(name, price);
      const install = document.createElement('button');
      install.className = 'button button-blue';
      install.type = 'button';
      install.textContent = 'Install';
      install.dataset.appid = String(game.id);
      row.append(copy, install);
      steamResults.append(row);
    }
  } catch (error) {
    steamResults.replaceChildren();
    const failed = document.createElement('div');
    failed.className = 'steam-search-note';
    failed.textContent = error.message;
    steamResults.append(failed);
  }
});

steamResults.addEventListener('click', event => {
  const button = event.target.closest('button[data-appid]');
  if (button) command('install', button.dataset.appid);
});

list.addEventListener('click', event => {
  const button = event.target.closest('button[data-action]');
  if (button && !button.hidden) command(button.dataset.action, button.dataset.appid);
});
pauseAll.addEventListener('click', () => command('pause'));
resumeAll.addEventListener('click', () => command('resume-all'));
refreshButton.addEventListener('click', () => { clearTimeout(pollTimer); refresh(); });
shareButton.addEventListener('click', () => { if (shareDialog.showModal) shareDialog.showModal(); });
document.querySelector('#closeShare').addEventListener('click', () => shareDialog.close());
shareDialog.addEventListener('click', event => { if (event.target === shareDialog) shareDialog.close(); });
document.querySelector('#openSteam').addEventListener('click', () => window.location.assign('steam://open/downloads'));
document.addEventListener('visibilitychange', () => {
  clearTimeout(pollTimer);
  if (!document.hidden) refresh();
  else pollTimer = setTimeout(refresh, 15000);
});
loadShareLinks();
refresh();
