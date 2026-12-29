import json, os, re, secrets, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, urlencode
from urllib.request import urlopen
from urllib.error import HTTPError
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(ROOT, 'library.json')
MONTH = 30 * 86400  # ข้อมูลจาก YouTube เก็บไม่เกิน 30 วัน
FILES = {'/': 'index.html', '/search-box.js': 'search-box.js', '/vocal-switch.js': 'vocal-switch.js'}
rooms, cache, lock = {}, {}, threading.Lock()
try:
    with open(LIB, encoding='utf-8') as f:
        library = json.load(f)
except (OSError, ValueError):
    library = []

def fresh():
    library[:] = [s for s in library if time.time() - s['savedAt'] < MONTH]
    return library

LIMIT = int(os.environ.get('YT_DAILY_LIMIT', 100))  # ครั้งค้นหาต่อวัน
QUOTA = os.path.join(ROOT, 'quota.json')
qlock = threading.Lock()
try:
    with open(QUOTA) as f:
        quota = json.load(f)
except (OSError, ValueError):
    quota = {'day': '', 'used': 0}

def use_quota(n=0, exhausted=False):
    # โควตา YouTube รีเซ็ตเที่ยงคืนเวลาแปซิฟิก
    with qlock:
        today = datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()
        if quota['day'] != today:
            quota.update(day=today, used=0)
        quota['used'] = LIMIT if exhausted else quota['used'] + n
        if n or exhausted:
            with open(QUOTA, 'w') as f:
                json.dump(quota, f)
        return {'left': max(0, LIMIT - quota['used']), 'limit': LIMIT}

def search(q):
    if q not in cache:
        p = urlencode(dict(part='snippet', type='video', videoEmbeddable='true', maxResults=8,
                           regionCode='TH', q=q, key=os.environ.get('YT_API_KEY', '')))
        try:
            with urlopen('https://www.googleapis.com/youtube/v3/search?' + p, timeout=10) as r:
                items = json.load(r)['items']
        except HTTPError as e:
            reason = e.read()
            if b'quotaExceeded' in reason or b'rateLimitExceeded' in reason and b'per day' in reason:
                use_quota(exhausted=True)
            else:
                use_quota(1)  # คำขอที่ผิดพลาดก็ถูกนับ
            raise
        use_quota(1)
        if len(cache) > 300:
            cache.clear()
        cache[q] = [dict(id=i['id']['videoId'], title=i['snippet']['title'],
                         channel=i['snippet']['channelTitle'],
                         thumb=i['snippet']['thumbnails']['default']['url']) for i in items]
    return cache[q]

class Handler(BaseHTTPRequestHandler):
    def send(self, code, data, kind='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in FILES:
            name = FILES[url.path]
            with open(os.path.join(ROOT, name), 'rb') as f:
                return self.send(200, f.read(), 'text/html' if name.endswith('html') else 'text/javascript')
        if url.path == '/api/search':
            q = parse_qs(url.query).get('q', [''])[0].strip()[:100]
            try:
                return self.send(200, search(q) if q else [])
            except Exception:
                return self.send(502, {'error': 'ค้นหาไม่ได้ (โควตาหมดหรือยังไม่ได้ตั้งคีย์) ลองเลือกจากคลังเพลง'})
        if url.path == '/api/quota':
            return self.send(200, use_quota())
        if url.path == '/api/library':
            with lock:
                return self.send(200, fresh())
        m = re.fullmatch(r'/api/room/(\w+)', url.path)
        if m and m[1] in rooms:
            return self.send(200, rooms[m[1]]['queue'])
        self.send(404, {'error': 'ไม่พบ'})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            size = min(int(self.headers.get('Content-Length') or 0), 5000)
            b = dict(json.loads(self.rfile.read(size) or b'{}'))
        except (ValueError, TypeError):
            b = {}
        with lock:
            code, data = self.post(path, b)
        self.send(code, data)

    def post(self, path, b):
        if path == '/api/room':
            if len(rooms) > 200:
                del rooms[next(iter(rooms))]
            rid, key = secrets.token_hex(4), secrets.token_hex(12)
            rooms[rid] = {'key': key, 'queue': [], 'n': 0}
            return 200, {'id': rid, 'key': key}
        m = re.fullmatch(r'/api/room/(\w+)/(add|next|clear|move)', path)
        if not m or m[1] not in rooms:
            return 404, {'error': 'ไม่พบห้อง'}
        room, action = rooms[m[1]], m[2]
        if action == 'add':
            ids = [str(b.get('originalId')), str(b.get('karaokeId'))]
            if len(room['queue']) >= 100 or not all(re.fullmatch(r'[\w-]{11}', i) for i in ids):
                return 400, {}
            song = dict(originalId=ids[0], karaokeId=ids[1], title=str(b.get('title'))[:150])
            room['n'] += 1
            room['queue'].append(dict(song, n=room['n']))
            library[:] = [s for s in fresh() if s['originalId'] != ids[0]]
            library.append(dict(song, savedAt=time.time()))
            with open(LIB, 'w', encoding='utf-8') as f:
                json.dump(library, f)
        elif b.get('key') != room['key']:
            return 403, {}
        elif action == 'move':
            q = room['queue']
            i = next((i for i, s in enumerate(q) if s['n'] == b.get('n')), -1)
            j = i + (-1 if b.get('up') else 1)
            if i > 0 and 0 < j < len(q):  # เพลงแรกกำลังเล่นอยู่ ไม่ให้สลับ
                q[i], q[j] = q[j], q[i]
        elif action == 'clear':
            room['queue'].clear()
        elif room['queue'] and room['queue'][0]['n'] == b.get('n'):
            room['queue'].pop(0)
        return 200, room['queue']

if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 10000))), Handler).serve_forever()
