import { AudioWaveform, CheckCircle2, Info, Pause, Play, Volume2, VolumeX, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

export function BrandLogo({ subtitle = '' }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--radius-control)] bg-[var(--accent)] text-[var(--surface)]">
        <AudioWaveform size={18} strokeWidth={1.75} />
      </div>
      <div className="min-w-0">
        <span className="block truncate text-base font-semibold text-[var(--text)]">
          VoicePresenter AI
        </span>
        {subtitle && (
          <span className="block truncate text-xs text-[var(--text-muted)]">{subtitle}</span>
        )}
      </div>
    </div>
  );
}

export function StudioToast({ tone = 'success', message, onDismiss }) {
  if (!message) return null;

  const toneBorder = {
    success: 'border-l-[var(--success)]',
    warning: 'border-l-[var(--warning)]',
    info: 'border-l-[var(--accent)]',
    error: 'border-l-[var(--error)]',
  };

  const toneIcon = {
    success: 'text-[var(--success)]',
    warning: 'text-[var(--warning)]',
    info: 'text-[var(--accent)]',
    error: 'text-[var(--error)]',
  };

  return (
    <div
      role="status"
      aria-live="polite"
      className={`app-card flex items-center justify-between gap-3 border-l-4 px-4 py-3 text-sm text-[var(--text)] ${
        toneBorder[tone] || toneBorder.success
      }`}
    >
      <div className="flex items-center gap-2.5">
        {tone === 'info' ? (
          <Info size={18} strokeWidth={1.75} className={toneIcon[tone]} />
        ) : (
          <CheckCircle2 size={18} strokeWidth={1.75} className={toneIcon[tone] || toneIcon.success} />
        )}
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notice"
          className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--text)]"
        >
          <X size={16} strokeWidth={1.75} />
        </button>
      )}
    </div>
  );
}

const WAVE_HEIGHTS = [38, 62, 48, 86, 70, 95, 58, 78, 42, 88, 66, 92, 52, 74, 46, 84, 60, 44, 72, 50];

function formatClock(sec) {
  if (!Number.isFinite(sec) || sec < 0) return '0:00';
  const total = Math.floor(sec);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export function StudioAudioPlayer({ src, label = 'Audio Track', autoPlay = false }) {
  return <StudioAudioPlayerInner key={src} src={src} label={label} autoPlay={autoPlay} />;
}

function StudioAudioPlayerInner({ src, label, autoPlay }) {
  const audioRef = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    const el = audioRef.current;
    if (!autoPlay || !el || !src) return undefined;
    el.volume = 1;
    el.muted = false;
    el.play().catch(() => {
      // Browser may require direct interaction on the play button.
    });
    return undefined;
  }, [autoPlay, src]);

  const togglePlay = async () => {
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause();
      setPlaying(false);
    } else {
      try {
        el.muted = muted;
        if (!muted && el.volume === 0) el.volume = 1;
        await el.play();
        setPlaying(true);
      } catch {
        setPlaying(false);
      }
    }
  };

  const toggleMute = () => {
    const el = audioRef.current;
    const next = !muted;
    setMuted(next);
    if (el) {
      el.muted = next;
    }
  };

  const handleSeek = (e) => {
    const el = audioRef.current;
    if (!el || !duration) return;
    const val = Number(e.target.value);
    el.currentTime = val;
    setCurrentTime(val);
  };

  const progress = duration > 0 ? Math.min(100, (currentTime / duration) * 100) : 0;

  return (
    <div className="app-card p-3.5">
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime || 0)}
        onEnded={() => {
          setPlaying(false);
          setCurrentTime(0);
        }}
        onPause={() => setPlaying(false)}
        onPlay={() => setPlaying(true)}
      />

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={togglePlay}
          aria-label={playing ? `Pause ${label}` : `Play ${label}`}
          className="btn-primary h-9 w-9 shrink-0 !p-0"
        >
          {playing ? <Pause size={16} strokeWidth={1.75} /> : <Play size={16} strokeWidth={1.75} />}
        </button>

        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex h-6 items-end gap-1" aria-hidden="true">
            {WAVE_HEIGHTS.map((height, idx) => {
              const threshold = ((idx + 1) / WAVE_HEIGHTS.length) * 100;
              const isFilled = progress >= threshold;
              return (
                <span
                  key={idx}
                  className={`wave-bar flex-1 ${isFilled || playing ? 'opacity-100' : 'opacity-30'}`}
                  style={{
                    height: `${height}%`,
                    animationDelay: `${(idx % 5) * 0.14}s`,
                  }}
                />
              );
            })}
          </div>

          <div className="flex items-center gap-2">
            <div className="relative h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--surface-muted)]">
              <div
                className="h-full bg-[var(--accent)]"
                style={{ width: `${progress}%` }}
              />
              <input
                type="range"
                aria-label={`Seek ${label}`}
                min={0}
                max={duration || 1}
                step={0.1}
                value={currentTime}
                onChange={handleSeek}
                className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
              />
            </div>
            <span className="shrink-0 text-xs tabular-nums text-[var(--text-muted)]">
              {formatClock(currentTime)} / {formatClock(duration)}
            </span>
            <button
              type="button"
              onClick={toggleMute}
              aria-label={muted ? `Unmute ${label}` : `Mute ${label}`}
              className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--text)]"
            >
              {muted ? <VolumeX size={16} strokeWidth={1.75} /> : <Volume2 size={16} strokeWidth={1.75} />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function FadeUpSection({ children, className = '', id }) {
  return (
    <section id={id} className={className}>
      {children}
    </section>
  );
}
