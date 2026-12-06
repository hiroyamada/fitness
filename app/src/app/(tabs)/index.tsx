import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { Readiness } from '@/api/client';
import {
  Badge,
  Button,
  Card,
  Chip,
  ErrorCard,
  FadeInView,
  PressableScale,
  Screen,
  SectionHeader,
  Skeleton,
  Text,
  ui,
} from '@/components/ui';
import { formatLoad, repRange } from '@/lib/units';
import { useProfile, useProgram, useStartSession, useToday, useUnit } from '@/lib/queries';
import { uuid } from '@/lib/uuid';
import { color, radius, space } from '@/theme/tokens';

const READINESS: { key: keyof Readiness; label: string; low: string; high: string }[] = [
  { key: 'sleep', label: 'Sleep', low: 'Awful', high: 'Great' },
  { key: 'stress', label: 'Stress', low: 'Calm', high: 'Frazzled' },
  { key: 'soreness', label: 'Soreness', low: 'Fresh', high: 'Wrecked' },
];

/** Entry point for a one-off, AI-planned session. */
function PlanSomethingElse() {
  return (
    <PressableScale haptic="light" onPress={() => router.push('/plan-workout')} accessibilityLabel="Plan a custom workout">
      <Card style={{ gap: space.xs }}>
        <View style={ui.between}>
          <Text variant="label">Something different today?</Text>
          <Text variant="label" tone="accent">
            Plan it →
          </Text>
        </View>
        <Text variant="caption" tone="muted">
          Describe it (short on time, sore knee, dumbbells only) and get a workout built from your exercises.
        </Text>
      </Card>
    </PressableScale>
  );
}

