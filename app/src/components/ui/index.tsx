import type { ReactNode } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, TextInput, View, type ViewProps, type ViewStyle } from 'react-native';
import Animated, { FadeIn } from 'react-native-reanimated';
import { SafeAreaView } from 'react-native-safe-area-context';

import { color, radius, space } from '@/theme/tokens';

import { PressableScale } from './pressable-scale';
import { Text } from './text';

export { PressableScale, Text };

export function Screen({
  title,
  subtitle,
  right,
  children,
  footer,
}: {
  title?: string;
  subtitle?: string;
  right?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <SafeAreaView edges={['top']} style={styles.screen}>
      <ScrollView
        contentContainerStyle={[styles.content, footer ? { paddingBottom: 140 } : null]}
        contentInsetAdjustmentBehavior="automatic"
        keyboardShouldPersistTaps="handled">
        {title ? (
          <View style={styles.headerRow}>
            <View style={styles.header}>
              {subtitle ? (
                <Text variant="label" tone="muted">
                  {subtitle.toUpperCase()}
                </Text>
              ) : null}
              <Text variant="display">{title}</Text>
            </View>
            {right}
          </View>
        ) : null}
        {children}
      </ScrollView>
      {footer ? <View style={styles.footer}>{footer}</View> : null}
    </SafeAreaView>
  );
}

export function Card({ style, ...rest }: ViewProps) {
  return <View {...rest} style={[styles.card, style]} />;
}

export function SectionHeader({ title, right }: { title: string; right?: ReactNode }) {
  return (
    <View style={styles.sectionHeader}>
      <Text variant="label" tone="muted">
        {title.toUpperCase()}
      </Text>
      {right}
    </View>
  );
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';

export function Button({
  label,
  onPress,
  variant = 'primary',
  disabled,
  loading,
  style,
  small,
}: {
  label: string;
  onPress?: () => void;
  variant?: ButtonVariant;
  disabled?: boolean;
  loading?: boolean;
  style?: ViewStyle;
  small?: boolean;
}) {
  const v = buttonVariants[variant];
  const off = disabled || loading;
  return (
    <PressableScale
      haptic={variant === 'primary' ? 'medium' : 'light'}
      onPress={off ? undefined : onPress}
      disabled={off}
      style={[
        styles.button,
        small && styles.buttonSmall,
        { backgroundColor: v.bg, borderColor: v.border, opacity: off ? 0.5 : 1 },
        style,
      ]}
      accessibilityRole="button"
      accessibilityState={{ disabled: off }}>
      {loading ? (
        <ActivityIndicator color={v.fg} />
      ) : (
        <Text variant={small ? 'label' : 'body'} style={{ color: v.fg, fontWeight: '700' }}>
          {label}
        </Text>
      )}
    </PressableScale>
  );
}

const buttonVariants: Record<ButtonVariant, { bg: string; fg: string; border: string }> = {
  primary: { bg: color.accent, fg: color.accentText, border: color.accent },
  secondary: { bg: color.surfaceRaised, fg: color.text, border: color.border },
  ghost: { bg: 'transparent', fg: color.textMuted, border: 'transparent' },
  danger: { bg: 'transparent', fg: color.danger, border: color.border },
};

export function Badge({ label, tone = 'muted' }: { label: string; tone?: 'muted' | 'accent' | 'warning' | 'success' | 'danger' }) {
  const fg = { muted: color.textMuted, accent: color.accent, warning: color.warning, success: color.success, danger: color.danger }[tone];
  return (
    <View style={[styles.badge, { borderColor: fg }]}>
      <Text variant="caption" style={{ color: fg, fontWeight: '700' }}>
        {label}
      </Text>
    </View>
  );
}

export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <View style={styles.segmented}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <PressableScale
            key={String(o.value)}
            haptic="light"
            onPress={() => onChange(o.value)}
            style={[styles.segment, on && styles.segmentOn]}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}>
            <Text variant="label" style={{ color: on ? color.accentText : color.textMuted }}>
              {o.label}
            </Text>
          </PressableScale>
        );
      })}
    </View>
  );
}

export function Stepper({
  value,
  onChange,
  min,
  max,
  step = 1,
  format = String,
}: {
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  step?: number;
  format?: (v: number) => string;
}) {
  return (
    <View style={styles.stepper}>
      <PressableScale
        onPress={() => onChange(Math.max(min, value - step))}
        style={styles.stepBtn}
        accessibilityLabel="Decrease">
        <Text variant="title">−</Text>
      </PressableScale>
      <Text variant="title" style={{ minWidth: 72, textAlign: 'center' }}>
        {format(value)}
      </Text>
      <PressableScale
        onPress={() => onChange(Math.min(max, value + step))}
        style={styles.stepBtn}
        accessibilityLabel="Increase">
        <Text variant="title">+</Text>
      </PressableScale>
    </View>
  );
}

