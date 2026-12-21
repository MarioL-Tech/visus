'use strict';

const sharing = $('#sharing');
const fileInput = $('#photo-file');
const selectPhoto = $('#photo-select');
const photoStatus = $('#photo-status');
const closePhoto = $('#photo-close');
let transfer = null;
let stopping = null;

async function displayPixels(file) {
  if (!['image/jpeg', 'image/png'].includes(file.type) || file.size > 20 * 1024 * 1024)
    throw Error('Choose a JPEG or PNG up to 20 MiB.');
  let bitmap;
  try {
    bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 1920 / bitmap.width, 1080 / bitmap.height);
    const canvas = document.createElement('canvas');
    const width = canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    const height = canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d', { alpha: false });
    ctx.drawImage(bitmap, 0, 0, width, height);
    const rgba = ctx.getImageData(0, 0, width, height).data;
    const pixels = new Uint8Array(width * height * 3);
    for (let i = 0, j = 0; i < rgba.length; i += 4) {
      pixels[j++] = rgba[i];
      pixels[j++] = rgba[i + 1];
      pixels[j++] = rgba[i + 2];
    }
    return { width, height, pixels };
  } catch {
    throw Error('This browser could not read the photo. Try a smaller JPEG.');
  } finally {
    bitmap?.close();
  }
}

