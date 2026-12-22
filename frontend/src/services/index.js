import {
  realAuthApi,
  realContentApi,
  realJobsApi,
  realProjectsApi,
  realVoiceApi,
} from './apiClient';

/**
 * Auth, Projects, Voice Upload/Consent, Content Generation (Tavily + Groq),
 * Script Review/Approval, Hugging Face ZeroGPU F5-TTS Per-Slide Narration,
 * and Unified Synchronized MP4 Video Rendering are connected to Django + MySQL 8.
 */
export const IS_MOCK_MODE = false;

export const authService = realAuthApi;
export const projectsService = realProjectsApi;
export const voiceService = realVoiceApi;
export const contentService = realContentApi;
export const jobsService = {
  ...realJobsApi,
  startOutputJob: realJobsApi.generateOutput,
};
