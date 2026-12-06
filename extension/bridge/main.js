// The outer shell listens to the original epilogue's Continue action.
const gameFrame = document.querySelector('iframe');
async function enterAfterEpilogue(event) {
  const button = event.target.closest?.('button.et-main__action');
  if (!button || button.closest('article')?.querySelector('h2')?.textContent.trim() !== '尾声') return;
  try {
    const response = await fetch('/api/world/state', { cache: 'no-store' });
    if (!response.ok) throw new Error('无法读取当前局次');
    const state = await response.json();
    if (!['branch', 'finished'].includes(state.phase)) return;
    const player = state.players.find(p => p.player_id === sessionStorage.getItem('echotown-player-id'));
    if (!player) return;
    const next = new URL('/branch/transition.html', location.origin);
    next.searchParams.set('host_run', state.run_id);
    next.searchParams.set('role', player.char_id);
    location.assign(next.href);
  } catch {
    if (confirm('暂时无法读取主线进度。重新连接并进入支线？')) location.reload();
  }
}
function connectFrame() {
  gameFrame.contentDocument?.addEventListener('click', enterAfterEpilogue, true);
}
gameFrame.addEventListener('load', connectFrame);
connectFrame();
