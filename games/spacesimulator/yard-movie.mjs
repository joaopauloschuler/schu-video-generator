/** Choose a browser encoder for a silent canvas stream. */
export function movieFormat(canvas,Recorder=globalThis.MediaRecorder) {
  if (!canvas.captureStream || !Recorder?.isTypeSupported) return null;
  const formats = ['video/webm;codecs=vp8','video/webm','video/mp4'];
  return formats.find(type => Recorder.isTypeSupported(type)) ?? null;
}

/** A clip owns its stream until the last data event or cancellation. */
export function startMovie(canvas,mimeType,complete,Recorder=globalThis.MediaRecorder) {
  const stream = canvas.captureStream(30);
  const chunks = [];
  let recorder, closed = false;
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
    recorder.ondataavailable = ({data}) => { if (data.size && !closed) chunks.push(data); };
    recorder.onerror = () => close();
    recorder.onstop = () => close(chunks.length ? new Blob(chunks,{type:recorder.mimeType || mimeType}) : null);
    recorder.start();
    return {stop:() => recorder.stop(),cancel};
  } catch (error) {
    cancel();
    throw error;
  }
}
