import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, { FadeInRight, FadeOutLeft, useAnimatedStyle, withTiming } from 'react-native-reanimated';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, Card, Text } from '@/components/ui';
import { defaultProfile, FIELD_ORDER, fields } from '@/features/profile/fields';
import { useOverview, useSaveProfile } from '@/lib/queries';
import { color, motion, radius, space } from '@/theme/tokens';

export default function Onboarding() {
  const [step, setStep] = useState(-1); // -1 = welcome
  const [profile, setProfile] = useState(defaultProfile);
  const save = useSaveProfile();
  const { data: overview } = useOverview();
  const total = FIELD_ORDER.length;
  const progress = useAnimatedStyle(() => ({
    width: withTiming(`${(Math.max(0, step + 1) / total) * 100}%`, { duration: motion.slow }),
  }));

  const key = step >= 0 ? FIELD_ORDER[step] : null;
  const field = key ? fields[key] : null;
  const last = step === total - 1;

  async function next() {
    if (!last) return setStep((s) => s + 1);
    await save.mutateAsync({ body: profile });
    router.replace('/');
  }

  return (
    <SafeAreaView style={styles.screen}>
      <View style={styles.track}>
        <Animated.View style={[styles.bar, progress]} />
      </View>

      <View style={styles.body}>
        {step === -1 ? (
          <Animated.View key="welcome" entering={FadeInRight.duration(250)} style={{ gap: space.lg }}>
            <Text variant="display">Let&apos;s build{'\n'}your program.</Text>
            <Text tone="muted">
              A few questions, then Overload generates a split and adapts every session to how you
              actually perform.
            </Text>
            {overview && overview.sessions_total > 0 ? (
              <Card style={{ borderColor: color.accent }}>
                <Text variant="label" tone="accent">
                  HISTORY FOUND
                </Text>
                <Text>
                  {overview.sessions_total} past workouts imported. Your program will reuse the
                  exercises you know and start from your current weights.
                </Text>
              </Card>
            ) : null}
          </Animated.View>
        ) : field ? (
          <Animated.View
            key={key}
            entering={FadeInRight.duration(250)}
            exiting={FadeOutLeft.duration(150)}
            style={{ gap: space.xl }}>
            <View style={{ gap: space.sm }}>
              <Text variant="label" tone="muted">
                {step + 1} OF {total}
              </Text>
              <Text variant="display">{field.title}</Text>
              <Text tone="muted">{field.hint}</Text>
            </View>
            <field.Field value={profile} onChange={setProfile} />
          </Animated.View>
        ) : null}
      </View>

      <View style={styles.footer}>
        {save.error ? <Text style={{ color: color.danger }}>{save.error.message}</Text> : null}
        <Button
          label={step === -1 ? 'Get started' : last ? 'Build my program' : 'Continue'}
          onPress={next}
          loading={save.isPending}
        />
        {step >= 0 ? (
          <Button label="Back" variant="ghost" onPress={() => setStep((s) => s - 1)} />
        ) : null}
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.bg },
  track: { height: 4, marginHorizontal: space.lg, marginTop: space.md, backgroundColor: color.surfaceRaised, borderRadius: radius.pill },
  bar: { height: 4, backgroundColor: color.accent, borderRadius: radius.pill },
  body: { flex: 1, padding: space.xl, justifyContent: 'center' },
  footer: { padding: space.lg, gap: space.sm },
});
