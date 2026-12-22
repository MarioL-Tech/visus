'use strict';

// Presentation mode: only a user-selected display surface, never a camera
// or microphone. No capture until both TV approval and a second local click.
if (navigator.mediaDevices?.getDisplayMedia && window.CompressionStream) {
  $('#share-screen').hidden = false;
  $('#screen-info').textContent = 'Open Apps → Receive screen on the TV first. Silent · up to 4 fps · 15 minutes. Keep this page visible.';
  $('#share-screen').onclick = offerScreen;
}

async function offerScreen() {
  if (!token || transfer || stopping || sharing.open) return;
  const job = transfer = { token, screen: true };
  sharing.dataset.kind = 'screen';
  $('#photo-title').textContent = 'Share screen';
  $('#share-instructions').textContent = 'Choose a single window when possible. Anything visible on the chosen surface, including notifications, may appear on the TV.';
  photoStatus.textContent = 'Waiting for TV approval. Tap OK on the G20S and follow the TV prompt.';
  selectPhoto.disabled = true;
  selectPhoto.textContent = 'Choose screen';
  closePhoto.disabled = false;
  closePhoto.textContent = 'Cancel';
  cancelGestures();
  sharing.showModal();
  try {
    const { id, chunk, repeatFrame } = await shareRequest(job, 'offer', { format: 'rgb24-deflate-960x540' });
    if (transfer !== job) {
      shareRequest(job, 'cancel', { id }).catch(() => {});
      return;
    }
    job.id = id;
    job.chunk = chunk;
    job.repeatFrame = repeatFrame === true;
    while (transfer === job && !job.started) {
      await new Promise(resolve => setTimeout(resolve, 650));
      if (transfer !== job || job.started) return;
      const { phase } = await shareRequest(job, 'status', { id });
      if (transfer !== job || job.started) return;
      if (phase === 'receiving' && !job.choose) {
        photoStatus.textContent = 'TV approved. Choose a window, tab or screen within 30 seconds.';
        selectPhoto.disabled = false;
        job.choose = () => captureScreen(job);
      }
    }
  } catch (error) {
    if (transfer === job) await stopSharing(error.name === 'Error' ? error.message : 'TV unavailable.');
  }
}

async function captureScreen(job) {
  if (job.choosing || transfer !== job) return;
  job.choosing = true;
  selectPhoto.disabled = true;
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({
      audio: false, video: { frameRate: { ideal: 4, max: 4 } }
    });
    const video = document.createElement('video');
    job.release = () => {
      clearTimeout(job.timeout);
      for (const track of stream.getTracks()) track.stop();
      video.srcObject = null;
    };
    if (transfer !== job || !sharing.open) return job.release();
    job.started = true;
    const track = stream.getVideoTracks()[0];
    track.onended = () => { if (transfer === job) stopSharing(); };
    // Stop local capture independently of the TV's own expiry. A partial
    // frame does not prove that the receiver can display a new picture.
    const expectFrame = () => {
      clearTimeout(job.timeout);
      job.timeout = setTimeout(() => {
        if (transfer === job) stopSharing('Screen sharing stopped. No frame confirmed for 5 seconds.');
      }, 5000);
    };
    expectFrame();
    closePhoto.textContent = 'Stop sharing';
    photoStatus.textContent = 'Starting live screen…';
    video.muted = true;
    video.srcObject = stream;
    await video.play();
    const canvas = document.createElement('canvas');
    canvas.width = 960;
    canvas.height = 540;
    const ctx = canvas.getContext('2d', { alpha: false, willReadFrequently: true });
    const rgb = new Uint8Array(960 * 540 * 3);
    const repeat = new Blob([new Uint8Array([0])]);
    let offset = 0;
    while (transfer === job && sharing.open) {
      if (track.readyState !== 'live' || track.muted || !video.videoWidth || !video.videoHeight)
        throw Error('Capture stopped');
      const scale = Math.min(960 / video.videoWidth, 540 / video.videoHeight);
      const w = video.videoWidth * scale, h = video.videoHeight * scale;
      ctx.fillStyle = 'black';
      ctx.fillRect(0, 0, 960, 540);
      ctx.drawImage(video, (960 - w) / 2, (540 - h) / 2, w, h);
      const rgba = ctx.getImageData(0, 0, 960, 540).data;
      // The previous RGB buffer is still the last acknowledged frame:
      // only one frame can be in flight. Compare before overwriting it.
      let same = job.repeatFrame && offset > 0;
      for (let i = 0, j = 0; i < rgba.length; i += 4) {
        if (same && (rgb[j] !== rgba[i] || rgb[j + 1] !== rgba[i + 1] || rgb[j + 2] !== rgba[i + 2]))
          same = false;
        rgb[j++] = rgba[i];
        rgb[j++] = rgba[i + 1];
        rgb[j++] = rgba[i + 2];
      }
      let frame = repeat;
      if (!same) {
        const compressed = new Blob([rgb]).stream().pipeThrough(new CompressionStream('deflate'));
        frame = await new Response(compressed).blob();
      }
      for (let i = 0; i < frame.size; i += job.chunk) {
        if (transfer !== job || !sharing.open) return;
        const block = frame.slice(i, i + job.chunk);
        const reply = await shareRequest(job, 'chunk', block, offset);
        if (transfer !== job) return;
        offset += block.size;
        if (reply.offset !== offset) throw Error('Incomplete screen frame');
      }
      expectFrame();
      photoStatus.textContent = 'Live · No audio · Back on the TV stops sharing.';
      // Backpressure: no queued frames, even on a slow link.
      await new Promise(resolve => setTimeout(resolve, 250));
    }
  } catch {
    if (transfer === job) await stopSharing(job.started ? 'Screen sharing ended.' : 'No screen was shared.');
  }
}

window.addEventListener('offline', () => {
  if (transfer?.screen) stopSharing('Connection lost. Start a new session to share again.');
});

window.addEventListener('pagehide', () => {
  if (transfer?.screen) stopSharing();
});
