import { ShieldCheck } from 'lucide-react';
import { VOICE_RULES_BANNER_TEXT } from '../constants/options';

export function VoiceNoticeBanner({ compact = false }) {
  return (
    <div
      role="note"
      className={`app-card flex items-start gap-3 border-l-4 border-l-[var(--accent)] text-[var(--text)] ${
        compact ? 'p-3 text-xs' : 'p-4 text-sm'
      }`}
    >
      <ShieldCheck size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-[var(--accent)]" />
      <div>
        <p className="font-semibold">{VOICE_RULES_BANNER_TEXT}</p>
        {!compact && (
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            No speech-to-text, transcription, or topic inference is performed on your audio. Slides are written
            from your topic and research sources.
          </p>
        )}
      </div>
    </div>
  );
}
