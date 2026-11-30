import { Muxer, ArrayBufferTarget } from 'mp4-muxer';

export interface OfflineExportOptions {
  canvas: HTMLCanvasElement;
  fps: number;
  totalFrames: number;
  filename: string;
  onRenderFrame: (frameIndex: number, dt: number) => void;
  onProgress?: (frameIndex: number, totalFrames: number) => void;
}

/**
 * True Offline Frame-Accurate Cinema MP4 Renderer powered by WebCodecs VideoEncoder + mp4-muxer.
 *
 * Unlike MediaRecorder(captureStream), which drops/duplicates frames whenever heavy GPU passes
 * (3D raymarching, GTAO, 4096 shadows) run slower than real-time, this encoder steps the
 * simulation deterministically 1 frame at a time and stamps exact constant-FPS VideoFrames,
 * producing a 100% butter-smooth 30 FPS H.264 MP4!
 */
export async function exportOfflineSmoothMP4(opts: OfflineExportOptions): Promise<void> {
  const { canvas, fps, totalFrames, filename, onRenderFrame, onProgress } = opts;

  if (typeof VideoEncoder === 'undefined' || typeof VideoFrame === 'undefined') {
    throw new Error('WebCodecs VideoEncoder is not supported in this browser.');
  }

  // H.264 requires even width & height
  const width = canvas.width - (canvas.width % 2);
  const height = canvas.height - (canvas.height % 2);

  // Offscreen 2D staging canvas if dimensions need even-pixel crop
  let captureCanvas: HTMLCanvasElement = canvas;
  let captureCtx: CanvasRenderingContext2D | null = null;
  if (width !== canvas.width || height !== canvas.height) {
    captureCanvas = document.createElement('canvas');
    captureCanvas.width = width;
    captureCanvas.height = height;
    captureCtx = captureCanvas.getContext('2d');
  }

  const target = new ArrayBufferTarget();
  const muxer = new Muxer({
    target,
    video: {
      codec: 'avc',
      width,
      height,
    },
    fastStart: 'in-memory',
  });

  let encodeError: Error | null = null;
  const encoder = new VideoEncoder({
    output: (chunk, meta) => {
      muxer.addVideoChunk(chunk, meta);
    },
    error: (err) => {
      encodeError = err instanceof Error ? err : new Error(String(err));
    },
  });

  // Pick best supported H.264 profile (High Profile 4.0 -> Main -> Baseline)
  const codecs = ['avc1.640028', 'avc1.4d0028', 'avc1.420028'];
  let chosenCodec = codecs[0];
  for (const c of codecs) {
    const sup = await VideoEncoder.isConfigSupported({
      codec: c,
      width,
      height,
      bitrate: 16_000_000,
      framerate: fps,
    });
    if (sup.supported) {
      chosenCodec = c;
      break;
    }
  }

  encoder.configure({
    codec: chosenCodec,
    width,
    height,
    bitrate: 16_000_000,
    framerate: fps,
    hardwareAcceleration: 'prefer-hardware',
  });

  const dt = 1 / fps;
  const frameDurationUs = Math.round(1_000_000 / fps);

  for (let i = 0; i < totalFrames; i++) {
    if (encodeError) throw encodeError;

    // 1. Step simulation & render full quality GPU frame
    onRenderFrame(i, dt);
    if (onProgress) onProgress(i + 1, totalFrames);

    // 2. Copy to even-sized canvas if needed
    if (captureCtx) {
      captureCtx.drawImage(canvas, 0, 0, width, height, 0, 0, width, height);
    }

    // 3. Backpressure so encoder queue never overflows
    while (encoder.encodeQueueSize > 4) {
      await new Promise((r) => setTimeout(r, 4));
    }

    // 4. Stamp exact constant-framerate VideoFrame!
    const vf = new VideoFrame(captureCanvas, {
      timestamp: i * frameDurationUs,
      duration: frameDurationUs,
    });
    const keyFrame = i % (fps * 2) === 0;
    encoder.encode(vf, { keyFrame });
    vf.close();

    // Yield briefly so UI progress pill stays responsive
    if (i % 2 === 0) {
      await new Promise((r) => setTimeout(r, 0));
    }
  }

  await encoder.flush();
  encoder.close();
  if (encodeError) throw encodeError;

  muxer.finalize();

  const blob = new Blob([target.buffer], { type: 'video/mp4' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 15_000);
}