async function shareRequest(job, operation, data, offset) {
  const binary = operation === 'chunk';
  const headers = { Authorization: 'Bearer ' + job.token,
    'Content-Type': binary ? 'application/octet-stream' : 'application/json' };
  if (binary) {
    headers[job.video ? 'X-Visus-Video' : 'X-Visus-Photo'] = job.id;
    headers['X-Visus-Offset'] = String(offset);
  }
  const controller = new AbortController();
  // Let an outstanding offer finish so cancellation can name its session.
  if (operation !== 'cancel' && operation !== 'offer') job.controller = controller;
  const timer = setTimeout(() => controller.abort(), binary && job.video ? 50000 : 9000);
  try {
    const response = await fetch((job.video ? '/api/v1/video/' : '/api/v1/photo/') + operation, {
      method: 'POST', headers, body: binary ? data : JSON.stringify(data),
      signal: controller.signal, mode: 'same-origin', credentials: 'omit',
      cache: 'no-store', redirect: 'error'
    });
    if (response.status === 401 && token === job.token) forget();
    if (response.status === 409) throw Error('Open Apps → Receive ' + (job.video ? 'video' : 'photo') + ' on the TV and try again.');
    if (response.status === 400 && job.video) throw Error('Use a fast-start MP4 up to 2 GiB.');
    if (response.status === 410 && operation === 'cancel') return {};
    if (response.status === 410 && operation === 'status' && job.sent) return { phase: 'closed' };
    if (response.status === 410) throw Error('The TV closed the sharing session.');
    if (!response.ok) throw Error('Sharing unavailable. Check the TV.');
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

// Keep cancellation separate from the upload so late replies cannot restart it.
async function stopSharing(errorMessage = '') {
  const job = stopping || transfer;
  if (job?.pending) return;
  transfer = null;
  job?.controller?.abort();
  if (job?.id) {
    stopping = job;
    job.pending = true;
    selectPhoto.disabled = closePhoto.disabled = true;
    photoStatus.textContent = 'Stopping on the TV…';
    try {
      await shareRequest(job, 'cancel', { id: job.id });
    } catch {
      if (stopping !== job || !sharing.open) return;
      job.pending = false;
      photoStatus.textContent = 'Stop unconfirmed. Media may still be visible. Press Back on the TV or retry here.';
      selectPhoto.textContent = 'Retry stop';
      closePhoto.textContent = 'Close dialog';
      selectPhoto.disabled = closePhoto.disabled = false;
      return;
    }
    if (stopping !== job || !sharing.open) return;
    stopping = null;
  }
  if (!errorMessage) return sharing.close();
  photoStatus.textContent = errorMessage;
  selectPhoto.disabled = closePhoto.disabled = false;
}

const photoInstructions = $('#share-instructions').textContent;
function openSharing(video) {
  sharing.dataset.kind = video ? 'video' : 'photo';
  $('#photo-title').textContent = video ? 'Send a video' : 'Send a photo';
  $('#share-instructions').textContent = video
    ? 'Open Apps → Receive video on TV. Choose a fast-start MP4 up to 2 GiB. Approve on the TV with the G20S or F12.'
    : photoInstructions;
  fileInput.accept = video ? 'video/mp4' : 'image/jpeg,image/png';
  photoStatus.textContent = video
    ? 'The file includes embedded metadata. Keep this page awake. Limit 2 hours.'
    : 'Only display pixels are sent, not your original file.';
  selectPhoto.disabled = closePhoto.disabled = false;
  selectPhoto.textContent = video ? 'Choose video' : 'Choose photo';
  closePhoto.textContent = 'Cancel';
  sharing.showModal();
}
$('#send-photo').onclick = () => openSharing(false);
$('#send-video').onclick = () => openSharing(true);
closePhoto.onclick = () => stopping ? sharing.close() : stopSharing();
sharing.oncancel = event => {
  event.preventDefault();
  if (!closePhoto.disabled) closePhoto.click();
};
sharing.onclose = () => {
  if (sharing.open) return;
  // Pairing can be revoked while the dialog is open.
  transfer?.controller?.abort();
  transfer = stopping = null;
};
selectPhoto.onclick = () => stopping ? stopSharing() : fileInput.click();
fileInput.onchange = async () => {
  const file = fileInput.files[0];
  fileInput.value = '';
  if (!file || !sharing.open || !token || transfer || stopping) return;
  const video = sharing.dataset.kind === 'video';
  const job = transfer = { token, video };
  selectPhoto.disabled = true;
  try {
    let offer, size, slice;
    if (video) {
      if (file.type !== 'video/mp4' || file.size < 32 || file.size > 2 * 1024 ** 3)
        throw Error('Choose an MP4 up to 2 GiB.');
      size = file.size;
      offer = { bytes: size };
      slice = (start, end) => file.slice(start, end);
    } else {
      photoStatus.textContent = 'Preparing photo…';
      const { width, height, pixels } = await displayPixels(file);
      if (transfer !== job) return;
      size = pixels.length;
      offer = { width, height };
      slice = (start, end) => pixels.subarray(start, end);
    }
    const { id, chunk } = await shareRequest(job, 'offer', offer);
    if (transfer !== job) {
      shareRequest(job, 'cancel', { id }).catch(() => {});
      return;
    }
    job.id = id;
    photoStatus.textContent = 'Waiting for TV approval. Tap OK on the G20S, then follow the TV prompt. Or press F12 on the TV keyboard.';
    while (transfer === job) {
      await new Promise(resolve => setTimeout(resolve, 750));
      if (transfer !== job) return;
      const { phase } = await shareRequest(job, 'status', { id });
      if (phase === 'receiving') break;
      if (phase !== 'offered') throw Error('Unexpected receiver state.');
    }
    for (let i = 0; i < size; i += chunk) {
      if (transfer !== job) return;
      photoStatus.textContent = (video ? 'Streaming · Keep this page awake · ' : 'Sending · ') + Math.floor(i * 100 / size) + '%';
      const reply = await shareRequest(job, 'chunk', slice(i, i + chunk), i);
      if (reply.offset !== Math.min(i + chunk, size)) throw Error('Incomplete transfer.');
    }
    if (transfer !== job) return;
    if (video) {
      photoStatus.textContent = 'Video sent. Check playback on TV. OK pauses and Back stops.';
      closePhoto.textContent = 'Stop video';
      job.sent = true;
      // Only poll while this dialog owns the clip. Never retry a chunk.
      while (transfer === job) {
        await new Promise(resolve => setTimeout(resolve, 3000));
        if (transfer !== job) return;
        const reply = await shareRequest(job, 'status', { id });
        if (transfer !== job) return;
        if (reply.phase === 'closed') {
          transfer = null;
          photoStatus.textContent = 'TV session ended. If playback did not start, check the MP4 format.';
          closePhoto.textContent = 'Close';
          return;
        }
      }
      return;
    }
    photoStatus.textContent = 'Sent. The TV closes the photo after five minutes or when you press Back.';
    closePhoto.textContent = 'Stop showing';
  } catch (error) {
    if (transfer !== job) return;
    await stopSharing(error.name === 'Error' ? error.message : 'Connection interrupted. Try again.');
  }
};
