// API Configuration
// This file centralizes all API-related configuration

// Get the API base URL from environment variables
// In Vite, environment variables must be prefixed with VITE_
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
export const API_BASE_WS_URL = import.meta.env.VITE_API_BASE_WS_URL || 'ws://localhost:8000';

// Helper function to build API URLs
export const getApiUrl = (endpoint) => {
  // Remove leading slash if present to avoid double slashes
  const cleanEndpoint = endpoint.startsWith('/') ? endpoint.slice(1) : endpoint;
  return `${API_BASE_URL}/${cleanEndpoint}`;
};

// Helper function to build WebSocket URLs
export const getWsUrl = (endpoint) => {
  // Remove leading slash if present to avoid double slashes
  const cleanEndpoint = endpoint.startsWith('/') ? endpoint.slice(1) : endpoint;
  return `${API_BASE_WS_URL}/${cleanEndpoint}`;
};

// Export commonly used API endpoints
export const API_ENDPOINTS = {
  // Auth
  LOGIN: '/api/auth/login',
  LOGOUT: '/api/auth/logout',
  ME: '/api/auth/me',
  
  // Jobs
  JOBS: '/api/jobs',
  JOB_BY_ID: (id) => `/api/jobs/${id}`,
  
  // Candidates
  CANDIDATES: '/api/candidates',
  CANDIDATE_BY_ID: (id) => `/api/candidates/${id}`,
  CANDIDATE_RESUME: (id) => `/api/candidates/${id}/resume`,
  CANDIDATE_RESUME_DOWNLOAD: (id) => `/api/candidates/${id}/resume/download`,
  
  // Applications
  APPLICATIONS: '/api/applications',
  APPLICATION_BY_ID: (id) => `/api/applications/${id}`,
  APPLICATION_MATCH_RESULT: (id) => `/api/applications/${id}/match-result`,
  
  // Assessments
  ASSESSMENTS: '/api/assessments',
  ASSESSMENT_BY_ID: (id) => `/api/assessments/${id}`,
  ASSESSMENT_RECOMPUTE: (id) => `/api/assessments/${id}/recompute`,
  
  // Interviews
  INTERVIEWS: '/api/interviews',
  INTERVIEW_BY_ID: (id) => `/api/interviews/${id}`,
  
  // Metrics
  METRICS_OVERVIEW: '/api/metrics/overview',
  
  // Analytics
  ANALYTICS_TEAM_PERFORMANCE: '/api/analytics/team-performance',
  ANALYTICS_TEAM_PERFORMANCE_BY_ID: (id) => `/api/analytics/team-performance/${id}`,
  ANALYTICS_REGION_PERFORMANCE: '/api/analytics/region-performance',
  ANALYTICS_ROLE_DISTRIBUTION: '/api/analytics/role-distribution',
  
  // Hierarchy
  HIERARCHY_USERS: '/api/hierarchy/users',
  HIERARCHY_USER_BY_ID: (id) => `/api/hierarchy/users/${id}`,
  HIERARCHY_SUBORDINATES: '/api/hierarchy/subordinates',
  
  // Token Usage
  TOKEN_USAGE_SESSION: '/api/token-usage/session',
  TOKEN_USAGE_BY_OPERATION: '/api/token-usage/by-operation',
  TOKEN_USAGE_RECENT: '/api/token-usage/recent',
};

export default {
  API_BASE_URL,
  API_BASE_WS_URL,
  getApiUrl,
  getWsUrl,
  API_ENDPOINTS,
};
