/** Choose a browser encoder for a silent canvas stream. */
export function movieFormat(canvas,Recorder=globalThis.MediaRecorder) {
  if (!canvas.captureStream || !Recorder?.isTypeSupported) return null;
  const formats = ['video/webm;codecs=vp8','video/webm','video/mp4'];
  return formats.find(type => Recorder.isTypeSupported(type)) ?? null;
}

// A recorder may deliver only container metadata if no frames made it to
// the encoder. Look for the first WebM Cluster or MP4 media data box.
async function hasMedia(blob) {
  const header = new DataView(await blob.slice(0,65536).arrayBuffer());
  const marker = blob.type.includes('mp4') ? 0x6d646174 : 0x1f43b675;
  for (let i=0;i+4<header.byteLength;i++) {
    if (header.getUint32(i)===marker && blob.size>i+16) return true;
  }
  return false;
}

/** A clip owns its stream until the last data event or cancellation. */
export function startMovie(canvas,mimeType,complete,Recorder=globalThis.MediaRecorder) {
  const stream = canvas.captureStream(30);
  const [track] = stream.getTracks();
  const chunks = [];
  let recorder, closed = false, bytes = 0;
  function close(blob) {
    if (closed) return;
    closed = true;
    for (const track of stream.getTracks()) track.stop();
    complete?.(blob);
  }
  function cancel() {
    complete = null;
    try {
      if (recorder?.state==='recording') recorder.stop();
    } finally { close(); }
  }
  try {
    recorder = new Recorder(stream,{mimeType,videoBitsPerSecond:6500000});
    recorder.ondataavailable = ({data}) => {
      if (!data.size || closed) return;
      chunks.push(data);
      bytes += data.size;
    };
    recorder.onerror = () => close();
    recorder.onstop = async () => {
      if (closed) return;
      const blob = new Blob(chunks,{type:recorder.mimeType || mimeType});
      const valid = await hasMedia(blob).catch(() => false);
      close(valid ? blob : null);
    };
    recorder.start(100);
    return {
      frame:() => track.requestFrame?.(),
      get hasData() { return bytes>1024; },
      stop:() => recorder.stop(), cancel,
    };
  } catch (error) {
    cancel();
    throw error;
  }
}
