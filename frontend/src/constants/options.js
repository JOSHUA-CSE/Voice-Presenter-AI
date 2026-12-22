export const AUDIENCE_OPTIONS = [
  { value: 'general', label: 'General Audience', description: 'Accessible explanations with minimal jargon' },
  { value: 'beginner', label: 'Beginner / Introductory', description: 'Foundational concepts and clear analogies' },
  { value: 'student', label: 'Academic / Student', description: 'Structured learning objectives and study notes' },
  { value: 'professional', label: 'Industry Professional', description: 'Practical workflows, ROI, and applied examples' },
  { value: 'expert', label: 'Technical / Expert', description: 'Deep architecture, metrics, and edge cases' },
];

export const STYLE_OPTIONS = [
  { value: 'educational', label: 'Educational', description: 'Clear teaching progression and definitions' },
  { value: 'professional', label: 'Professional / Executive', description: 'Concise business framing and impact' },
  { value: 'technical', label: 'Technical Deep-Dive', description: 'Architecture, trade-offs, and precision' },
  { value: 'simple', label: 'Simple & Conversational', description: 'Jargon-free everyday explanations' },
  { value: 'storytelling', label: 'Narrative / Storytelling', description: 'Problem-solution flow with strong hooks' },
];

export const LANGUAGE_OPTIONS = [
  { value: 'en', label: 'English (MVP)', badge: 'Supported' },
];

export const DURATION_PRESETS = [
  { seconds: 120, label: '2 min', slidesHint: '4–6 slides' },
  { seconds: 300, label: '5 min', slidesHint: '6–10 slides' },
  { seconds: 600, label: '10 min', slidesHint: '10–15 slides' },
];

export const OUTPUT_FORMATS = [
  {
    value: 'VIDEO',
    label: 'Narrated Presentation Video (.mp4)',
    subtitle: 'Structured presentation slides synchronized with your F5-TTS voice narration into one .mp4 video',
    highlights: [
      'Slide-by-slide titles, key points, explanations & visual themes',
      'Exact scene timing locked to your speed-matched F5-TTS voice output',
      'Single playable & downloadable 1280×720 H.264/AAC .mp4 file',
    ],
  },
];

export const PRESENTATION_THEMES = [
  {
    value: 'executive_slate',
    name: 'Executive Slate',
    description: 'Deep slate & violet accents with crisp high-contrast typography',
    swatchClasses: ['swatch-exec-1', 'swatch-exec-2', 'swatch-exec-3'],
  },
  {
    value: 'academic_light',
    name: 'Academic Light',
    description: 'Clean warm-white canvas optimized for lectures, citations, and diagrams',
    swatchClasses: ['swatch-acad-1', 'swatch-acad-2', 'swatch-acad-3'],
  },
  {
    value: 'modern_teal',
    name: 'Modern Teal',
    description: 'Calm emerald-teal gradients suited for product & tech explainers',
    swatchClasses: ['swatch-teal-1', 'swatch-teal-2', 'swatch-teal-3'],
  },
];

export const VOICE_RULES_BANNER_TEXT =
  'Your uploaded recording is used only as a voice reference. It is not used to generate presentation content.';

export const NEUTRAL_PREVIEW_SENTENCE =
  'Hello. This is a neutral sample preview of your voice-matched narration generated for VoicePresenter AI.';

export const JOB_STAGE_SEQUENCE = [
  { key: 'QUEUED', label: 'Queued' },
  { key: 'VALIDATING', label: 'Validating Script, Consent & Audio' },
  { key: 'GENERATING_VOICE', label: 'Preparing Slide Voice Tracks' },
  { key: 'RENDERING_VIDEO', label: 'Rendering 16:9 Slide Video' },
  { key: 'VALIDATING_OUTPUT', label: 'Validating Final MP4' },
  { key: 'COMPLETED', label: 'Video Ready for Download' },
];
