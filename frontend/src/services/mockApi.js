import { realProjectsApi } from './apiClient';

/**
 * PHASE 7-8 FINAL OUTPUT PREVIEW MOCKS ONLY (PPTX / MP4 rendering).
 * Auth, Projects, Voice Upload/Consent, Content Generation, Script Approval,
 * and Voice Cloning / Narration Generation are connected to Django + MySQL 8.
 */
const PIPELINE_STORAGE_KEY = 'vp_pipeline_preview_store_v3';

const delay = (ms = 300) => new Promise((resolve) => setTimeout(resolve, ms));

function loadPipelineStore() {
  try {
    const raw = localStorage.getItem(PIPELINE_STORAGE_KEY);
    return raw ? JSON.parse(raw) : { jobs: {} };
  } catch {
    return { jobs: {} };
  }
}

function savePipelineStore(store) {
  try {
    localStorage.setItem(PIPELINE_STORAGE_KEY, JSON.stringify(store));
  } catch {
    // Ignore storage quota errors
  }
}

export const mockJobsApi = {
  async startOutputJob(projectId) {
    await delay(250);
    const store = loadPipelineStore();
    const job = {
      id: `job-${Date.now()}`,
      project_id: projectId,
      task_type: 'FINAL_OUTPUT',
      state: 'QUEUED',
      progress_stage: 'Queued for worker execution',
      started_at: new Date().toISOString(),
    };
    store.jobs[projectId] = job;
    savePipelineStore(store);
    return job;
  },

  async advanceMockJobState(projectId, nextState, stageLabel) {
    const store = loadPipelineStore();
    store.jobs[projectId] = {
      ...(store.jobs[projectId] || { project_id: projectId }),
      state: nextState,
      progress_stage: stageLabel,
    };
    savePipelineStore(store);
    return store.jobs[projectId];
  },

  async getDownloadLinks(projectId) {
    const project = await realProjectsApi.get(projectId);
    const isVideo = project.output_format === 'VIDEO';
    return {
      expires_in_seconds: 300,
      is_mock: true,
      primary_asset: {
        type: isVideo ? 'MP4' : 'PPTX',
        filename: `${project.title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}.${isVideo ? 'mp4' : 'pptx'}`,
        size_label: isVideo ? 'Pending Phase 8 FFmpeg render' : 'Pending Phase 7 python-pptx render',
      },
      companion_assets: [],
    };
  },
};
