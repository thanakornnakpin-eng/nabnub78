// ปุ่มเปิด/ปิดเสียงร้อง โดยสลับระหว่างคลิปต้นฉบับกับคลิปคาราโอเกะของเพลงเดียวกัน
//
// ใช้งาน:
//   const vocal = createVocalSwitch(player, document.querySelector('#vocalBtn'));
//   vocal.load({ originalId, karaokeId, offset });  // เรียกแทน player.loadVideoById ตอนเริ่มเพลง
//
// offset = จำนวนวินาทีที่คลิปคาราโอเกะ "ช้ากว่า" ต้นฉบับ (ติดลบได้)

function youtubeId(url) {
  const m = String(url).match(/(?:youtu\.be\/|[?&]v=|\/shorts\/|\/embed\/)([\w-]{11})/);
  return m ? m[1] : null;
}

function createVocalSwitch(player, button) {
  let song = null;
  let vocalOn = false;
  let cuedAt = null; // ตำแหน่งที่จำไว้เมื่อสลับตอนหยุดเพลง

  function render() {
    button.textContent = vocalOn ? '🗣️ เสียงร้อง: เปิด' : '🎤 เสียงร้อง: ปิด';
    button.setAttribute('aria-pressed', String(vocalOn));
    button.disabled = !(song && song.originalId && song.karaokeId);
  }

  function load(next) {
    song = next;
    cuedAt = null;
    vocalOn = !next.karaokeId; // ไม่มีคลิปคาราโอเกะ ให้เล่นต้นฉบับ
    player.loadVideoById(vocalOn ? next.originalId : next.karaokeId);
    render();
  }

  function toggle() {
    const state = player.getPlayerState();
    const playing = state === YT.PlayerState.PLAYING;
    const stopped = state === YT.PlayerState.PAUSED || state === YT.PlayerState.CUED;
    if (!playing && !stopped) return; // กำลังโหลดอยู่ ยังไม่สลับ

    const now = state === YT.PlayerState.CUED && cuedAt !== null ? cuedAt : player.getCurrentTime();
    const offset = Number(song.offset) || 0;
    vocalOn = !vocalOn;

    const request = {
      videoId: vocalOn ? song.originalId : song.karaokeId,
      startSeconds: Math.max(0, now + (vocalOn ? -offset : offset)),
    };
    cuedAt = playing ? null : request.startSeconds;
    if (playing) player.loadVideoById(request);
    else player.cueVideoById(request);
    render();
  }

  button.addEventListener('click', toggle);
  render();
  return { load };
}
