import axios from "axios";
import type { AxiosError, InternalAxiosRequestConfig } from "axios";
import type { ErrorResponse } from "../types";

// API base URL configurable via environment variable
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

// In-memory token storage (not localStorage for security)
let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

// Create Axios instance with base configuration
const api = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  headers: {
    "Content-Type": "application/json",
  },
  timeout: 60000, // 60s default timeout for AI operations
});

// Request interceptor: attach Bearer token to every request
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    if (accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Response interceptor: handle auth errors and normalize error responses
api.interceptors.response.use(
  (response) => response,
  (error: AxiosError<ErrorResponse>) => {
    if (error.response?.status === 401) {
      // Token expired or invalid - clear token and redirect to login
      setAccessToken(null);
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export default api;
