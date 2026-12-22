'use strict';

const sharing = $('#sharing');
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
  const kind = job.screen ? 'screen' : job.video ? 'video' : 'photo';
  const binary = operation === 'chunk';
  const headers = { Authorization: 'Bearer ' + job.token,
    'Content-Type': binary ? 'application/octet-stream' : 'application/json' };
  if (binary) {
    headers[job.screen ? 'X-Visus-Screen' : job.video ? 'X-Visus-Video' : 'X-Visus-Photo'] = job.id;
    headers['X-Visus-Offset'] = String(offset);
  }
  const controller = new AbortController();
  // Let an outstanding offer finish so cancellation can name its session.
  if (operation !== 'cancel' && operation !== 'offer') job.controller = controller;
  const timer = setTimeout(() => controller.abort(), binary && job.video ? 50000 : 9000);
  try {
    const response = await fetch('/api/v1/' + kind + '/' + operation, {
      method: 'POST', headers, body: binary ? data : JSON.stringify(data),
      signal: controller.signal, mode: 'same-origin', credentials: 'omit',
      cache: 'no-store', redirect: 'error'
    });
    if (response.status === 401 && token === job.token) forget();
    if (response.status === 409) throw Error('Open Apps → Receive ' + kind + ' on the TV and try again.');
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
  job?.release?.();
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
      photoStatus.textContent = job.screen && job.started
        ? 'Capture stopped on this PC. The TV may still show the last frame. Press Back on the TV or retry here.'
        : 'Stop unconfirmed. Media may still be visible. Press Back on the TV or retry here.';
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
  if (job?.screen) {
    selectPhoto.disabled = true;
    closePhoto.textContent = 'Close';
  }
}

const photoInstructions = $('#share-instructions').textContent;
let reviewedFile = null;
const desktopFile = $('#desktop-file');
const desktopStatus = $('#desktop-status');
const desktopHint = desktopStatus.textContent;

// Match the receiver's progressive MP4 prefix check, not a codec guarantee.
async function fastStart(file) {
  const view = new DataView(await file.slice(0, 96 * 1024).arrayBuffer());
  for (let pos = 0; pos + 8 <= view.byteLength;) {
    const length = view.getUint32(pos);
    const kind = String.fromCharCode(...new Uint8Array(view.buffer, pos + 4, 4));
    if (length < 8 || pos + length > file.size) return false;
    if (!pos) {
      if (kind !== 'ftyp' || length < 16) return false;
    } else if (kind === 'moov') return length > 8;
    else if (!['free', 'skip', 'wide'].includes(kind)) return false;
    pos += length;
  }
  return false;
}

async function checkVideo(file) {
  if (file.type !== 'video/mp4' || file.size < 32 || file.size > 2 * 1024 ** 3)
    return 'Choose an MP4 up to 2 GiB.';
  try {
    if (!await fastStart(file))
      return 'Visus needs the video index near the beginning. Export a fast-start MP4 copy or choose another video.';
  } catch {
    return 'Could not read the video. Download it to this device and try again.';
  }
  return '';
}

