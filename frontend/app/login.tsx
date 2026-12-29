import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, Pressable, ActivityIndicator, TextInput, ScrollView, KeyboardAvoidingView, Platform } from 'react-native';
import { useRouter } from 'expo-router';
import { LinearGradient } from 'expo-linear-gradient';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import Animated, { FadeInDown } from 'react-native-reanimated';
import { VLogo } from '@/src/components/VLogo';
import { useAuth } from '@/src/AuthContext';
import { api } from '@/src/api';
import { theme } from '@/src/theme';

const PERKS = [
  { icon: 'sync', text: 'Sync your streak, history & trends across devices' },
  { icon: 'people', text: 'Manage your family plan devices' },
  { icon: 'lock-closed', text: 'Your data stays private to your account' },
] as const;

export default function Login() {
  const router = useRouter();
  const { user, login, loginWithEmail, loginWithMicrosoft, loading, authError, clearAuthError } = useAuth();
  const [busyMethod, setBusyMethod] = useState<'google' | 'microsoft' | 'email' | null>(null);
  const signingIn = busyMethod !== null;
  const [microsoftEnabled, setMicrosoftEnabled] = useState(false);
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);

  const onEmail = async () => {
    setError(null);
    if (!email.includes('@')) return setError('Please enter a valid email address.');
    if (password.length < 8) return setError('Password must be at least 8 characters.');
    setBusyMethod('email');
    try { await loginWithEmail(mode, email, password); }
    catch (e: any) {
      setError(e?.status === 404 || e?.status === 405
        ? "Email sign-in isn't switched on yet. Please use Google for now."
        : e?.message ?? 'Sign-in failed. Please try again.');
    } finally { setBusyMethod(null); }
  };

  const onMicrosoft = async () => {
    setError(null);
    setBusyMethod('microsoft');
    try { setError(await loginWithMicrosoft()); }
    finally { setBusyMethod(null); }
  };

  useEffect(() => {
    if (user) router.replace('/(tabs)');
  }, [router, user]);

  const onLogin = async () => {
    setError(null);
    clearAuthError();
    setBusyMethod('google');
    try { setError(await login()); }
    catch (e: any) { setError(e?.message ?? 'Google sign-in failed. Please try again.'); }
    finally { setBusyMethod(null); }
  };

  useEffect(() => {
    let cancelled = false;
    api.warmup();
    api.providers()
      .then((providers) => { if (!cancelled) setMicrosoftEnabled(Boolean(providers.microsoft)); })
      .catch(() => { if (!cancelled) setMicrosoftEnabled(false); });
    return () => { cancelled = true; };
  }, []);

  return (
    <View style={styles.container} testID="login-screen">
      <LinearGradient colors={theme.gradients.hero2} style={StyleSheet.absoluteFill} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} />
      <SafeAreaView style={{ flex: 1 }} edges={['top', 'bottom']}>
        {/* Scroll instead of squeezing: on tall content (two sign-in pills, the email box,
            large font sizes or the keyboard open on "Create account") the perks used to
            shrink to zero height and render underneath the sign-in pills. */}
        <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView
          contentContainerStyle={styles.scrollContent}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
          testID="login-scroll"
        >
        <View style={styles.top}>
          <VLogo size={96} />
          <Text style={styles.brand}>DevicePulse</Text>
          <Text style={styles.tagline}>Sign in to keep your device optimized</Text>
        </View>

        <View style={styles.perks}>
          {PERKS.map((p, i) => (
            <Animated.View key={i} entering={FadeInDown.delay(i * 90)} style={styles.perkRow}>
              <View style={styles.perkIcon}>
                <Ionicons name={p.icon as any} size={18} color={theme.color.brand} />
              </View>
              <Text style={styles.perkText}>{p.text}</Text>
            </Animated.View>
          ))}
        </View>

        <View style={styles.bottom}>
          <Pressable style={styles.googleBtn} onPress={onLogin} disabled={signingIn || loading} testID="google-login-button">
            {busyMethod === 'google' ? (
              <ActivityIndicator color={theme.color.onSurface} />
            ) : (
              <>
                <Ionicons name="logo-google" size={20} color="#EA4335" />
                <Text style={styles.googleText}>Continue with Google</Text>
              </>
            )}
          </Pressable>
          {microsoftEnabled ? (
            <Pressable style={styles.googleBtn} onPress={onMicrosoft} disabled={signingIn || loading} testID="microsoft-login-button">
              {busyMethod === 'microsoft' ? (
                <ActivityIndicator color={theme.color.onSurface} />
              ) : (
                <>
                  <Ionicons name="logo-microsoft" size={20} color="#00A4EF" />
                  <Text style={styles.googleText}>Continue with Microsoft</Text>
                </>
              )}
            </Pressable>
          ) : null}
          {signingIn ? (
            <Text style={styles.wakingText}>Signing in… first sign-in can take up to a minute while the service wakes up.</Text>
          ) : null}
          <View style={styles.emailBox}>
            <TextInput style={styles.input} placeholder="Email" placeholderTextColor={theme.color.onSurface3}
              autoCapitalize="none" autoComplete="email" keyboardType="email-address" value={email} onChangeText={setEmail} maxLength={254} editable={!signingIn} testID="email-input" />
            <TextInput style={styles.input} placeholder="Password (8+ characters)" placeholderTextColor={theme.color.onSurface3}
              secureTextEntry autoComplete={mode === 'login' ? 'password' : 'password-new'} value={password} onChangeText={setPassword} maxLength={128} editable={!signingIn} testID="password-input" />
            {(error ?? authError) ? <Text style={styles.error}>{error ?? authError}</Text> : null}
            <Pressable style={styles.emailBtn} onPress={onEmail} disabled={signingIn || loading} testID="email-login-button">
              {busyMethod === 'email' ? <ActivityIndicator color="#FFFFFF" /> : <Text style={styles.emailBtnText}>{mode === 'login' ? 'Sign in with email' : 'Create account'}</Text>}
            </Pressable>
            <Pressable onPress={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(null); }} hitSlop={8}>
              <Text style={styles.switchText}>{mode === 'login' ? 'New here? Create an account' : 'Already have an account? Sign in'}</Text>
            </Pressable>
          </View>
          <Text style={styles.legal}>By continuing you agree to our Terms & Privacy Policy.</Text>
          <Pressable onPress={() => router.push('/guest')} testID="guest-peek-button" hitSlop={8}>
            <Text style={styles.guestLink}>Take a quick look first →</Text>
          </Pressable>
        </View>
        </ScrollView>
        </KeyboardAvoidingView>
      </SafeAreaView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: theme.color.surface },
  scrollContent: { flexGrow: 1 },
  top: { alignItems: 'center', marginTop: theme.space.xxxl, gap: 6 },
  brand: { color: theme.color.onSurface, fontSize: 30, fontWeight: '800', letterSpacing: -0.5, marginTop: theme.space.md },
  tagline: { color: theme.color.onSurface2, fontSize: 14, textAlign: 'center' },
  perks: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: theme.space.xl, paddingVertical: theme.space.xl, gap: theme.space.md },
  perkRow: { flexDirection: 'row', alignItems: 'center', gap: 14, backgroundColor: theme.color.surface2, borderRadius: theme.radius.md, padding: theme.space.md, borderWidth: 1, borderColor: theme.color.border },
  perkIcon: { width: 40, height: 40, borderRadius: 12, backgroundColor: theme.color.brand3, alignItems: 'center', justifyContent: 'center' },
  perkText: { color: theme.color.onSurface, fontSize: 14, flex: 1, lineHeight: 19 },
  bottom: { paddingHorizontal: theme.space.xl, paddingBottom: theme.space.lg, gap: theme.space.md },
  googleBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10, height: 56, borderRadius: theme.radius.pill, backgroundColor: '#FFFFFF' },
  googleText: { color: '#1F1F1F', fontSize: 16, fontWeight: '700' },
  emailBox: { gap: 8, backgroundColor: theme.color.surface2, borderRadius: theme.radius.md, padding: theme.space.md, borderWidth: 1, borderColor: theme.color.border },
  input: { height: 46, borderRadius: 12, paddingHorizontal: 14, color: theme.color.onSurface, backgroundColor: theme.color.surface, borderWidth: 1, borderColor: theme.color.border },
  emailBtn: { height: 48, borderRadius: theme.radius.pill, backgroundColor: theme.color.brand, alignItems: 'center', justifyContent: 'center' },
  emailBtnText: { color: '#FFFFFF', fontSize: 15, fontWeight: '700' },
  switchText: { color: theme.color.onSurface2, fontSize: 12, textAlign: 'center', textDecorationLine: 'underline' },
  error: { color: '#FCA5A5', fontSize: 12 },
  wakingText: { color: theme.color.onSurface2, fontSize: 12, textAlign: 'center', lineHeight: 16 },
  legal: { color: theme.color.onSurface3, fontSize: 11, textAlign: 'center', lineHeight: 15 },
  guestLink: { color: '#ECFDF5', fontSize: 14, fontWeight: '700', textAlign: 'center', marginTop: 6 },
});
