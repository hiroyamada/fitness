import { router } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { ApiError, type Profile, type WorkoutProposal } from '@/api/client';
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
  Stepper,
  Text,
  TextField,
  ui,
} from '@/components/ui';
import { useAIStatus, useProfile, useProposeWorkout, useStartCustomSession, useUnit } from '@/lib/queries';
import { formatLoad, repRange, type Unit } from '@/lib/units';
import { uuid } from '@/lib/uuid';
import { color, space } from '@/theme/tokens';

const IDEAS = [
  'Upper body, my knee is sore',
  'Dumbbells only, full body',
  'Quick legs',
  'Back and biceps',
  'Feeling wrecked, keep it light',
];

function Close() {
  return (
    <PressableScale onPress={() => router.back()} accessibilityLabel="Close">
      <Text variant="title" tone="muted">
        ✕
      </Text>
    </PressableScale>
  );
}

function NotConnected() {
  return (
    <Card style={{ gap: space.sm }}>
      <Text variant="label" style={{ color: color.warning }}>
        CLAUDE ISN’T CONNECTED
      </Text>
      <Text tone="muted">
        On the Mac running the API, run `ant auth login` (or set ANTHROPIC_API_KEY), then restart `make api`.
      </Text>
    </Card>
  );
}

function ProposalView({ p, unit, onAgain }: { p: WorkoutProposal; unit: Unit; onAgain: () => void }) {
  const start = useStartCustomSession();
  const adjustments = p.adjustments ?? [];

  async function onStart() {
    const items = p.items.map(({ exercise_id, sets, rep_min, rep_max, rest_sec, target_rir }) => ({
      exercise_id,
      sets,
      rep_min,
      rep_max,
      rest_sec,
      target_rir,
    }));
    const s = await start.mutateAsync({ id: uuid(), name: p.name, items });
    router.replace(`/session/${s.id}`);
  }

  return (
    <FadeInView style={{ gap: space.lg }}>
      <Card style={{ borderColor: color.accent, gap: space.sm }}>
        <View style={ui.between}>
          <Text variant="title" style={{ flex: 1 }}>
            {p.name}
          </Text>
          <Badge label={`~${p.minutes} min`} tone="accent" />
        </View>
        <Text tone="muted">{p.rationale}</Text>
      </Card>

      <Card>
        {p.items.map((it, i) => (
          <View key={it.exercise_id}>
            {i > 0 ? <View style={[ui.divider, { marginBottom: space.md }]} /> : null}
            <View style={ui.between}>
              <View style={{ flex: 1, gap: 2 }}>
                <View style={ui.row}>
                  <Text numberOfLines={1} style={{ flexShrink: 1 }}>
                    {it.name}
                  </Text>
                  {!it.familiar ? <Badge label="NEW" /> : null}
                </View>
                <Text variant="caption" tone="muted">
                  {it.sets} × {repRange(it.rep_min, it.rep_max, it.is_timed)} · RIR {it.target_rir} · rest{' '}
                  {it.rest_sec}s
                </Text>
              </View>
              <Text variant="label" tone={it.load_kg == null ? 'faint' : 'default'}>
                {it.load_kg == null ? 'Calibrate' : it.load_kg === 0 ? 'BW' : formatLoad(it.load_kg, unit)}
              </Text>
            </View>
          </View>
        ))}
      </Card>

      {adjustments.length ? (
        <Card style={{ gap: space.xs }}>
          <Text variant="label" tone="muted">
            ADJUSTED BY THE APP
          </Text>
          {adjustments.map((a) => (
            <Text key={a} variant="caption" tone="muted">
              • {a}
            </Text>
          ))}
        </Card>
      ) : null}

      <Text variant="caption" tone="faint">
        Weights come from your history. This session isn’t part of your program, so it won’t change your
        targets.
      </Text>
      {start.error ? <ErrorCard error={start.error} /> : null}
      <Button label="Start workout" onPress={onStart} loading={start.isPending} />
      <Button label="Try something else" variant="ghost" onPress={onAgain} />
    </FadeInView>
  );
}

function PlanForm({ profile }: { profile: Profile }) {
  const unit = useUnit();
  const status = useAIStatus();
  const propose = useProposeWorkout();
  const [prompt, setPrompt] = useState('');
  const [minutes, setMinutes] = useState(profile.session_minutes ?? 60);

  const submit = () => propose.mutate({ prompt, minutes });
  const unavailable = propose.error instanceof ApiError && propose.error.status === 503;

  if (propose.data) {
    return (
      <Screen title="Your workout" subtitle="Planned by Claude" right={<Close />}>
        <ProposalView p={propose.data} unit={unit} onAgain={() => propose.reset()} />
      </Screen>
    );
  }

  return (
    <Screen
      title="Plan a workout"
      subtitle="Something different today"
      right={<Close />}
      footer={
        <Button
          label={propose.isPending ? 'Planning…' : 'Plan it'}
          onPress={submit}
          loading={propose.isPending}
          disabled={!prompt.trim()}
        />
      }>
      {status.data && !status.data.configured ? <NotConnected /> : null}

      <Card style={{ gap: space.md }}>
        <Text variant="label" tone="muted">
          WHAT DO YOU WANT TO DO?
        </Text>
        <TextField
          value={prompt}
          onChangeText={setPrompt}
          placeholder="e.g. Upper body, hotel gym with dumbbells, my shoulder is a bit tender"
          onSubmit={prompt.trim() ? submit : undefined}
        />
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
          {IDEAS.map((idea) => (
            <Chip key={idea} label={idea} on={prompt === idea} onPress={() => setPrompt(idea)} />
          ))}
        </View>
      </Card>

      <Card>
        <View style={ui.between}>
          <Text tone="muted">Time</Text>
          <Stepper value={minutes} min={15} max={150} step={5} format={(v) => `${v} min`} onChange={setMinutes} />
        </View>
      </Card>

      {propose.isPending ? (
        <View style={{ gap: space.md }}>
          <SectionHeader title="Picking from exercises you know" />
          <Skeleton height={80} />
          <Skeleton height={220} />
        </View>
      ) : null}
      {unavailable ? <NotConnected /> : null}
      {propose.error && !unavailable ? <ErrorCard error={propose.error} onRetry={submit} /> : null}

      <Text variant="caption" tone="faint">
        Claude picks only from exercises you have equipment for. The app checks every plan, fits it to your time
        and sets the weights from your history.
      </Text>
    </Screen>
  );
}

export default function PlanWorkoutScreen() {
  const profile = useProfile();
  if (profile.error) {
    return (
      <Screen title="Plan a workout" right={<Close />}>
        <ErrorCard error={profile.error} onRetry={() => void profile.refetch()} />
      </Screen>
    );
  }
  if (profile.isLoading) {
    return (
      <Screen title="Plan a workout" right={<Close />}>
        <Skeleton height={200} />
      </Screen>
    );
  }
  if (!profile.data) {
    return (
      <Screen title="Plan a workout" right={<Close />}>
        <Card style={{ gap: space.md }}>
          <Text>Set up your profile first so Claude knows your equipment.</Text>
          <Button label="Get started" onPress={() => router.replace('/onboarding')} />
        </Card>
      </Screen>
    );
  }
  return <PlanForm profile={profile.data} />;
}
