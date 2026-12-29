// ช่องค้นหาเพลง: เลือกต้นฉบับ แล้วเลือกคลิปคาราโอเกะ
// ใช้งาน:  createSongSearch(document.querySelector('#search'), (song) => ส่งเข้าคิว(song));
function createSongSearch(root, onPick) {
  root.innerHTML = `
    <input type="search" placeholder="พิมพ์ชื่อเพลงหรือศิลปิน" aria-label="ค้นหาเพลง">
    <button type="button">ค้นหา</button>
    <p role="status"></p>
    <p></p>
    <div></div>`;
  const [input, button, status, quota, list] = root.children;
  async function showQuota() {
    try {
      const q = await (await fetch('/api/quota')).json();
      quota.textContent = `🔎 ค้นหาได้อีกประมาณ ${q.left}/${q.limit} ครั้ง (≈ ${Math.floor(q.left / 2)} เพลง)`;
    } catch {}
  }
  showQuota();
  setInterval(showQuota, 30000);
  const decode = (s) => new DOMParser().parseFromString(s, 'text/html').body.textContent;

  async function search(q, message, choose) {
    status.textContent = 'กำลังค้นหา…';
    list.replaceChildren();
    try {
      const r = await fetch('/api/search?q=' + encodeURIComponent(q));
      const songs = await r.json();
      if (!r.ok) throw new Error(songs.error);
      status.textContent = songs.length ? message : 'ไม่พบเพลง ลองคำค้นอื่น';
      for (const s of songs) {
        const row = document.createElement('button');
        row.type = 'button';
        row.style.cssText = 'display:flex;gap:8px;width:100%;text-align:left;margin:6px 0';
        const img = new Image(80);
        img.src = s.thumb;
        img.alt = '';
        const text = document.createElement('span');
        text.textContent = `${decode(s.title)} (${decode(s.channel)})`;
        row.append(img, text);
        row.onclick = () => choose(s);
        list.append(row);
      }
    } catch (e) {
      status.textContent = e.message;
    }
    showQuota();
  }

  function start() {
    const q = input.value.trim();
    if (!q) return;
    search(q, 'แตะเพลงต้นฉบับ (มีเสียงร้อง)', (original) => {
      const title = decode(original.title);
      search(title + ' คาราโอเกะ', 'แตะคลิปคาราโอเกะของเพลงเดียวกัน', (karaoke) => {
        onPick({ title, originalId: original.id, karaokeId: karaoke.id, offset: 0 });
        list.replaceChildren();
        input.value = '';
        status.textContent = 'ส่งเข้าคิวแล้ว: ' + title;
      });
    });
  }

  button.onclick = start;
  input.onkeydown = (e) => { if (e.key === 'Enter' && !e.isComposing) start(); };
}
