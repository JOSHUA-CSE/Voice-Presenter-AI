export const MAX_RECORDING_SECONDS = 11.8;
export const DISPLAY_MAX_SECONDS = 12;
export const MIN_RECORDING_SECONDS = 1.5;

export const GUIDED_VOICE_PROMPTS = [
  {
    id: 'presenter-intro',
    label: 'Presenter Intro (~11–12s)',
    text: 'Hello everyone! Today we are exploring how intelligent systems transform complex ideas into clear, engaging visual stories. Together, we will discover practical insights and natural voice narration designed for every listener.',
  },
  {
    id: 'tech-explainer',
    label: 'Technical Tone (~11–12s)',
    text: 'Modern cloud architectures combine fast parallel processing with strong privacy controls across every stage. By keeping sensitive data secure, every user consistently receives reliable, accurate results throughout their entire presentation.',
  },
  {
    id: 'warm-story',
    label: 'Conversational Tone (~11–12s)',
    text: 'Welcome back everyone, and thank you for joining me today. Over the next few moments, let us walk step by step through the key highlights, real-world examples, and practical takeaways together.',
  },
];

function writeAscii(view, offset, str) {
  for (let i = 0; i < str.length; i += 1) {
    view.setUint8(offset + i, str.charCodeAt(i));
  }
}

function encodeMono16BitWav(samples, sampleRate) {
  const byteLength = samples.length * 2;
  const buffer = new ArrayBuffer(44 + byteLength);
  const view = new DataView(buffer);

  writeAscii(view, 0, 'RIFF');
  view.setUint32(4, 36 + byteLength, true);
  writeAscii(view, 8, 'WAVE');
  writeAscii(view, 12, 'fmt ');
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeAscii(view, 36, 'data');
  view.setUint32(40, byteLength, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    offset += 2;
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

/**
 * Convert a browser-recorded MediaRecorder Blob into a clean 24 kHz mono 16-bit PCM WAV
 * capped strictly under 12 seconds (MAX_RECORDING_SECONDS) for F5-TTS compatibility.
 */
export async function convertBlobToCappedWavFile(recordedBlob, maxSeconds = MAX_RECORDING_SECONDS) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) {
    return {
      file: new File([recordedBlob], 'recorded_voice.webm', {
        type: recordedBlob.type || 'audio/webm',
      }),
      durationSeconds: null,
    };
  }

  const audioCtx = new AudioCtx();
  try {
    const arrayBuffer = await recordedBlob.arrayBuffer();
    const decoded = await audioCtx.decodeAudioData(arrayBuffer);
    const targetSampleRate = 24000;
    const cappedDuration = Math.min(decoded.duration, maxSeconds);
    const targetFrames = Math.max(1, Math.floor(cappedDuration * targetSampleRate));

    const offline = new OfflineAudioContext(1, targetFrames, targetSampleRate);
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start(0, 0, cappedDuration);

    const rendered = await offline.startRendering();
    const monoData = rendered.getChannelData(0);
    const wavBlob = encodeMono16BitWav(monoData, targetSampleRate);

    return {
      file: new File([wavBlob], 'recorded_voice.wav', { type: 'audio/wav' }),
      durationSeconds: Number(cappedDuration.toFixed(1)),
    };
  } finally {
    await audioCtx.close().catch(() => {});
  }
}