export default function TodayScreen() {
  const profile = useProfile();
  const today = useToday();
  const unit = useUnit();
  const program = useProgram();
  const start = useStartSession();
  const [readiness, setReadiness] = useState<Partial<Readiness>>({});
  const [pickedDayId, setPickedDayId] = useState<number | null>(null);

  if (profile.isLoading || today.isLoading) {
    return (
      <Screen title="Today">
        <Skeleton height={220} />
        <Skeleton height={160} />
      </Screen>
    );
  }
  if (profile.error || today.error) {
    return (
      <Screen title="Today">
        <ErrorCard error={profile.error ?? today.error} onRetry={() => void today.refetch()} />
      </Screen>
    );
  }

  if (!profile.data) {
    return (
      <Screen title="Overload" subtitle="Welcome">
        <Card style={{ borderColor: color.accent, gap: space.lg }}>
          <Text variant="title">Set up your program</Text>
          <Text tone="muted">Answer six questions and get a program that adapts every session.</Text>
          <Button label="Get started" onPress={() => router.push('/onboarding')} />
        </Card>
      </Screen>
    );
  }

  const t = today.data!;
  if (t.active_session_id) {
    return (
      <Screen title="In progress" subtitle="Today">
        <Card style={{ borderColor: color.accent, gap: space.lg }}>
          <Text variant="title">You have a workout going</Text>
          <Button label="Resume workout" onPress={() => router.push(`/session/${t.active_session_id}`)} />
        </Card>
      </Screen>
    );
  }

  // Any day of the plan can be done today; finished ones are marked and can be repeated.
  const days = program.data?.days ?? [];
  const day = days.find((d) => d.id === pickedDayId) ?? t.day;
  const dayPicker =
    days.length > 1 ? (
      <View style={styles.days}>
        {days.map((d) => (
          <Chip
            key={d.id}
            label={d.done_this_week ? `\u2713 ${d.name}` : d.name}
            on={d.id === day?.id}
            onPress={() => setPickedDayId(d.id)}
          />
        ))}
      </View>
    ) : null;
  if (!day) {
    return (
      <Screen title="Week done" subtitle={`Week ${t.week ?? '—'}`}>
        <Card>
          <Text>All workouts for this week are complete. Rest up, or pick a day to repeat.</Text>
        </Card>
        {dayPicker}
        <PlanSomethingElse />
      </Screen>
    );
  }

  const complete = READINESS.every((r) => readiness[r.key] != null);
  async function onStart() {
    const s = await start.mutateAsync({
      id: uuid(),
      program_day_id: day!.id,
      readiness: complete ? (readiness as Readiness) : null,
    });
    router.push(`/session/${s.id}`);
  }

  return (
    <Screen
      title={day.name}
      subtitle={`Week ${t.week} · ${t.adaptive_volume ? `Mesocycle ${t.mesocycle}` : (t.program_name ?? 'Your plan')}`}
      right={t.is_deload_week ? <Badge label="DELOAD" tone="warning" /> : null}
      footer={
        <View style={{ gap: space.sm }}>
          {start.error ? <Text style={{ color: color.danger }}>{start.error.message}</Text> : null}
          <Button label={complete ? 'Start workout' : 'Start without check-in'} onPress={onStart} loading={start.isPending} />
        </View>
      }>
      {dayPicker}
      {days.find((d) => d.id === day.id)?.done_this_week ? (
        <Text variant="caption" tone="faint">
          Already done this week. Repeating it still updates your weights; the week moves on once every day is done.
        </Text>
      ) : null}

      <FadeInView key={day.id}>
        <Card>
          <View style={ui.between}>
            <Text variant="label" tone="muted">
              {day.exercises.length} EXERCISES
            </Text>
            <Text variant="label" tone="muted">
              {day.exercises.reduce((n, e) => n + e.sets, 0)} SETS
            </Text>
          </View>
          {day.exercises.map((e, i) => (
            <View key={e.id}>
              {i > 0 ? <View style={[ui.divider, { marginBottom: space.md }]} /> : null}
              <PressableScale haptic="none" onPress={() => router.push(`/exercise/${e.exercise.id}?pe=${e.id}`)}>
                <View style={ui.between}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text numberOfLines={1}>{e.exercise.name}</Text>
                    <Text variant="caption" tone="muted">
                      {e.sets} × {repRange(e.rep_min, e.rep_max, e.exercise.is_timed)} · RIR {e.target_rir}
                    </Text>
                    {e.notes ? (
                      <Text variant="caption" tone="faint" numberOfLines={2}>
                        {e.notes}
                      </Text>
                    ) : null}
                  </View>
                  <Text variant="label" tone={e.load_kg == null ? 'faint' : 'default'}>
                    {e.load_kg == null ? 'Calibrate' : e.load_kg === 0 ? 'BW' : formatLoad(e.load_kg, unit)}
                  </Text>
                </View>
              </PressableScale>
            </View>
          ))}
        </Card>
      </FadeInView>

      <SectionHeader title="Check-in" right={<Text variant="caption" tone="faint">optional</Text>} />
      <FadeInView delay={80}>
        <Card style={{ gap: space.lg }}>
          {READINESS.map((r) => (
            <View key={r.key} style={{ gap: space.sm }}>
              <View style={ui.between}>
                <Text variant="label">{r.label}</Text>
                <Text variant="caption" tone="faint">
                  {r.low} → {r.high}
                </Text>
              </View>
              <View style={styles.pills}>
                {[1, 2, 3, 4, 5].map((n) => {
                  const on = readiness[r.key] === n;
                  return (
                    <PressableScale
                      key={n}
                      haptic="light"
                      onPress={() => setReadiness((cur) => ({ ...cur, [r.key]: n }))}
                      style={[styles.pill, on && styles.pillOn]}
                      accessibilityLabel={`${r.label} ${n}`}>
                      <Text variant="label" style={{ color: on ? color.accentText : color.textMuted }}>
                        {n}
                      </Text>
                    </PressableScale>
                  );
                })}
              </View>
            </View>
          ))}
          <Text variant="caption" tone="faint">
            Low readiness trims sets and adds a rep in reserve. It never adds work.
          </Text>
        </Card>
      </FadeInView>

      <FadeInView delay={160}>
        <PlanSomethingElse />
      </FadeInView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  pills: { flexDirection: 'row', gap: space.sm },
  days: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: {
    flex: 1,
    height: 40,
    borderRadius: radius.md,
    backgroundColor: color.surfaceRaised,
    alignItems: 'center',
    justifyContent: 'center',
  },
  pillOn: { backgroundColor: color.accent },
});
