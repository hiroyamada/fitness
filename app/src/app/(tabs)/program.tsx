import { router } from 'expo-router';
import { View } from 'react-native';

import { Badge, Button, Card, ErrorCard, FadeInView, PressableScale, Screen, Skeleton, Text, ui } from '@/components/ui';
import type { Program } from '@/api/client';
import { useProgram, useUnit } from '@/lib/queries';
import { formatLoad, repRange } from '@/lib/units';
import { color, radius, space } from '@/theme/tokens';

const SPLIT_LABEL: Record<string, string> = {
  full_body: 'Full body',
  upper_lower: 'Upper / Lower',
  ppl_upper_lower: 'PPL + Upper / Lower',
  ppl: 'Push / Pull / Legs',
};

function MesocycleCard({ p }: { p: Program }) {
  return (
    <Card>
      <View style={ui.between}>
        <Text variant="label" tone="muted">
          MESOCYCLE {p.mesocycle}
        </Text>
        {p.is_deload_week ? <Badge label="DELOAD WEEK" tone="warning" /> : null}
      </View>
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        {Array.from({ length: p.weeks_per_mesocycle }, (_, i) => i + 1).map((w) => {
          const isDeload = w === p.weeks_per_mesocycle;
          const state = w < p.current_week ? 'done' : w === p.current_week ? 'now' : 'next';
          return (
            <View key={w} style={{ flex: 1, gap: 6, alignItems: 'center' }}>
              <View
                style={{
                  height: 6,
                  alignSelf: 'stretch',
                  borderRadius: radius.pill,
                  backgroundColor: state === 'done' ? color.accent : state === 'now' ? color.text : color.surfaceRaised,
                }}
              />
              <Text variant="caption" tone={state === 'now' ? 'default' : 'faint'}>
                {isDeload ? 'DL' : `W${w}`}
              </Text>
            </View>
          );
        })}
      </View>
      <Text variant="caption" tone="faint">
        Volume rises week to week while you recover; week {p.weeks_per_mesocycle} is a deload.
      </Text>
    </Card>
  );
}

function WrittenPlanCard({ p }: { p: Program }) {
  return (
    <Card style={{ gap: space.sm }}>
      <View style={ui.between}>
        <Text variant="label" tone="muted">
          THIS WEEK · {p.days.filter((d) => d.done_this_week).length}/{p.days.length} DONE
        </Text>
        <Badge label="YOUR PLAN" />
      </View>
      {(p.notes ?? '')
        .split('\n')
        .filter((line) => line.trim())
        .map((line) => (
          <Text key={line} tone="muted">
            {line}
          </Text>
        ))}
      <Text variant="caption" tone="faint">
        Sets stay as written. Weight or reps go up after a session once you hit the top of the range. Checks reset every Monday.
      </Text>
    </Card>
  );
}

export default function ProgramScreen() {
  const { data: p, isLoading, error, refetch } = useProgram();
  const unit = useUnit();

  if (isLoading) {
    return (
      <Screen title="Program">
        <Skeleton height={80} />
        <Skeleton height={240} />
      </Screen>
    );
  }
  if (error) {
    return (
      <Screen title="Program">
        <ErrorCard error={error} onRetry={() => void refetch()} />
      </Screen>
    );
  }
  if (!p) {
    return (
      <Screen title="Program">
        <Card>
          <Text tone="muted">No program yet.</Text>
          <Button label="Set up" onPress={() => router.push('/onboarding')} />
        </Card>
      </Screen>
    );
  }

  return (
    <Screen title="Program" subtitle={p.name ?? SPLIT_LABEL[p.split] ?? p.split}>
      {p.adaptive_volume ? <MesocycleCard p={p} /> : <WrittenPlanCard p={p} />}

      {p.days.map((d, di) => (
        <FadeInView key={d.id} delay={di * 50}>
          <Card style={d.done_this_week ? { opacity: 0.65 } : undefined}>
            <View style={ui.between}>
              <Text variant="title">{d.name}</Text>
              {d.done_this_week ? <Badge label="DONE" tone="success" /> : null}
            </View>
            {d.exercises.map((e) => (
              <PressableScale key={e.id} haptic="none" onPress={() => router.push(`/exercise/${e.exercise.id}?pe=${e.id}`)}>
                <View style={[ui.between, { paddingVertical: 4 }]}>
                  <View style={{ flex: 1 }}>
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
            ))}
          </Card>
        </FadeInView>
      ))}
    </Screen>
  );
}
