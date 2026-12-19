'use strict';

const sharing = $('#sharing');
const fileInput = $('#photo-file');
const selectPhoto = $('#photo-select');
const photoStatus = $('#photo-status');
let transfer = null;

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

async function photoRequest(job, operation, data, offset) {
  const binary = operation === 'chunk';
  const headers = { Authorization: 'Bearer ' + job.token,
    'Content-Type': binary ? 'application/octet-stream' : 'application/json' };
  if (binary) {
    headers['X-Visus-Photo'] = job.id;
    headers['X-Visus-Offset'] = String(offset);
  }
  const controller = new AbortController();
  // Let an outstanding offer finish so cancellation can name its session.
  if (operation !== 'cancel' && operation !== 'offer') job.controller = controller;
  const timer = setTimeout(() => controller.abort(), 9000);
  try {
    const response = await fetch('/api/v1/photo/' + operation, {
      method: 'POST', headers, body: binary ? data : JSON.stringify(data),
      signal: controller.signal, mode: 'same-origin', credentials: 'omit',
      cache: 'no-store', redirect: 'error'
    });
    if (response.status === 401 && token === job.token) forget();
    if (response.status === 409) throw Error('Open Apps → Receive photo on the TV and try again.');
    if (response.status === 410) throw Error('The TV closed the photo session.');
    if (!response.ok) throw Error('Photo sharing unavailable. Check the TV.');
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

function stopPhoto() {
  const job = transfer;
  transfer = null;
  job?.controller?.abort();
  if (job?.id) photoRequest(job, 'cancel', { id: job.id }).catch(() => {});
}

$('#send-photo').onclick = () => {
  photoStatus.textContent = 'Only display pixels are sent, not your original file.';
  selectPhoto.disabled = false;
  $('#photo-close').textContent = 'Cancel';
  sharing.showModal();
};
$('#photo-close').onclick = () => sharing.close();
sharing.onclose = stopPhoto;
selectPhoto.onclick = () => fileInput.click();
fileInput.onchange = async () => {
  const file = fileInput.files[0];
  fileInput.value = '';
  if (!file || !sharing.open || !token || transfer) return;
  const job = transfer = { token };
  selectPhoto.disabled = true;
  try {
    photoStatus.textContent = 'Preparing photo…';
    const { width, height, pixels } = await displayPixels(file);
    if (transfer !== job) return;
    const { id, chunk } = await photoRequest(job, 'offer', { width, height });
    if (transfer !== job) {
      photoRequest(job, 'cancel', { id }).catch(() => {});
      return;
    }
    job.id = id;
    photoStatus.textContent = 'Waiting for F12 on the TV keyboard…';
    while (transfer === job) {
      await new Promise(resolve => setTimeout(resolve, 750));
      if (transfer !== job) return;
      const { phase } = await photoRequest(job, 'status', { id });
      if (phase === 'receiving') break;
      if (phase !== 'offered') throw Error('Unexpected receiver state.');
    }
    for (let i = 0; i < pixels.length; i += chunk) {
      if (transfer !== job) return;
      photoStatus.textContent = 'Sending · ' + Math.floor(i * 100 / pixels.length) + '%';
      const reply = await photoRequest(job, 'chunk', pixels.subarray(i, i + chunk), i);
      if (reply.offset !== Math.min(i + chunk, pixels.length)) throw Error('Incomplete transfer.');
    }
    if (transfer !== job) return;
    photoStatus.textContent = 'Sent. The TV closes the photo after five minutes or when you press Back.';
    $('#photo-close').textContent = 'Stop showing';
  } catch (error) {
    if (transfer !== job) return;
    stopPhoto();
    photoStatus.textContent = error.name === 'Error' ? error.message : 'Connection interrupted. Try again.';
    selectPhoto.disabled = false;
  }
};
