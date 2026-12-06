// Keep the original game's seat while the player is looking at the extension.
(() => {
  const hostRun = new URLSearchParams(location.search).get('host_run');
  const player = sessionStorage.getItem('echotown-player-id');
  if (!hostRun || !player) return;
  let socket, retry;
  let active = false;
  function connect() {
    const url = new URL('/ws', location.href);
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    url.searchParams.set('player_id', player);
    socket = new WebSocket(url);
    socket.onmessage = ({data}) => {
      const message = JSON.parse(data);
      if (message.type === 'snapshot' && message.data.run_id !== hostRun) {
        active = false;
        socket.close();
      }
    };
    socket.onclose = () => { if (active) retry = setTimeout(connect, 900); };
  }
  function start() { if (!active) { active = true; connect(); } }
  addEventListener('pagehide', () => { active = false; clearTimeout(retry); socket?.close(); });
  addEventListener('pageshow', event => { if (event.persisted) start(); });
  start();
})();
