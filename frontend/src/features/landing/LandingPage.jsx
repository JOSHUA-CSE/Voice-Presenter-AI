import { Volume2, VolumeX } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { PublicNavbar } from '../../components/PublicNavbar';

const HOW_IT_WORKS_STEPS = [
  {
    number: '1',
    title: 'Enter topic',
    description:
      'Type your presentation topic, target audience, style, and duration.',
  },
  {
    number: '2',
    title: 'Upload or record voice',
    description:
      'Record up to 12 seconds in your browser or upload a short clip with its matching transcript.',
  },
  {
    number: '3',
    title: 'Review content',
    description:
      'Edit the AI-written slide bullets, narration scripts, and order before approving.',
  },
  {
    number: '4',
    title: 'Download video',
    description:
      'Generate cloned English narration per slide and download the finished 720p MP4 video.',
  },
];

const FEATURE_CARDS = [
  {
    title: 'Topic research & AI slides',
    description:
      'Researches your typed topic and writes structured slides with speaker narration and source links.',
  },
  {
    title: '12-second voice cloning',
    description:
      'Uses an authorized voice clip up to 12 seconds with Hugging Face F5-TTS to match your voice.',
  },
  {
    title: 'Slide & script editing',
    description:
      'Lets you update titles, bullet points, and narration text on every slide before rendering.',
  },
  {
    title: '720p MP4 export',
    description:
      'Combines slides and slide-by-slide voice narration into one synchronized 1280×720 MP4 file.',
  },
];

export function LandingPage() {
  const heroVideoRef = useRef(null);
  const [heroMuted, setHeroMuted] = useState(true);
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(() =>
    typeof window !== 'undefined' && window.matchMedia
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false,
  );

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return undefined;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const handler = (evt) => setPrefersReducedMotion(evt.matches);
    mq.addEventListener?.('change', handler);
    return () => mq.removeEventListener?.('change', handler);
  }, []);

  const toggleHeroAudio = () => {
    const nextMuted = !heroMuted;
    setHeroMuted(nextMuted);
    const vid = heroVideoRef.current;
    if (vid) {
      vid.muted = nextMuted;
      if (!nextMuted) {
        vid.volume = 1;
        vid.play().catch(() => {});
      }
    }
  };

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <PublicNavbar />

      <main>
        {/* Hero: simple two-column text + video layout */}
        <section className="mx-auto max-w-[1100px] px-4 py-16 sm:px-6">
          <div className="grid items-center gap-10 lg:grid-cols-12">
            <div className="lg:col-span-6">
              <h1 className="text-4xl font-semibold leading-tight text-[var(--text)] sm:text-[42px]">
                Turn any topic into a narrated video in your own voice
              </h1>

              <p className="mt-4 text-base text-[var(--text-muted)]">
                Enter a topic, record a short voice sample, review the AI-written slides, and download a
                finished MP4 presentation.
              </p>

              <div className="mt-6 flex flex-wrap items-center gap-3">
                <Link to="/register" className="btn-primary px-5 py-2.5 text-sm">
                  Get started
                </Link>
                <Link to="/login" className="btn-secondary px-5 py-2.5 text-sm">
                  Log in
                </Link>
              </div>

              <p className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[var(--text-muted)]">
                <span>English only for now</span>
                <span aria-hidden="true">·</span>
                <span>Voice sample up to 12 seconds</span>
                <span aria-hidden="true">·</span>
                <span>Exports 720p MP4</span>
              </p>
            </div>

            <div className="lg:col-span-6">
              <div className="app-card overflow-hidden p-2">
                <div className="relative overflow-hidden rounded-[var(--radius-control)] bg-[var(--surface-muted)]">
                  {prefersReducedMotion ? (
                    <img
                      src="/assets/hero-poster.jpg"
                      alt="Creator working at a desk with VoicePresenter AI slides and voice tools"
                      className="aspect-video w-full object-cover"
                    />
                  ) : (
                    <video
                      ref={heroVideoRef}
                      autoPlay
                      muted={heroMuted}
                      loop
                      playsInline
                      preload="metadata"
                      poster="/assets/hero-poster.jpg"
                      aria-label="Preview of creating an AI slide presentation and voice clone"
                      className="aspect-video w-full object-cover"
                    >
                      <source src="/assets/hero-video.webm" type="video/webm" />
                      <source src="/assets/hero-video.mp4" type="video/mp4" />
                    </video>
                  )}
                </div>

                {!prefersReducedMotion && (
                  <div className="mt-2 flex items-center justify-between px-1 pb-0.5 text-xs text-[var(--text-muted)]">
                    <span>Demo preview</span>
                    <button
                      type="button"
                      onClick={toggleHeroAudio}
                      aria-label={heroMuted ? 'Unmute hero video sound' : 'Mute hero video sound'}
                      className="btn-secondary px-3 py-1 text-xs"
                    >
                      {heroMuted ? (
                        <>
                          <VolumeX size={14} strokeWidth={1.75} />
                          <span>Unmute</span>
                        </>
                      ) : (
                        <>
                          <Volume2 size={14} strokeWidth={1.75} />
                          <span>Mute</span>
                        </>
                      )}
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* How it works: 4 numbered steps */}
        <section id="how-it-works" className="border-t border-[var(--border)] bg-[var(--surface)] py-16">
          <div className="mx-auto max-w-[1100px] px-4 sm:px-6">
            <h2 className="text-[28px] font-semibold text-[var(--text)]">How it works</h2>
            <p className="mt-2 text-base text-[var(--text-muted)]">
              Four straightforward steps from a topic idea to a downloadable MP4 video.
            </p>

            <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {HOW_IT_WORKS_STEPS.map((item) => (
                <div
                  key={item.number}
                  className="rounded-[var(--radius-card)] border border-[var(--border)] bg-[var(--bg)] p-5"
                >
                  <span className="inline-block text-sm font-semibold text-[var(--accent)]">
                    Step {item.number}
                  </span>
                  <h3 className="mt-2 text-base font-semibold text-[var(--text)]">{item.title}</h3>
                  <p className="mt-1.5 text-sm text-[var(--text-muted)]">{item.description}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* What you can do: 4 plain feature cards */}
        <section id="features" className="border-t border-[var(--border)] py-16">
          <div className="mx-auto max-w-[1100px] px-4 sm:px-6">
            <h2 className="text-[28px] font-semibold text-[var(--text)]">What you can do</h2>
            <p className="mt-2 text-base text-[var(--text-muted)]">
              Built with React, Django, MySQL, and F5-TTS voice cloning for English presentations.
            </p>

            <div className="mt-8 grid gap-5 sm:grid-cols-2">
              {FEATURE_CARDS.map((card) => (
                <article key={card.title} className="app-card p-6">
                  <h3 className="text-base font-semibold text-[var(--text)]">{card.title}</h3>
                  <p className="mt-2 text-sm text-[var(--text-muted)]">{card.description}</p>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* Footer: real links only */}
      <footer className="border-t border-[var(--border)] bg-[var(--surface)] py-8">
        <div className="mx-auto flex max-w-[1100px] flex-col items-start justify-between gap-4 px-4 text-sm text-[var(--text-muted)] sm:flex-row sm:items-center sm:px-6">
          <p>© 2026 VoicePresenter AI · Made by Joshua Rubert R</p>
          <nav aria-label="Footer navigation" className="flex items-center gap-5">
            <Link to="/" className="hover:text-[var(--text)]">
              Home
            </Link>
            <Link to="/login" className="hover:text-[var(--text)]">
              Login
            </Link>
            <Link to="/register" className="hover:text-[var(--text)]">
              Register
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
