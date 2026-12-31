/**
 * Typed API Client for Restaurant QR Feedback System
 */

import { getStoredToken } from "./auth";
import type {
  APIEnvelope,
  AdminUser,
  AnalyticsOverview,
  DashboardAnalytics,
  FeedbackPrompt,
  FeedbackSubmissionPayload,
  FeedbackSubmissionResult,
  LoginResult,
  PromptCategory,
  PublicRestaurantInfo,
  QRDetails,
  QRScanResult,
  RestaurantAdminInfo,
  RestaurantUpdatePayload,
  SubscriptionStatus,
  ManualSubscriptionActivatePayload,
  ManualSubscriptionExtendPayload,
  ManualSubscriptionDeactivatePayload,
  ManualSubscriptionUpdatePayload,
  ManualSubscriptionActionResult,
  SubscriptionHistoryResult,
} from "../types";

export const CUSTOM_BACKEND_URL_KEY = "custom_backend_url";

function toApiBaseUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const clean = raw.trim().replace(/\/+$/, "");
  if (!clean || clean === "undefined" || clean === "null") {
    return null;
  }
  if (clean.startsWith("/")) {
    return clean === "/" ? "/api/v1" : clean;
  }
  if (!/^https?:\/\//i.test(clean)) {
    return null;
  }
  return clean.endsWith("/api/v1") ? clean : `${clean}/api/v1`;
}

export function getApiBaseUrl(): string {
  // 1. Saved custom URL from client session
  if (typeof window !== "undefined") {
    const saved = toApiBaseUrl(localStorage.getItem(CUSTOM_BACKEND_URL_KEY));
    if (saved) return saved;
  }

  // 2. Build-time environment variable. Next.js only inlines NEXT_PUBLIC_* vars into browser code.
  const envUrl = toApiBaseUrl(process.env.NEXT_PUBLIC_API_URL);
  if (envUrl) {
    // Never attempt insecure localhost calls from an HTTPS deployment
    if (
      typeof window !== "undefined" &&
      window.location.protocol === "https:" &&
      /^http:\/\/(localhost|127\.0\.0\.1)/i.test(envUrl)
    ) {
      return "/api/v1";
    }
    return envUrl;
  }

  // 3. Fallback for HTTPS production (routed through /api/v1/[...path] runtime proxy)
  if (typeof window !== "undefined" && window.location.protocol === "https:") {
    return "/api/v1";
  }

  // 4. Local development default
  return "http://localhost:8000/api/v1";
}

export function setCustomBackendUrl(url: string): void {
  if (typeof window !== "undefined") {
    const clean = url.trim().replace(/\/+$/, "");
    if (!clean) {
      localStorage.removeItem(CUSTOM_BACKEND_URL_KEY);
    } else {
      localStorage.setItem(CUSTOM_BACKEND_URL_KEY, clean);
    }
  }
}

export class APIError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.name = "APIError";
  }
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers || {});
  
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  // Inject token if authenticated
  const token = getStoredToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const baseUrl = getApiBaseUrl().replace(/\/+$/, "");
  if (!baseUrl) {
    throw new APIError(
      "Backend API URL is not configured. Set BACKEND_URL in your Vercel project or configure it on the login page.",
      503,
      "BACKEND_URL_NOT_CONFIGURED"
    );
  }
  const normalizedEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  const url = `${baseUrl}${normalizedEndpoint}`;

  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      credentials: "include",
      headers,
    });
  } catch (networkErr: any) {
    throw new APIError(
      `Cannot connect to Backend API at ${baseUrl}. Please ensure the backend is running and reachable.`,
      0
    );
  }

  if (!response.ok) {
    let errorMessage = `HTTP Error ${response.status}`;
    let errorCode: string | undefined;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      try {
        const errJson = await response.json();
        errorMessage = errJson.message || errJson.detail || errorMessage;
        if (typeof errJson.code === "string") {
          errorCode = errJson.code;
        }
      } catch {
        // Ignore JSON parse failure
      }
    } else if (response.status === 404) {
      errorMessage =
        "Backend API endpoint not found (404). Make sure BACKEND_URL is configured in Vercel or set your Backend API URL below.";
    }
    throw new APIError(errorMessage, response.status, errorCode);
  }

  const envelope: APIEnvelope<T> = await response.json();
  return envelope.data;
}

