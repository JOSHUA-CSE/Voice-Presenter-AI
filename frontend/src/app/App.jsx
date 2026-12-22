import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { LoadingState } from '../components/States';
import { AuthProvider } from '../context/AuthContext';
import { ThemeProvider } from '../context/ThemeContext';
import { useAuth } from '../context/useAuth';
import { LoginPage } from '../features/auth/LoginPage';
import { RegisterPage } from '../features/auth/RegisterPage';
import { ContentReviewPage } from '../features/content-review/ContentReviewPage';
import { DashboardPage } from '../features/dashboard/DashboardPage';
import { GenerationProgressPage } from '../features/generation/GenerationProgressPage';
import { LandingPage } from '../features/landing/LandingPage';
import { NewProjectPage } from '../features/project-wizard/NewProjectPage';
import { OutputFormatPage } from '../features/project-wizard/OutputFormatPage';
import { TopicConfigPage } from '../features/project-wizard/TopicConfigPage';
import { ResultDownloadPage } from '../features/results/ResultDownloadPage';
import { SettingsPage } from '../features/settings/SettingsPage';
import { VoicePreviewPage } from '../features/voice-reference/VoicePreviewPage';
import { VoiceUploadPage } from '../features/voice-reference/VoiceUploadPage';

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--bg)] p-6">
        <LoadingState title="Checking session..." />
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            {/* Public Pages */}
            <Route path="/" element={<LandingPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/login" element={<LoginPage />} />

            {/* Authenticated Studio Pages */}
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute>
                  <DashboardPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/new"
              element={
                <ProtectedRoute>
                  <NewProjectPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/topic"
              element={
                <ProtectedRoute>
                  <TopicConfigPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/voice-upload"
              element={
                <ProtectedRoute>
                  <VoiceUploadPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/output-format"
              element={
                <ProtectedRoute>
                  <OutputFormatPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/content-review"
              element={
                <ProtectedRoute>
                  <ContentReviewPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/voice-preview"
              element={
                <ProtectedRoute>
                  <VoicePreviewPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/progress"
              element={
                <ProtectedRoute>
                  <GenerationProgressPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/projects/:projectId/result"
              element={
                <ProtectedRoute>
                  <ResultDownloadPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/settings"
              element={
                <ProtectedRoute>
                  <SettingsPage />
                </ProtectedRoute>
              }
            />

            {/* Fallback */}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
