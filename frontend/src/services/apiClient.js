import axios from 'axios';

/**
 * Real HTTP API client configured for the Django REST Framework backend.
 * Uses session cookies + CSRF protection (no secret API keys in VITE_*).
 */
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api';

function readCookie(name) {
  const match = document.cookie.match(new RegExp(`(^|;\\s*)${name}=([^;]*)`));
  return match ? decodeURIComponent(match[2]) : '';
}

export const httpClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

let csrfBootstrapped = false;

httpClient.interceptors.request.use(async (config) => {
  const method = (config.method || 'get').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    let token = readCookie('csrftoken');
    if (!token && !csrfBootstrapped) {
      csrfBootstrapped = true;
      await axios.get(`${API_BASE_URL}/auth/csrf`, { withCredentials: true });
      token = readCookie('csrftoken');
    }
    if (token) {
      config.headers['X-CSRFToken'] = token;
    }
  }
  return config;
});

httpClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const serverMessage =
      error?.response?.data?.error?.message ||
      error?.response?.data?.detail ||
      error?.message ||
      'An unexpected network error occurred.';
    return Promise.reject(new Error(serverMessage));
  },
);

export const realAuthApi = {
  async register(payload) {
    const { data } = await httpClient.post('/auth/register', payload);
    return data;
  },
  async login(payload) {
    const { data } = await httpClient.post('/auth/login', payload);
    return data;
  },
  async logout() {
    await httpClient.post('/auth/logout');
  },
  async me() {
    const { data } = await httpClient.get('/auth/me');
    return data;
  },
  async updateSettings(updates) {
    const { data } = await httpClient.patch('/auth/me', updates);
    return data;
  },
};

export const realProjectsApi = {
  async list() {
    const { data } = await httpClient.get('/projects');
    return data;
  },
  async get(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}`);
    return data;
  },
  async create(payload) {
    const { data } = await httpClient.post('/projects', payload);
    return data;
  },
  async update(projectId, payload) {
    const { data } = await httpClient.patch(`/projects/${projectId}`, payload);
    return data;
  },
  async remove(projectId) {
    await httpClient.delete(`/projects/${projectId}`);
  },
};

export const realVoiceApi = {
  async getReference(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/voice-reference`);
    return data;
  },
  async uploadReference(
    projectId,
    { file, consentConfirmed, authorizationType, consentTextVersion = 'v1.0-2026-11', referenceText = '' },
    onProgress,
  ) {
    const formData = new FormData();
    formData.append('audio_file', file);
    formData.append('consent_confirmed', consentConfirmed ? 'true' : 'false');
    formData.append('authorization_type', authorizationType || 'self_owned');
    formData.append('consent_text_version', consentTextVersion);
    if (referenceText && referenceText.trim()) {
      formData.append('reference_text', referenceText.trim());
    }
    const { data } = await httpClient.post(`/projects/${projectId}/voice-reference`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: onProgress,
    });
    return data;
  },
  async selectExistingReference(projectId, { voiceProfileId, consentConfirmed = true, referenceText } = {}) {
    const payload = {
      voice_profile_id: voiceProfileId,
      consent_confirmed: Boolean(consentConfirmed),
    };
    if (referenceText !== undefined) {
      payload.reference_text = referenceText;
    }
    const { data } = await httpClient.post(`/projects/${projectId}/voice-reference/select`, payload);
    return data;
  },
  async deleteReference(projectId) {
    await httpClient.delete(`/projects/${projectId}/voice-reference`);
  },
  async listProfiles() {
    const { data } = await httpClient.get('/voice-profiles');
    return data;
  },
  async deleteProfile(profileId) {
    await httpClient.delete(`/voice-profiles/${profileId}`);
  },
  async fetchAudioObjectUrl(profileId) {
    const response = await httpClient.get(`/voice-profiles/${profileId}/audio`, {
      responseType: 'blob',
    });
    return URL.createObjectURL(response.data);
  },
  async getF5TtsStatus(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/f5-tts/status`);
    return data;
  },
  async getVoiceProfileStatus(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/voice-profile`);
    return data;
  },
  async updateVoiceReferenceText(projectId, referenceText = '', voiceProfileId = null) {
    const payload = {
      reference_text: referenceText || '',
    };
    if (voiceProfileId) {
      payload.voice_profile_id = voiceProfileId;
    }
    const { data } = await httpClient.patch(`/projects/${projectId}/voice-profile`, payload);
    return data;
  },
  async generateNarration(
    projectId,
    { slideId = null, idempotencyKey = '', voiceProfileId = null, referenceText = null, seed = null } = {},
  ) {
    const payload = {};
    if (slideId) payload.slide_id = slideId;
    if (idempotencyKey) payload.idempotency_key = idempotencyKey;
    if (voiceProfileId) payload.voice_profile_id = voiceProfileId;
    if (referenceText !== null && referenceText !== undefined) {
      payload.reference_text = referenceText;
    }
    if (seed !== null && seed !== undefined && seed !== '') {
      payload.seed = Number(seed);
    }
    const { data } = await httpClient.post(`/projects/${projectId}/narration/generate`, payload);
    return data;
  },
  async getLatestNarrationJob(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/narration/jobs/latest`);
    return data;
  },
  async listNarrations(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/narrations`);
    return data;
  },
  async fetchNarrationAudioObjectUrl(narrationId) {
    const response = await httpClient.get(`/narrations/${narrationId}/audio`, {
      responseType: 'blob',
    });
    return URL.createObjectURL(response.data);
  },
  async downloadNarrationAudio(narrationId, filename = 'narration.wav') {
    const response = await httpClient.get(`/narrations/${narrationId}/audio?download=1`, {
      responseType: 'blob',
    });
    const url = URL.createObjectURL(response.data);
    try {
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    } finally {
      URL.revokeObjectURL(url);
    }
  },
  async deleteNarrationAudio(narrationId) {
    await httpClient.delete(`/narrations/${narrationId}/audio`);
  },
};

