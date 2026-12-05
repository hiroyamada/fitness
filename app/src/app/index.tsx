import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { api, type ProgressOut } from '@/api/client';
import { Button, Card, Screen, Text } from '@/components/ui';
import { color, radius, space } from '@/theme/tokens';

/** Placeholder until onboarding + programs exist (milestones 2-3). */
const demoSession = {
  target: { load_kg: 60, rep_min: 8, rep_max: 12, target_rir: 2, sets: 3 },
  sets: [
    { load_kg: 60, reps: 12, rir: 2 },
    { load_kg: 60, reps: 12, rir: 1 },
    { load_kg: 60, reps: 12, rir: 1 },
  ],
};

export default function TodayScreen() {
  const [result, setResult] = useState<ProgressOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function runEngine() {
    setError(null);
    const { data, error: err } = await api.POST('/engine/progress', { body: demoSession });
    if (err || !data) {
      setError('Could not reach the API. Is `make api` running?');
      return;
    }
    setResult(data);
  }

  return (
    <Screen title="Upper A" subtitle="Today · Week 1">
      <Card>
        <Text variant="label" tone="muted">
          BENCH PRESS
        </Text>
        <View style={styles.row}>
          {demoSession.sets.map((s, i) => (
            <View key={i} style={styles.setPill}>
              <Text variant="number">{s.reps}</Text>
              <Text variant="caption" tone="muted">
                {s.load_kg} kg · RIR {s.rir}
              </Text>
            </View>
          ))}
        </View>
        <Button label="Finish & progress" onPress={runEngine} />
      </Card>

      {result ? (
        <Card style={{ borderColor: color.accent }}>
          <Text variant="label" tone="accent">
            NEXT SESSION
          </Text>
          <Text variant="title">{result.next.load_kg} kg</Text>
          <Text tone="muted">{result.reason}</Text>
        </Card>
      ) : null}

      {error ? (
        <Card>
          <Text style={{ color: color.danger }}>{error}</Text>
        </Card>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space.sm },
  setPill: {
    flex: 1,
    backgroundColor: color.surfaceRaised,
    borderRadius: radius.md,
    paddingVertical: space.md,
    alignItems: 'center',
    gap: space.xs,
  },
});
