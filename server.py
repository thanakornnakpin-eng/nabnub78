#!/usr/bin/env python3
"""nabnub78 New Year Karaoke — lightweight collaborative YouTube jukebox.
Inspired by WaterMusic (GPL-3.0-or-later): https://github.com/Tonwalter888/WaterMusic
This independent implementation keeps the same broad concept and credits the upstream project.
"""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from pathlib import Path
import json, os, re, secrets, threading, time, mimetypes

BASE = Path(__file__).parent
PUBLIC = BASE / "public"
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8080"))
ROOMS = {}
LOCK = threading.RLock()
SUBSCRIBERS = {}

def clean_room_id(value):
    value = re.sub(r"[^a-zA-Z0-9_-]", "", str(value or ""))[:32]
    return value

def room_snapshot(room):
    return {
        "id": room["id"], "name": room["name"], "closed": room["closed"],
        "queue": room["queue"], "current": room["current"],
        "playing": room["playing"], "updated": room["updated"]
    }

def broadcast(room_id):
    with LOCK:
        room = ROOMS.get(room_id)
        if not room: return
        payload = json.dumps(room_snapshot(room), ensure_ascii=False)
        listeners = list(SUBSCRIBERS.get(room_id, []))
    for q in listeners:
        try: q.put_nowait(payload)
        except Exception: pass

class Handler(BaseHTTPRequestHandler):
    server_version = "nabnub78/1.0"
    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        try:
            n = min(int(self.headers.get("Content-Length", "0")), 16384)
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def require_host(self, room):
        token = self.headers.get("X-Host-Token", "")
        return bool(token and secrets.compare_digest(token, room["hostToken"]))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Host-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/room":
            rid = clean_room_id(parse_qs(u.query).get("id", [""])[0])
            with LOCK: room = ROOMS.get(rid)
            if not room: return self.send_json({"error":"ไม่พบห้องนี้"}, 404)
            if room["closed"]: return self.send_json({"error":"ห้องนี้ปิดแล้ว"}, 410)
            return self.send_json(room_snapshot(room))
        if u.path == "/api/events":
            rid = clean_room_id(parse_qs(u.query).get("id", [""])[0])
            with LOCK:
                room = ROOMS.get(rid)
                if not room or room["closed"]:
                    return self.send_json({"error":"ไม่พบห้องหรือห้องปิดแล้ว"}, 404)
                q = __import__("queue").Queue(maxsize=20)
                SUBSCRIBERS.setdefault(rid, []).append(q)
                initial = json.dumps(room_snapshot(room), ensure_ascii=False)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            try:
                self.wfile.write(("data: "+initial+"\n\n").encode()); self.wfile.flush()
                while True:
                    try: msg = q.get(timeout=18)
                    except Exception:
                        msg = ": keepalive"
                    self.wfile.write((("data: "+msg) if not msg.startswith(":") else msg).encode()+b"\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with LOCK:
                    if q in SUBSCRIBERS.get(rid, []): SUBSCRIBERS[rid].remove(q)
            return
        if u.path == "/api/qr":
            try:
                import qrcode
                from qrcode.image.svg import SvgPathImage
                data = parse_qs(u.query).get("data", [""])[0]
                img = qrcode.make(data, image_factory=SvgPathImage, box_size=8, border=2)
                import io
                b = io.BytesIO(); img.save(b)
                raw = b.getvalue()
                self.send_response(200); self.send_header("Content-Type","image/svg+xml")
                self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(raw)))
                self.end_headers(); self.wfile.write(raw)
            except Exception as e:
                self.send_json({"error":"QR generation failed"}, 500)
            return
        # Frontend routes
        if u.path.startswith("/api/"): return self.send_json({"error":"Not found"},404)
        path = "/index.html" if u.path == "/" else u.path
        target = (PUBLIC / unquote(path.lstrip("/"))).resolve()
        if not str(target).startswith(str(PUBLIC.resolve())) or not target.is_file():
            target = PUBLIC / "index.html"
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self.send_response(200); self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype in ("application/javascript","application/json") else ""))
        self.send_header("Cache-Control","no-cache"); self.send_header("Content-Length",str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def do_POST(self):
        u = urlparse(self.path); data = self.body()
        if u.path == "/api/create":
            name = str(data.get("name") or "New Year Party").strip()[:48] or "New Year Party"
            rid = secrets.token_urlsafe(5).replace("-","").replace("_","")[:8].lower()
            room = {"id":rid,"name":name,"hostToken":secrets.token_urlsafe(32),
                    "queue":[],"current":None,"playing":False,"closed":False,"updated":time.time()}
            with LOCK: ROOMS[rid] = room
            return self.send_json({"roomId":rid,"hostToken":room["hostToken"],"room":room_snapshot(room)})
        rid = clean_room_id(data.get("roomId"))
        with LOCK: room = ROOMS.get(rid)
        if not room: return self.send_json({"error":"ไม่พบห้องนี้"},404)
        if room["closed"]: return self.send_json({"error":"ห้องนี้ปิดแล้ว"},410)
        if u.path == "/api/add":
            url = str(data.get("url") or "").strip()
            m = re.search(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/))([A-Za-z0-9_-]{11})", url)
            if not m: return self.send_json({"error":"ลิงก์ YouTube ไม่ถูกต้อง ลองคัดลอก URL ของวิดีโอมาใหม่"},400)
            video = {"id":m.group(1),"title":str(data.get("title") or "เพลงจาก YouTube")[:100],
                     "by":str(data.get("nickname") or "เพื่อนในปาร์ตี้")[:24],
                     "key":secrets.token_hex(6)}
            with LOCK:
                if len(room["queue"]) >= 100: return self.send_json({"error":"คิวเต็มแล้ว (สูงสุด 100 เพลง)"},400)
                room["queue"].append(video); room["updated"]=time.time()
                if room["current"] is None and len(room["queue"]) == 1: pass
            broadcast(rid); return self.send_json({"ok":True,"song":video})
        if u.path in ("/api/skip","/api/remove","/api/clear","/api/close","/api/toggle"):
            if not self.require_host(room): return self.send_json({"error":"คำสั่งนี้สำหรับผู้ดูแลห้องเท่านั้น"},403)
            with LOCK:
                if u.path == "/api/skip":
                    if room["queue"]: room["queue"].pop(0)
                    room["current"] = None; room["playing"] = False
                elif u.path == "/api/remove":
                    key = str(data.get("key",""))
                    room["queue"] = [s for s in room["queue"] if s["key"] != key]
                elif u.path == "/api/clear":
                    room["queue"] = []; room["current"] = None; room["playing"] = False
                elif u.path == "/api/close":
                    room["closed"] = True; room["queue"] = []; room["current"] = None
                elif u.path == "/api/toggle":
                    room["playing"] = bool(data.get("playing"))
                room["updated"] = time.time()
            broadcast(rid); return self.send_json({"ok":True})
        if u.path == "/api/current":
            if not self.require_host(room): return self.send_json({"error":"เฉพาะผู้ดูแล"},403)
            with LOCK:
                vid = data.get("videoId")
                room["current"] = vid
                room["playing"] = bool(data.get("playing"))
                room["updated"] = time.time()
            broadcast(rid); return self.send_json({"ok":True})
        return self.send_json({"error":"Not found"},404)

if __name__ == "__main__":
    print(f"nabnub78 Karaoke listening on {HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
