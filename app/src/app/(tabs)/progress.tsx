import { router } from 'expo-router';
import { useMemo } from 'react';
import { View } from 'react-native';

import { BarRow, Sparkline } from '@/components/charts';
import { Card, ErrorCard, FadeInView, PressableScale, Screen, SectionHeader, Skeleton, Stat, Text, ui } from '@/components/ui';
import { MonthCalendar } from '@/features/progress/MonthCalendar';
import { useOverview, useSessions, useUnit, useVolume } from '@/lib/queries';
import { formatLoad, formatVolume, muscleLabel, relativeDay } from '@/lib/units';
import { color, space } from '@/theme/tokens';

export default function ProgressScreen() {
  const overview = useOverview();
  const volume = useVolume(5);
  const sessions = useSessions();
  const unit = useUnit();

  const muscles = useMemo(() => {
    const pts = volume.data ?? [];
    const weeks = [...new Set(pts.map((p) => p.week_start))].sort();
    const current = weeks[weeks.length - 1];
    const prior = weeks.slice(0, -1);
    const by = new Map<string, { now: number; avg: number }>();
    for (const p of pts) {
      const m = by.get(p.muscle) ?? { now: 0, avg: 0 };
      if (p.week_start === current) m.now += p.sets;
      else if (prior.length) m.avg += p.sets / prior.length;
      by.set(p.muscle, m);
    }
    return [...by.entries()]
      .filter(([m]) => m !== 'other')
      .sort((a, b) => b[1].now - a[1].now || b[1].avg - a[1].avg);
  }, [volume.data]);
  const maxSets = Math.max(1, ...muscles.map(([, v]) => Math.max(v.now, v.avg)));

  if (overview.isLoading) {
    return (
      <Screen title="Progress">
        <Skeleton height={90} />
        <Skeleton height={260} />
      </Screen>
    );
  }
  if (overview.error) {
    return (
      <Screen title="Progress">
        <ErrorCard error={overview.error} onRetry={() => void overview.refetch()} />
      </Screen>
    );
  }
  const o = overview.data!;

  return (
    <Screen title="Progress" subtitle={o.first_session ? `Since ${new Date(o.first_session).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })}` : undefined}>
      <FadeInView>
        <Card>
          <View style={ui.row}>
            <Stat label="Workouts" value={String(o.sessions_total)} />
            <Stat label="This week" value={String(o.sessions_this_week)} />
            <Stat label="Week streak" value={String(o.streak_weeks)} />
          </View>
        </Card>
      </FadeInView>

      <SectionHeader title="Calendar" />
      <FadeInView delay={30}>
        <MonthCalendar />
      </FadeInView>

      <SectionHeader title="Weekly sets per muscle" right={<Text variant="caption" tone="faint">bar = this week · line = 4-wk avg</Text>} />
      <FadeInView delay={60}>
        <Card style={{ gap: space.lg }}>
          {muscles.length === 0 ? <Text tone="faint">No sets logged recently.</Text> : null}
          {muscles.map(([m, v]) => (
            <BarRow key={m} label={muscleLabel(m)} value={v.now} marker={v.avg} max={maxSets} />
          ))}
        </Card>
      </FadeInView>

      <SectionHeader title="Key lifts · est. 1RM" />
      <FadeInView delay={120}>
        <Card style={{ gap: 0, paddingVertical: space.sm }}>
          {o.top_lifts.map((l, i) => (
            <PressableScale key={l.exercise_id} haptic="none" onPress={() => router.push(`/exercise/${l.exercise_id}`)}>
              {i > 0 ? <View style={ui.divider} /> : null}
              <View style={[ui.between, { paddingVertical: space.md }]}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text numberOfLines={1}>{l.name}</Text>
                  <Text variant="caption" tone="muted">
                    {formatLoad(l.latest_e1rm_kg, unit)}
                    {l.change_4w_kg != null ? (
                      <Text
                        variant="caption"
                        style={{
                          color: l.change_4w_kg > 0 ? color.success : l.change_4w_kg < 0 ? color.danger : color.textMuted,
                        }}>
                        {'  '}
                        {l.change_4w_kg > 0 ? '▲ ' : l.change_4w_kg < 0 ? '▼ ' : '– '}
                        {formatLoad(Math.abs(l.change_4w_kg), unit)} / 4 wk
                      </Text>
                    ) : null}
                  </Text>
                </View>
                <Sparkline values={l.sparkline} up={l.change_4w_kg != null ? l.change_4w_kg > 0 : undefined} />
              </View>
            </PressableScale>
          ))}
        </Card>
      </FadeInView>

      <SectionHeader title="History" />
      <Card style={{ gap: 0, paddingVertical: space.sm }}>
        {(sessions.data ?? []).slice(0, 20).map((s, i) => (
          <PressableScale key={s.id} haptic="none" onPress={() => router.push(`/history/${s.id}`)}>
            {i > 0 ? <View style={ui.divider} /> : null}
            <View style={[ui.between, { paddingVertical: space.md }]}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text>{s.name}</Text>
                <Text variant="caption" tone="muted">
                  {relativeDay(s.started_at)} · {s.exercise_count} exercises · {s.set_count} sets
                </Text>
              </View>
              <Text variant="label" tone="muted">
                {formatVolume(s.volume_kg, unit)}
              </Text>
            </View>
          </PressableScale>
        ))}
      </Card>
    </Screen>
  );
}