async function review(files) {
  const owner = token, session = inputSession;
  if (!owner || document.querySelector('dialog[open]') || desktopFile.disabled || transfer || stopping) return;
  const file = files[0];
  if (files.length !== 1) {
    desktopStatus.textContent = 'Choose one file at a time.';
    return;
  }
  desktopFile.disabled = true;
  const video = file.type === 'video/mp4';
  try {
    if (video) {
      const problem = await checkVideo(file);
      if (session !== inputSession || owner !== token) return;
      if (problem) {
        desktopStatus.textContent = problem;
        return;
      }
    } else if (!['image/jpeg', 'image/png'].includes(file.type) || !file.size || file.size > 20 * 1024 ** 2) {
      desktopStatus.textContent = 'Choose a JPEG or PNG up to 20 MiB, or a fast-start MP4 up to 2 GiB.';
      return;
    }
    if (owner !== token || document.querySelector('dialog[open]') || transfer || stopping) return;
    desktopStatus.textContent = desktopHint;
    openSharing(video);
    reviewedFile = { file, owner };
    photoStatus.textContent = file.name + ' · ' + (file.size / 1048576).toFixed(2) + ' MiB. ' + photoStatus.textContent;
    selectPhoto.textContent = video ? 'Send video' : 'Send photo';
    closePhoto.focus();
  } catch {
    if (session === inputSession && owner === token)
      desktopStatus.textContent = 'Could not read the file. Choose a local file and try again.';
  } finally {
    desktopFile.disabled = false;
  }
}
desktopFile.onclick = () => chooseFile('#desktop-picker', review);
for (const name of ['dragover', 'drop']) {
  window.addEventListener(name, event => {
    if (!event.dataTransfer.types.includes('Files')) return;
    event.preventDefault(); // Dropping elsewhere must not navigate away from an active transfer.
    if (name === 'drop' && desktopFile.contains(event.target) && desktopFile.offsetWidth)
      review(event.dataTransfer.files);
  });
}
function openSharing(video) {
  reviewedFile = null;
  sharing.dataset.kind = video ? 'video' : 'photo';
  $('#photo-title').textContent = video ? 'Send a video' : 'Send a photo';
  $('#share-instructions').textContent = video
    ? 'Open Apps → Receive video on TV. Choose a fast-start MP4 up to 2 GiB. Approve on the TV with the G20S or F12.'
    : photoInstructions;
  $('#photo-file').accept = video ? 'video/mp4' : 'image/jpeg,image/png';
  photoStatus.textContent = video
    ? 'The file includes embedded metadata. Keep this page awake. Limit 2 hours.'
    : 'Only display pixels are sent, not your original file.';
  selectPhoto.disabled = closePhoto.disabled = false;
  selectPhoto.textContent = video ? 'Choose video' : 'Choose photo';
  closePhoto.textContent = 'Cancel';
  cancelGestures();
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
  if (pendingPicker?.input.id === 'photo-file') pendingPicker = null;
  reviewedFile = null;
  photoStatus.textContent = '';
  // Pairing can be revoked while the dialog is open.
  transfer?.release?.();
  transfer?.controller?.abort();
  transfer = stopping = null;
};
selectPhoto.onclick = () => {
  if (stopping) return stopSharing();
  if (sharing.dataset.kind === 'screen') return transfer?.choose?.();
  if (!reviewedFile) return chooseFile('#photo-file', files => sendFile(files[0]));
  const { file, owner } = reviewedFile;
  reviewedFile = null;
  if (owner !== token) return sharing.close();
  selectPhoto.textContent = sharing.dataset.kind === 'video' ? 'Choose video' : 'Choose photo';
  sendFile(file, true);
};
function chooseFile(selector, selected) {
  // A native picker may finish after the dialog closed or another
  // selection began. Give each click its own event target.
  const previous = $(selector), input = previous.cloneNode();
  previous.replaceWith(input);
  pendingPicker = { input, owner: token };
  input.oncancel = event => {
    event.stopPropagation(); // Cancel the picker, not the surrounding dialog.
    if (pendingPicker?.input === input) pendingPicker = null;
  };
  input.onchange = () => {
    const files = Array.from(input.files);
    input.value = '';
    if (pendingPicker?.input !== input) return;
    const owner = pendingPicker.owner;
    pendingPicker = null;
    if (owner && owner === token && files.length) selected(files);
  };
  input.click();
}
async function sendFile(file, reviewed = false) {
  if (!file || !sharing.open || !token || transfer || stopping) return;
  const video = sharing.dataset.kind === 'video';
  const job = transfer = { token, video };
  selectPhoto.disabled = true;
  try {
    let offer, size, slice;
    if (video) {
      if (!reviewed) {
        photoStatus.textContent = 'Checking video on this device…';
        const problem = await checkVideo(file);
        if (transfer !== job || !sharing.open || token !== job.token) return;
        if (problem) throw Error(problem);
      }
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
    return watchSentFile(job);
  } catch (error) {
    if (transfer !== job) return;
    await stopSharing(error.name === 'Error' ? error.message : 'Connection interrupted. Try again.');
  }
}

// Keep only the session, not the file or pixel buffer. Never resend data.
async function watchSentFile(job) {
  job.sent = true;
  const sent = job.video ? 'Video sent. Check playback on TV. OK pauses and Back stops.'
    : 'Sent. The TV closes the photo after five minutes or when you press Back.';
  photoStatus.textContent = sent;
  closePhoto.textContent = job.video ? 'Stop video' : 'Stop showing';
  while (transfer === job && sharing.open) {
    await new Promise(resolve => setTimeout(resolve, 3000));
    if (transfer !== job || !sharing.open) return;
    try {
      const { phase } = await shareRequest(job, 'status', { id: job.id });
      if (transfer !== job || !sharing.open) return;
      if (phase === 'closed') {
        transfer = null;
        photoStatus.textContent = job.video
          ? 'TV session ended. If playback did not start, check the MP4 format.'
          : 'Photo session ended on the TV.';
        closePhoto.textContent = 'Close';
        return;
      }
      if (!job.video && phase === 'showing') photoStatus.textContent = sent;
    } catch (error) {
      if (transfer !== job || !sharing.open) return;
      if (job.video) return stopSharing(error.name === 'Error' ? error.message : 'Connection interrupted. Try again.');
      // A missed check is not a request to dismiss a displayed photo.
      photoStatus.textContent = 'TV status unavailable. The photo may still be visible. Press Back on the TV to dismiss it.';
    }
  }
}
