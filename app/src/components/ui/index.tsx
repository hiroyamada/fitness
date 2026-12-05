import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, View, type ViewProps } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { color, radius, space } from '@/theme/tokens';

import { PressableScale } from './pressable-scale';
import { Text } from './text';

export { PressableScale, Text };

export function Screen({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return (
    <SafeAreaView edges={['top']} style={styles.screen}>
      <ScrollView contentContainerStyle={styles.content} contentInsetAdjustmentBehavior="automatic">
        <View style={styles.header}>
          {subtitle ? (
            <Text variant="label" tone="muted">
              {subtitle.toUpperCase()}
            </Text>
          ) : null}
          <Text variant="display">{title}</Text>
        </View>
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function Card({ style, ...rest }: ViewProps) {
  return <View {...rest} style={[styles.card, style]} />;
}

export function Button({ label, onPress }: { label: string; onPress?: () => void }) {
  return (
    <PressableScale haptic="medium" onPress={onPress} style={styles.button} accessibilityRole="button">
      <Text variant="body" style={{ color: color.accentText, fontWeight: '700' }}>
        {label}
      </Text>
    </PressableScale>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.bg },
  content: { padding: space.lg, gap: space.lg, paddingBottom: space.xxxl * 2 },
  header: { gap: space.xs, marginTop: space.sm, marginBottom: space.sm },
  card: {
    backgroundColor: color.surface,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: color.border,
    padding: space.lg,
    gap: space.md,
  },
  button: {
    backgroundColor: color.accent,
    borderRadius: radius.pill,
    paddingVertical: space.lg,
    alignItems: 'center',
  },
});
