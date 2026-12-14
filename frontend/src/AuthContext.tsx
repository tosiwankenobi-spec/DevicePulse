import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from 'react';
import { Platform } from 'react-native';
import * as WebBrowser from 'expo-web-browser';
import * as Linking from 'expo-linking';
import { api, setUnauthorizedHandler } from './api';
import { saveToken, getToken, clearToken } from './authStorage';
import { registerForPush } from './push';

WebBrowser.maybeCompleteAuthSession();

type User = { user_id: string; email: string; name: string; picture?: string } | null;

interface AuthCtx {
  user: User;
  loading: boolean;
  justLoggedIn: boolean;
  clearJustLoggedIn: () => void;
  login: () => Promise<string | null>;
  authError: string | null;
  clearAuthError: () => void;
  loginWithEmail: (mode: 'login' | 'register', email: string, password: string) => Promise<void>;
  loginWithMicrosoft: () => Promise<string | null>;
  logout: () => Promise<void>;
}

const Ctx = createContext<AuthCtx>({ user: null, loading: true, justLoggedIn: false, clearJustLoggedIn: () => {}, login: async () => null, authError: null, clearAuthError: () => {}, loginWithEmail: async () => {}, loginWithMicrosoft: async () => null, logout: async () => {} });
export const useAuth = () => useContext(Ctx);

function extractSessionId(url?: string | null): string | null {
  if (!url) return null;
  const m = url.match(/[?#&]session_id=([^&#]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User>(null);
  const [loading, setLoading] = useState(true);
  const [justLoggedIn, setJustLoggedIn] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const processed = useRef<Set<string>>(new Set());

  const exchange = useCallback(async (sessionId: string) => {
    if (processed.current.has(sessionId)) return;
    processed.current.add(sessionId);
    try {
      const res = await api.createSession(sessionId);
      await saveToken(res.session_token);
      setUser(res.user);
      setJustLoggedIn(true);
      setAuthError(null);
    } catch (e: any) {
      // Allow the same deep link to be retried after a transient failure
      // (for example, the backend waking from sleep).
      processed.current.delete(sessionId);
      const message = e?.message ?? 'Google sign-in failed. Please try again.';
      setAuthError(message);
      throw e;
    }
  }, []);

  const checkExisting = useCallback(async () => {
    const token = await getToken();
    if (!token) { setUser(null); return; }
    try {
      const me = await api.me();
      setUser(me);
    } catch (e: any) {
      // Only an explicit 401 means the stored session is dead. A timeout
      // or network failure (cold-starting backend) must not sign the
      // user out permanently.
      if (e?.status === 401) await clearToken();
      setUser(null);
    }
  }, []);

  const logout = useCallback(async () => {
    try { await api.logout(); } catch {}
    await clearToken();
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(async () => {
      await clearToken();
      setUser(null);
    });
  }, []);

  // Register this device for push whenever a user is signed in (native only)
  useEffect(() => {
    if (user?.user_id) registerForPush(user.user_id);
  }, [user?.user_id]);

  // Initial bootstrap
  useEffect(() => {
    (async () => {
      setLoading(true);
      api.warmup();
      try {
        if (Platform.OS === 'web') {
          const sid = extractSessionId(window.location.hash) || extractSessionId(window.location.search);
          if (sid) {
            try { await exchange(sid); } catch { await checkExisting(); }
            // clean session_id from URL after success
            try {
              const url = new URL(window.location.href);
              url.hash = '';
              url.searchParams.delete('session_id');
              window.history.replaceState(window.history.state, '', url.toString());
            } catch {}
          } else {
            await checkExisting();
          }
        } else {
          const initial = await Linking.getInitialURL();
          const sid = extractSessionId(initial);
          if (sid) { try { await exchange(sid); } catch { await checkExisting(); } }
          else await checkExisting();
        }
      } finally {
        setLoading(false);
      }
    })();
  }, [exchange, checkExisting]);

  // Mobile hot deep links
  useEffect(() => {
    if (Platform.OS === 'web') return;
    const sub = Linking.addEventListener('url', ({ url }) => {
      const sid = extractSessionId(url);
      if (sid) exchange(sid).catch(() => {});
    });
    return () => sub.remove();
  }, [exchange]);

  const login = useCallback(async () => {
    const redirectUrl = Platform.OS === 'web'
      ? window.location.origin + '/'
      : Linking.createURL('');
    const authUrl = `https://auth.emergentagent.com/?redirect=${encodeURIComponent(redirectUrl)}`;

    if (Platform.OS === 'web') {
      window.location.href = authUrl;
      return null;
    }
    api.warmup();
    const result = await WebBrowser.openAuthSessionAsync(authUrl, redirectUrl);
    if (result.type !== 'success' || !result.url) return null; // user cancelled
    const sid = extractSessionId(result.url);
    if (!sid) return 'Google sign-in did not finish. Please try again.';
    try {
      await exchange(sid);
      return null;
    } catch (e: any) {
      return e?.message ?? 'Google sign-in failed. Please try again.';
    }
  }, [exchange]);

  const finish = useCallback(async (res: any) => {
    await saveToken(res.session_token);
    setUser(res.user);
    setJustLoggedIn(true);
  }, []);

  // Throws ApiError with a readable message on failure.
  const loginWithEmail = useCallback(async (mode: 'login' | 'register', email: string, password: string) => {
    await finish(await api.emailAuth(mode, email.trim(), password));
  }, [finish]);

  // Returns an error message, or null on success / cancel.
  const loginWithMicrosoft = useCallback(async (): Promise<string | null> => {
    const back = Linking.createURL('');
    api.warmup();
    const start = api.microsoftStartUrl(back);
    const result = await WebBrowser.openAuthSessionAsync(start, back);
    if (result.type !== 'success' || !result.url) return null;
    const err = result.url.match(/[?&]ms_error=([^&#]+)/);
    if (err) return decodeURIComponent(err[1].replace(/\+/g, ' '));
    const code = result.url.match(/[?&]ms_code=([^&#]+)/);
    if (!code) return 'Microsoft sign-in did not finish. Please try again.';
    try { await finish(await api.microsoftExchange(decodeURIComponent(code[1]))); return null; }
    catch (e: any) { return e?.message ?? 'Microsoft sign-in failed.'; }
  }, [finish]);

  return <Ctx.Provider value={{ user, loading, justLoggedIn, clearJustLoggedIn: () => setJustLoggedIn(false), login, authError, clearAuthError: () => setAuthError(null), loginWithEmail, loginWithMicrosoft, logout }}>{children}</Ctx.Provider>;
};