export const realContentApi = {
  async generateContent(projectId, payload = {}) {
    const { data } = await httpClient.post(`/projects/${projectId}/generate-content`, payload);
    return data;
  },
  async regenerateContent(projectId, payload = {}) {
    const { data } = await httpClient.post(`/projects/${projectId}/regenerate-content`, payload);
    return data;
  },
  async getDraft(projectId, version = null) {
    const query = version ? `?version=${version}` : '';
    const { data } = await httpClient.get(`/projects/${projectId}/draft${query}`);
    return data;
  },
  async getSlides(projectId, version = null) {
    const query = version ? `?version=${version}` : '';
    const { data } = await httpClient.get(`/projects/${projectId}/slides${query}`);
    return data;
  },
  async saveDraft(projectId, payload) {
    const { data } = await httpClient.patch(`/projects/${projectId}/draft`, payload);
    return data;
  },
  async deleteDraft(projectId, version = null) {
    const query = version ? `?version=${version}` : '';
    await httpClient.delete(`/projects/${projectId}/draft${query}`);
  },
  async approveDraft(projectId, version) {
    const { data } = await httpClient.post(`/projects/${projectId}/approve-draft`, { version });
    return data;
  },
  async submitForReview(projectId) {
    const { data } = await httpClient.post(`/projects/${projectId}/draft/submit-review`);
    return data;
  },
  async requestChanges(projectId, reviewNotes = '') {
    const { data } = await httpClient.post(`/projects/${projectId}/draft/request-changes`, {
      review_notes: reviewNotes,
    });
    return data;
  },
  async listVersions(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/draft/versions`);
    return data;
  },
  async restoreVersion(projectId, version) {
    const { data } = await httpClient.post(`/projects/${projectId}/draft/versions/${version}/restore`);
    return data;
  },
  async addSlide(projectId, payload) {
    const { data } = await httpClient.post(`/projects/${projectId}/slides`, payload);
    return data;
  },
  async updateSlide(projectId, slideId, payload) {
    const { data } = await httpClient.patch(`/projects/${projectId}/slides/${slideId}`, payload);
    return data;
  },
  async updateSlideNarration(projectId, slideId, narrationText) {
    const { data } = await httpClient.patch(`/projects/${projectId}/slides/${slideId}/narration`, {
      narration_text: narrationText,
    });
    return data;
  },
  async deleteSlide(projectId, slideId) {
    const { data } = await httpClient.delete(`/projects/${projectId}/slides/${slideId}`);
    return data;
  },
  async reorderSlides(projectId, orderedSlideIds) {
    const { data } = await httpClient.post(`/projects/${projectId}/slides/reorder`, {
      ordered_slide_ids: orderedSlideIds,
    });
    return data;
  },
};

export const realJobsApi = {
  async getJob(jobId) {
    const { data } = await httpClient.get(`/jobs/${jobId}`);
    return data;
  },
  async cancelJob(jobId) {
    const { data } = await httpClient.post(`/jobs/${jobId}/cancel`);
    return data;
  },
  async generateOutput(projectId, payload = {}) {
    const { data } = await httpClient.post(`/projects/${projectId}/generate-output`, payload);
    return data;
  },
  async getLatestOutputJob(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/output/latest`);
    return data;
  },
  async getDownloadLinks(projectId) {
    const { data } = await httpClient.get(`/projects/${projectId}/download`);
    return data;
  },
  async fetchRenderedFileObjectUrl(projectId, fileId) {
    const response = await httpClient.get(`/projects/${projectId}/files/${fileId}`, {
      responseType: 'blob',
    });
    return URL.createObjectURL(response.data);
  },
  async downloadRenderedFile(projectId, fileId, filename = 'presentation.mp4') {
    const response = await httpClient.get(`/projects/${projectId}/files/${fileId}?download=1`, {
      responseType: 'blob',
    });
    const url = URL.createObjectURL(response.data);
    try {
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    } finally {
      URL.revokeObjectURL(url);
    }
  },
};
