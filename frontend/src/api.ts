import { getToken } from './authStorage';

const configuredBase = process.env.EXPO_PUBLIC_BACKEND_URL?.trim();
const BASE = configuredBase?.replace(/\/+$/, '');

export class ApiError extends Error {
  status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function requireBaseUrl(): string {
  if (!BASE) {
    throw new ApiError('DevicePulse is not connected to its service. Set EXPO_PUBLIC_BACKEND_URL.');
  }
  if (!/^https?:\/\//i.test(BASE)) {
    throw new ApiError('EXPO_PUBLIC_BACKEND_URL must start with http:// or https://.');
  }
  return BASE;
}

// Public, human-viewable page for a shared Cleanup Report (GET /r/{code},
// outside the /api prefix) — this is the link that goes in the share sheet.
export const reportShareUrl = (shareCode: string) => `${requireBaseUrl()}/r/${encodeURIComponent(shareCode)}`;

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: () => void) { onUnauthorized = fn; }

type ReqOptions = RequestInit & { timeoutMs?: number };

const AUTH_PATHS = ['/auth/session', '/auth/email/', '/auth/microsoft/exchange', '/auth/me'];
const AUTH_TIMEOUT_MS = 75_000;
const DATA_TIMEOUT_MS = 30_000;

async function reqOnce<T>(path: string, options?: ReqOptions): Promise<T> {
  const baseUrl = requireBaseUrl();
  const token = await getToken();
  const controller = new AbortController();
  const timeoutMs = options?.timeoutMs
    ?? (AUTH_PATHS.some((prefix) => path.startsWith(prefix)) ? AUTH_TIMEOUT_MS : DATA_TIMEOUT_MS);
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  const { timeoutMs: _timeoutMs, ...fetchOptions } = options ?? {};
  let res: Response;
  try {
    res = await fetch(`${baseUrl}/api${path}`, {
      ...fetchOptions,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options?.headers || {}),
      },
    });
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new ApiError('DevicePulse service timed out. Please try again.');
    }
    throw new ApiError('DevicePulse service is unavailable. Check your connection and try again.');
  } finally {
    clearTimeout(timeout);
  }
  if (!res.ok) {
    let detail = res.status === 401
      ? 'Your session expired. Please sign in again.'
      : `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
    } catch {}
    const isCredentialAttempt = path.startsWith('/auth/email/')
      || path === '/auth/session'
      || path === '/auth/microsoft/exchange';
    if (res.status === 401 && token && !isCredentialAttempt && onUnauthorized) onUnauthorized();
    throw new ApiError(detail, res.status);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

async function req<T>(path: string, options?: ReqOptions): Promise<T> {
  try {
    return await reqOnce<T>(path, options);
  } catch (error) {
    const method = (options?.method ?? 'GET').toUpperCase();
    const retryable = error instanceof ApiError && error.status === undefined;
    if (method !== 'GET' || !retryable) throw error;
    return reqOnce<T>(path, options);
  }
}

export type AuthProviders = { google: boolean; email: boolean; microsoft: boolean };

export const api = {
  health: () => req<{ status: string }>('/health', { timeoutMs: AUTH_TIMEOUT_MS }),
  providers: () => req<AuthProviders>('/auth/providers', { timeoutMs: AUTH_TIMEOUT_MS }),
  warmup: () => {
    // Fire-and-forget: wakes the Render service while the user is still
    // looking at the login screen. Failures are surfaced by the real
    // sign-in attempt, not here.
    req('/health', { timeoutMs: AUTH_TIMEOUT_MS }).catch(() => {});
  },
  microsoftStartUrl: (redirect: string) =>
    `${requireBaseUrl()}/api/auth/microsoft/start?redirect=${encodeURIComponent(redirect)}`,
  // Auth
  createSession: (sessionId: string) =>
    req<any>('/auth/session', { method: 'POST', body: JSON.stringify({ session_id: sessionId }) }),
  emailAuth: (mode: 'login' | 'register', email: string, password: string) =>
    req<any>(`/auth/email/${mode}`, { method: 'POST', body: JSON.stringify({ email, password }) }),
  microsoftExchange: (code: string) =>
    req<any>('/auth/microsoft/exchange', { method: 'POST', body: JSON.stringify({ code }) }),
  me: () => req<any>('/auth/me'),
  logout: () => req<any>('/auth/logout', { method: 'POST' }),
  sessions: () => req<any[]>('/auth/sessions'),
  revokeSession: (sid: string) => req<any>(`/auth/sessions/${encodeURIComponent(sid)}/revoke`, { method: 'POST' }),
  deleteAccount: () => req<any>('/auth/account', { method: 'DELETE' }),
  registerPush: (body: { user_id: string; platform: string; device_token: string }) =>
    req<any>('/register-push', { method: 'POST', body: JSON.stringify(body) }),
  testPush: () => req<any>('/push/test', { method: 'POST' }),

  // Device: the phone posts what it measured; the server never invents readings.
  postReading: (body: { storage_total_mb: number; storage_free_mb: number; cache_mb: number; battery_pct: number | null; charging: boolean | null }) =>
    req<{ ok: boolean; score: number }>('/device/readings', { method: 'POST', body: JSON.stringify(body) }),
  runClean: (body: { categories: string[]; reclaimable_mb: number }) =>
    req<any>('/device/clean', { method: 'POST', body: JSON.stringify(body) }),
  recommendations: (body: any) =>
    req<any[]>('/ai/recommendations', { method: 'POST', body: JSON.stringify(body) }),

  // Per-user (identity derived from token)
  history: () => req<any[]>('/history'),
  historySummary: () => req<any>('/history/summary'),
  referral: () => req<any>('/referral'),
  recordInvite: () => req<any>('/referral/invite', { method: 'POST' }),
  getReminders: () => req<any>('/reminders'),
  updateReminders: (prefs: any) =>
    req<any>('/reminders', { method: 'PUT', body: JSON.stringify({ device_id: 'self', ...prefs }) }),
  streak: () => req<any>('/streak'),
  useFreeze: () => req<any>('/streak/freeze', { method: 'POST' }),
  healthTrend: () => req<any>('/device/health-trend'),
  forecast: () => req<any>('/forecast'),
  pulseDaily: () => req<any>('/pulse/daily'),
  widgetSummary: () => req<any>('/widget/summary'),
  activeNudge: () => req<any>('/nudges/active'),
  dismissNudge: (type: string) => req<any>(`/nudges/${encodeURIComponent(type)}/dismiss`, { method: 'POST' }),
  familyGroup: () => req<any>('/family/group'),
  createFamily: () => req<any>('/family/create', { method: 'POST' }),
  joinFamily: (inviteCode: string) =>
    req<any>('/family/join', { method: 'POST', body: JSON.stringify({ invite_code: inviteCode }) }),
  leaveFamily: () => req<any>('/family/leave', { method: 'POST' }),
  reportMine: () => req<any>('/reports/mine'),
  generateReport: () => req<any>('/reports/generate', { method: 'POST' }),

  // Entitlements (Pro) — synced from the real RevenueCat state, see revenuecat.tsx
  myEntitlement: () => req<any>('/entitlements/me'),
  syncEntitlement: () =>
    req<{ is_pro: boolean; expires_at: string | null }>('/entitlements/sync', { method: 'POST', body: JSON.stringify({}) }),
  proRoutines: () => req<{ routine_id: string; step_id: string; completed: boolean }[]>('/pro/routines'),
  updateProRoutine: (routine_id: string, step_id: string, completed: boolean) =>
    req('/pro/routines', { method: 'PUT', body: JSON.stringify({ routine_id, step_id, completed }) }),

  // Auto-Clean Scheduling (Pro-only)
  autoCleanSchedule: () => req<any>('/autoclean/schedule'),
  saveAutoCleanSchedule: (body: { enabled: boolean; frequency: string; day_of_week?: number; categories: string[] }) =>
    req<any>('/autoclean/schedule', { method: 'PUT', body: JSON.stringify(body) }),
  deleteAutoCleanSchedule: () => req<any>('/autoclean/schedule', { method: 'DELETE' }),

  // AI Health Coach
  coachDaily: () => req<any>('/coach/daily'),
  coachHistory: () => req<any[]>('/coach/history'),
  coachChat: (body: { message: string; health_score?: number; storage_used_pct?: number; battery_health_pct?: number }) =>
    req<any>('/coach/chat', { method: 'POST', body: JSON.stringify(body) }),
  clearCoach: () => req<any>('/coach/history', { method: 'DELETE' }),
  coachInsights: () => req<any[]>('/coach/insights'),
  ackCoachInsight: (key: string) => req<any>(`/coach/insights/${encodeURIComponent(key)}/ack`, { method: 'POST' }),
};
