import { router, useLocalSearchParams } from 'expo-router';
import { useMemo } from 'react';
import { View } from 'react-native';

import { Card, ErrorCard, PressableScale, Screen, Skeleton, Stat, Text, ui } from '@/components/ui';
import { useExercises, useSession, useUnit } from '@/lib/queries';
import { formatDuration, formatLoad, formatVolume } from '@/lib/units';
import { space } from '@/theme/tokens';

export default function SessionDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const session = useSession(id);
  const exercises = useExercises();
  const unit = useUnit();

  const groups = useMemo(() => {
    const s = session.data;
    if (!s) return [];
    const by = new Map<number, typeof s.sets>();
    for (const set of s.sets) by.set(set.exercise_order, [...(by.get(set.exercise_order) ?? []), set]);
    return [...by.entries()].sort((a, b) => a[0] - b[0]).map(([, sets]) => sets);
  }, [session.data]);
  const names = useMemo(() => new Map((exercises.data ?? []).map((e) => [e.id, e])), [exercises.data]);

  if (session.error) {
    return (
      <Screen title="Workout">
        <ErrorCard error={session.error} />
      </Screen>
    );
  }
  const s = session.data;
  const working = s?.sets.filter((x) => x.set_type !== 'warmup') ?? [];
  const duration = s?.finished_at ? (new Date(s.finished_at).getTime() - new Date(s.started_at).getTime()) / 1000 : 0;

  return (
    <Screen
      title={s?.name ?? ' '}
      subtitle={s ? new Date(s.started_at).toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric', year: 'numeric' }) : undefined}
      right={
        <PressableScale onPress={() => router.back()} accessibilityLabel="Back">
          <Text variant="title" tone="muted">
            ✕
          </Text>
        </PressableScale>
      }>
      {!s ? <Skeleton height={300} /> : null}
      {s ? (
        <Card>
          <View style={ui.row}>
            <Stat label="Duration" value={formatDuration(duration)} />
            <Stat label="Sets" value={String(working.length)} />
            <Stat label="Volume" value={formatVolume(working.reduce((v, x) => v + x.load_kg * x.reps, 0), unit)} />
          </View>
          {s.source === 'push' ? (
            <Text variant="caption" tone="faint">
              Imported from PUSH
            </Text>
          ) : null}
        </Card>
      ) : null}
      {groups.map((sets) => {
        const ex = names.get(sets[0].exercise_id);
        return (
          <PressableScale key={sets[0].exercise_order} haptic="none" onPress={() => router.push(`/exercise/${sets[0].exercise_id}`)}>
            <Card style={{ gap: space.xs }}>
              <Text style={{ fontWeight: '700' }}>{ex?.name ?? sets[0].exercise_id}</Text>
              {sets.map((x, i) => (
                <View key={x.id} style={ui.between}>
                  <Text variant="caption" tone="muted">
                    {x.set_type === 'drop' ? 'Drop' : `Set ${i + 1}`}
                    {x.side ? ` · ${x.side}` : ''}
                  </Text>
                  <Text variant="label" style={{ fontVariant: ['tabular-nums'] }}>
                    {x.load_kg > 0 ? `${formatLoad(x.load_kg, unit)} × ` : ''}
                    {x.reps}
                    {ex?.is_timed ? 's' : ''}
                  </Text>
                </View>
              ))}
            </Card>
          </PressableScale>
        );
      })}
    </Screen>
  );
}