export function Chip({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  return (
    <PressableScale onPress={onPress} style={[styles.chip, on && styles.chipOn]} accessibilityState={{ selected: on }}>
      <Text variant="label" style={{ color: on ? color.accentText : color.text }}>
        {label}
      </Text>
    </PressableScale>
  );
}

/** Multi-line text input in the app's style. */
export function TextField({
  value,
  onChangeText,
  placeholder,
  maxLength = 500,
  onSubmit,
}: {
  value: string;
  onChangeText: (v: string) => void;
  placeholder?: string;
  maxLength?: number;
  onSubmit?: () => void;
}) {
  return (
    <TextInput
      value={value}
      onChangeText={onChangeText}
      placeholder={placeholder}
      placeholderTextColor={color.textFaint}
      maxLength={maxLength}
      multiline
      submitBehavior="blurAndSubmit"
      returnKeyType="done"
      onSubmitEditing={onSubmit}
      style={styles.field}
    />
  );
}

/** A big number with a caption. A trailing unit ("3285 kg") is drawn smaller so it never wraps. */
export function Stat({ label, value }: { label: string; value: string }) {
  const m = /^(.*\d)\s+([a-z]+)$/i.exec(value);
  return (
    <View style={styles.stat}>
      <Text variant="number" numberOfLines={1}>
        {m ? m[1] : value}
        {m ? (
          <Text variant="label" tone="muted">
            {' '}
            {m[2]}
          </Text>
        ) : null}
      </Text>
      <Text variant="caption" tone="muted">
        {label}
      </Text>
    </View>
  );
}

export function Skeleton({ height = 80, style }: { height?: number; style?: ViewStyle }) {
  return <View style={[styles.skeleton, { height }, style]} />;
}

export function ErrorCard({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : 'Something went wrong';
  return (
    <Card>
      <Text style={{ color: color.danger }}>{msg}</Text>
      {onRetry ? <Button label="Retry" variant="secondary" small onPress={onRetry} /> : null}
    </Card>
  );
}

export function FadeInView({ children, delay = 0, style }: { children: ReactNode; delay?: number; style?: ViewStyle }) {
  return (
    <Animated.View entering={FadeIn.duration(250).delay(delay)} style={style}>
      {children}
    </Animated.View>
  );
}

export const ui = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  between: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.sm },
  divider: { height: StyleSheet.hairlineWidth, backgroundColor: color.border },
});

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.bg },
  content: { padding: space.lg, gap: space.lg, paddingBottom: space.xxxl * 2 },
  headerRow: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', marginTop: space.sm },
  header: { gap: space.xs, flexShrink: 1 },
  footer: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    padding: space.lg,
    paddingBottom: space.xl,
    backgroundColor: color.bg,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: color.border,
  },
  sectionHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: space.sm },
  card: {
    backgroundColor: color.surface,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: color.border,
    padding: space.lg,
    gap: space.md,
  },
  button: {
    borderRadius: radius.pill,
    borderWidth: 1,
    paddingVertical: space.lg,
    paddingHorizontal: space.xl,
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonSmall: { paddingVertical: space.sm, paddingHorizontal: space.lg },
  badge: {
    borderWidth: 1,
    borderRadius: radius.pill,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
    alignSelf: 'flex-start',
  },
  segmented: {
    flexDirection: 'row',
    backgroundColor: color.surfaceRaised,
    borderRadius: radius.pill,
    padding: 3,
    gap: 3,
  },
  segment: { flex: 1, paddingVertical: space.sm, borderRadius: radius.pill, alignItems: 'center' },
  segmentOn: { backgroundColor: color.accent },
  stepper: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  stepBtn: {
    width: 44,
    height: 44,
    borderRadius: radius.pill,
    backgroundColor: color.surfaceRaised,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chip: {
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
    borderRadius: radius.pill,
    backgroundColor: color.surfaceRaised,
    borderWidth: 1,
    borderColor: color.border,
  },
  chipOn: { backgroundColor: color.accent, borderColor: color.accent },
  stat: { flex: 1, gap: 2 },
  field: {
    minHeight: 88,
    padding: space.md,
    borderRadius: radius.md,
    backgroundColor: color.surfaceRaised,
    color: color.text,
    fontSize: 17,
    lineHeight: 22,
    textAlignVertical: 'top',
  },
  skeleton: { backgroundColor: color.surface, borderRadius: radius.lg, opacity: 0.6 },
});