export const api = {
  // Public customer interface
  getPublicRestaurant: (slug?: string): Promise<PublicRestaurantInfo> => {
    const query = slug ? `?slug=${encodeURIComponent(slug)}` : "";
    return request<PublicRestaurantInfo>(`/public/restaurant${query}`);
  },

  recordQRScan: (payload: { session_id?: string; referrer?: string } = {}): Promise<QRScanResult> => {
    return request<QRScanResult>("/public/qr/scan", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  submitFeedback: (payload: FeedbackSubmissionPayload): Promise<FeedbackSubmissionResult> => {
    return request<FeedbackSubmissionResult>("/public/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  recordReviewClick: (payload: { session_id: string; target_url?: string }): Promise<{ target_url: string }> => {
    return request<{ target_url: string }>("/public/review-click", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getFeedbackPrompts: (params: {
    category?: string;
    sentiment?: string;
    language?: string;
    limit?: number;
    exclude_ids?: string;
  } = {}): Promise<FeedbackPrompt[]> => {
    const searchParams = new URLSearchParams();
    if (params.category) searchParams.set("category", params.category);
    if (params.sentiment) searchParams.set("sentiment", params.sentiment);
    if (params.language) searchParams.set("language", params.language);
    if (params.limit) searchParams.set("limit", params.limit.toString());
    if (params.exclude_ids) searchParams.set("exclude_ids", params.exclude_ids);

    const qs = searchParams.toString();
    return request<FeedbackPrompt[]>(`/public/prompts${qs ? `?${qs}` : ""}`);
  },

  getPromptCategories: (language: string = "en"): Promise<PromptCategory[]> => {
    return request<PromptCategory[]>(`/public/prompts/categories?language=${encodeURIComponent(language)}`);
  },

  // Admin authentication
  loginAdmin: (payload: { username: string; password: string }): Promise<LoginResult> => {
    return request<LoginResult>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getCurrentAdmin: (): Promise<AdminUser> => {
    return request<AdminUser>("/auth/me");
  },

  logoutAdmin: (): Promise<{ authenticated: boolean }> => {
    return request<{ authenticated: boolean }>("/auth/logout", {
      method: "POST",
    });
  },

  // Admin management
  getAdminRestaurant: (): Promise<RestaurantAdminInfo> => {
    return request<RestaurantAdminInfo>("/admin/restaurant");
  },

  updateAdminRestaurant: (payload: RestaurantUpdatePayload): Promise<RestaurantAdminInfo> => {
    return request<RestaurantAdminInfo>("/admin/restaurant", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getAdminQR: (): Promise<QRDetails> => {
    return request<QRDetails>("/admin/qr");
  },

  // Analytics (Minimal 4 business metrics)
  getDashboardAnalytics: (): Promise<DashboardAnalytics> => {
    return request<DashboardAnalytics>("/analytics/dashboard");
  },

  getAnalyticsOverview: (): Promise<AnalyticsOverview> => {
    return request<AnalyticsOverview>("/analytics/overview");
  },

  // Manual Subscription Management (offline payment collection)
  getSubscriptionStatus: (): Promise<SubscriptionStatus> => {
    return request<SubscriptionStatus>("/admin/subscription");
  },

  getSubscriptionHistory: (limit: number = 50): Promise<SubscriptionHistoryResult> => {
    return request<SubscriptionHistoryResult>(`/admin/subscription/history?limit=${limit}`);
  },

  activateSubscription: (
    payload: ManualSubscriptionActivatePayload = {}
  ): Promise<ManualSubscriptionActionResult> => {
    return request<ManualSubscriptionActionResult>("/admin/subscription/activate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  extendSubscription: (
    payload: ManualSubscriptionExtendPayload = {}
  ): Promise<ManualSubscriptionActionResult> => {
    return request<ManualSubscriptionActionResult>("/admin/subscription/extend", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  deactivateSubscription: (
    payload: ManualSubscriptionDeactivatePayload
  ): Promise<ManualSubscriptionActionResult> => {
    return request<ManualSubscriptionActionResult>("/admin/subscription/deactivate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateSubscription: (
    payload: ManualSubscriptionUpdatePayload
  ): Promise<ManualSubscriptionActionResult> => {
    return request<ManualSubscriptionActionResult>("/admin/subscription", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
};

