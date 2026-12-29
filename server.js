const http = require('http');
const fs = require('fs');
const crypto = require('crypto');

const rooms = new Map();
const cache = new Map();
const LIB = __dirname + '/library.json';
const MONTH = 30 * 864e5; // ข้อมูลจาก YouTube เก็บไม่เกิน 30 วัน
let library = [];
try { library = JSON.parse(fs.readFileSync(LIB, 'utf8')); } catch {}
const fresh = () => (library = library.filter((s) => Date.now() - s.savedAt < MONTH));

const send = (res, code, data) => {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(data));
};
const body = (req) => new Promise((ok) => {
  let s = '';
  req.on('data', (d) => { s += d; if (s.length > 5000) req.destroy(); });
  req.on('end', () => { try { ok(JSON.parse(s) || {}); } catch { ok({}); } });
});
const isId = (v) => /^[\w-]{11}$/.test(v);

async function search(q) {
  if (cache.has(q)) return cache.get(q);
  const p = new URLSearchParams({ part: 'snippet', type: 'video', videoEmbeddable: 'true',
    maxResults: '8', regionCode: 'TH', q, key: process.env.YT_API_KEY || '' });
  const r = await fetch('https://www.googleapis.com/youtube/v3/search?' + p);
  if (!r.ok) throw new Error('quota');
  const songs = (await r.json()).items.map((i) => ({ id: i.id.videoId, title: i.snippet.title,
    channel: i.snippet.channelTitle, thumb: i.snippet.thumbnails.default.url }));
  if (cache.size > 300) cache.clear();
  cache.set(q, songs);
  return songs;
}

const FILES = { '/': 'index.html', '/search-box.js': 'search-box.js', '/vocal-switch.js': 'vocal-switch.js' };

http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  const path = url.pathname;
  if (FILES[path]) {
    res.writeHead(200, { 'Content-Type': (path === '/' ? 'text/html' : 'text/javascript') + '; charset=utf-8' });
    return fs.createReadStream(__dirname + '/public/' + FILES[path]).pipe(res);
  }
  if (path === '/api/search') {
    const q = (url.searchParams.get('q') || '').trim().slice(0, 100);
    if (!q) return send(res, 200, []);
    try { return send(res, 200, await search(q)); }
    catch { return send(res, 502, { error: 'ค้นหาไม่ได้ (โควตาหมดหรือยังไม่ได้ตั้งคีย์) ลองเลือกจากคลังเพลง' }); }
  }
  if (path === '/api/library') return send(res, 200, fresh());
  if (path === '/api/room' && req.method === 'POST') {
    if (rooms.size > 200) rooms.delete(rooms.keys().next().value);
    const id = crypto.randomBytes(4).toString('hex');
    const key = crypto.randomBytes(12).toString('hex');
    rooms.set(id, { key, queue: [], n: 0 });
    return send(res, 200, { id, key });
  }
  const m = path.match(/^\/api\/room\/(\w+)(\/add|\/next|\/clear)?$/);
  const room = m && rooms.get(m[1]);
  if (!room) return send(res, 404, { error: 'ไม่พบห้อง' });
  if (!m[2]) return send(res, 200, room.queue);
  if (req.method !== 'POST') return send(res, 405, {});
  const b = await body(req);
  if (m[2] === '/add') {
    if (!isId(b.originalId) || !isId(b.karaokeId) || room.queue.length >= 100) return send(res, 400, {});
    const song = { originalId: b.originalId, karaokeId: b.karaokeId, title: String(b.title).slice(0, 150) };
    room.queue.push({ ...song, n: ++room.n });
    library = fresh().filter((s) => s.originalId !== song.originalId);
    library.push({ ...song, savedAt: Date.now() });
    fs.writeFile(LIB, JSON.stringify(library), () => {});
  } else {
    if (b.key !== room.key) return send(res, 403, {});
    if (m[2] === '/clear') room.queue = [];
    else if (room.queue[0] && room.queue[0].n === b.n) room.queue.shift();
  }
  send(res, 200, room.queue);
}).listen(process.env.PORT || 3000);
