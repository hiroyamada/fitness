import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type ReactNode } from 'react';
import { KeyboardAvoidingView, Platform, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { onUnauthorized } from '@/api/client';
import { Button, Text } from '@/components/ui';
import { keys, useAuthStatus, useLogin } from '@/lib/queries';
import { color, radius, space } from '@/theme/tokens';

/**
 * Shows the sign-in screen only when the server says a login is needed and we don't have one.
 * If the status check fails (offline in the gym), the app carries on: the logger works from
 * local state and the outbox syncs once there's a connection.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const status = useAuthStatus();

  useEffect(() => onUnauthorized(() => void qc.invalidateQueries({ queryKey: keys.auth })), [qc]);

  if (status.isPending) return <View style={styles.screen} />;
  if (status.data?.required && !status.data.signed_in) return <SignIn configured={status.data.configured} />;
  return children;
}

function SignIn({ configured }: { configured: boolean }) {
  const [password, setPassword] = useState('');
  const login = useLogin();
  const error = !login.error
    ? null
    : (login.error as { status?: number }).status === 401
      ? 'Wrong password.'
      : login.error.message;

  function submit() {
    if (password && !login.isPending) login.mutate(password);
  }

  return (
    <SafeAreaView style={styles.screen}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={styles.body}>
        <Text variant="display">Overload</Text>
        {configured ? (
          <>
            <TextInput
              value={password}
              onChangeText={setPassword}
              placeholder="Password"
              placeholderTextColor={color.textFaint}
              secureTextEntry
              autoFocus
              autoCapitalize="none"
              autoComplete="current-password"
              textContentType="password"
              returnKeyType="go"
              onSubmitEditing={submit}
              style={styles.input}
            />
            {error ? (
              <Text variant="caption" style={{ color: color.danger }}>
                {error}
              </Text>
            ) : null}
            <Button label="Sign in" onPress={submit} loading={login.isPending} />
          </>
        ) : (
          <Text variant="body" tone="muted">
            Sign-in isn&apos;t set up on the server yet: set OVERLOAD_PASSWORD and redeploy.
          </Text>
        )}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.bg },
  body: {
    flex: 1,
    justifyContent: 'center',
    padding: space.xl,
    gap: space.lg,
    maxWidth: 420,
    width: '100%',
    alignSelf: 'center',
  },
  input: {
    height: 52,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    backgroundColor: color.surfaceRaised,
    color: color.text,
    fontSize: 17,
  },
});
