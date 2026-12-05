import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { View } from 'react-native';

import type { Exercise, ProgramExercise } from '@/api/client';
import { LineChart } from '@/components/charts';
import {
  Badge,
  Button,
  Card,
  Chip,
  ErrorCard,
  PressableScale,
  Screen,
  SectionHeader,
  Skeleton,
  Stepper,
  Text,
  TextField,
  ui,
} from '@/components/ui';
import { NumPad, type NumPadRequest } from '@/features/logger/NumPad';
import {
  useAIStatus,
  useE1rm,
  useExercise,
  useExerciseHistory,
  useExercises,
  usePatchProgramExercise,
  useProgram,
  useSwapSuggestions,
  useUnit,
} from '@/lib/queries';
import { formatLoad, fromDisplay, muscleLabel, num, repRange, stepFor, toDisplay, type Unit } from '@/lib/units';
import { color, space } from '@/theme/tokens';

function TargetCard({ slot, ex, unit }: { slot: ProgramExercise; ex: Exercise; unit: Unit }) {
  const patch = usePatchProgramExercise();
  const [draft, setDraft] = useState({ sets: slot.sets, rep_min: slot.rep_min, rep_max: slot.rep_max });
  const [swapOpen, setSwapOpen] = useState(false);
  const [pad, setPad] = useState<NumPadRequest | null>(null);
  const alternatives = useExercises(swapOpen ? ex.pattern : undefined);
  const ai = useAIStatus();
  const suggest = useSwapSuggestions();
  const [reason, setReason] = useState('');
  const swapTo = (exerciseId: string) =>
    patch.mutate(
      { id: slot.id, exercise_id: exerciseId },
      { onSuccess: () => router.replace(`/exercise/${exerciseId}?pe=${slot.id}`) },
    );
  const width = slot.rep_max - slot.rep_min;
  const dirty = draft.sets !== slot.sets || draft.rep_min !== slot.rep_min || draft.rep_max !== slot.rep_max;

  return (
    <Card style={{ borderColor: color.accent }}>
      <View style={ui.between}>
        <Text variant="label" tone="accent">
          CURRENT TARGET
        </Text>
        <Badge
          label={slot.load_kg == null ? 'CALIBRATE' : slot.load_kg === 0 ? 'BODYWEIGHT' : formatLoad(slot.load_kg, unit)}
          tone="accent"
        />
      </View>
      <View style={ui.between}>
        <Text tone="muted">Sets</Text>
        <Stepper value={draft.sets} min={1} max={10} onChange={(sets) => setDraft({ ...draft, sets })} />
      </View>
      <View style={ui.between}>
        <Text tone="muted">Rep range</Text>
        <Stepper
          value={draft.rep_min}
          min={1}
          max={60}
          format={(v) => repRange(v, v + width, ex.is_timed)}
          onChange={(rep_min) => setDraft({ ...draft, rep_min, rep_max: rep_min + width })}
        />
      </View>
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        {slot.load_kg !== 0 ? (
          <Button
            label="Set weight"
            variant="secondary"
            small
            style={{ flex: 1 }}
            onPress={() =>
              setPad({
                title: 'Target weight',
                value: Number(num(toDisplay(slot.load_kg ?? 0, unit), 2)),
                suffix: unit,
                step: stepFor(ex.load_increment_kg, unit),
                decimals: true,
                onDone: (v) => patch.mutate({ id: slot.id, load_kg: fromDisplay(v, unit) }),
              })
            }
          />
        ) : null}
        <Button
          label={swapOpen ? 'Cancel swap' : 'Swap exercise'}
          variant="secondary"
          small
          style={{ flex: 1 }}
          onPress={() => setSwapOpen((o) => !o)}
        />
      </View>
      {dirty ? (
        <Button label="Save target" loading={patch.isPending} onPress={() => patch.mutate({ id: slot.id, ...draft })} />
      ) : null}
      {swapOpen ? (
        <View style={{ gap: space.md }}>
          {ai.data?.configured ? (
            <View style={{ gap: space.sm }}>
              <Text variant="label" tone="muted">
                WHY SWAP?
              </Text>
              <TextField
                value={reason}
                onChangeText={setReason}
                placeholder="e.g. hurts my shoulder, machine is always taken"
                maxLength={300}
              />
              <Button
                label="Suggest swaps"
                variant="secondary"
                small
                loading={suggest.isPending}
                onPress={() => suggest.mutate({ id: slot.id, reason })}
              />
              {suggest.error ? <Text style={{ color: color.danger }}>{suggest.error.message}</Text> : null}
              {suggest.data?.suggestions.length === 0 ? (
                <Text variant="caption" tone="faint">
                  No alternatives with your equipment.
                </Text>
              ) : null}
              {(suggest.data?.suggestions ?? []).map((sg) => (
                <PressableScale key={sg.exercise_id} onPress={() => swapTo(sg.exercise_id)}>
                  <Card style={{ gap: 2, backgroundColor: color.surfaceRaised }}>
                    <View style={ui.between}>
                      <Text style={{ flex: 1 }} numberOfLines={1}>
                        {sg.name}
                      </Text>
                      {!sg.familiar ? <Badge label="NEW" /> : null}
                    </View>
                    <Text variant="caption" tone="muted">
                      {sg.reason}
                    </Text>
                  </Card>
                </PressableScale>
              ))}
            </View>
          ) : null}
          <Text variant="caption" tone="faint">
            {ai.data?.configured ? 'Or pick any same-pattern exercise. ' : 'Same movement pattern. '}
            Swapping resets the weight so the first session calibrates it.
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
            {(alternatives.data ?? [])
              .filter((a) => a.id !== ex.id)
              .map((a) => (
                <Chip key={a.id} label={a.name} on={false} onPress={() => swapTo(a.id)} />
              ))}
          </View>
        </View>
      ) : null}
      {patch.error ? <Text style={{ color: color.danger }}>{patch.error.message}</Text> : null}
      <NumPad req={pad} onClose={() => setPad(null)} />
    </Card>
  );
}

export default function ExerciseScreen() {
  const { id, pe } = useLocalSearchParams<{ id: string; pe?: string }>();
  const unit = useUnit();
  const exercise = useExercise(id);
  const series = useE1rm(id);
  const history = useExerciseHistory(id);
  const program = useProgram();

  const slot = useMemo(
    () => program.data?.days.flatMap((d) => d.exercises).find((e) => String(e.id) === pe),
    [program.data, pe],
  );

  if (exercise.error) {
    return (
      <Screen title="Exercise">
        <ErrorCard error={exercise.error} />
      </Screen>
    );
  }
  const ex = exercise.data;
  const values = (series.data ?? []).map((p) => p.e1rm_kg);
  const best = values.length ? Math.max(...values) : null;

  return (
    <Screen
      title={ex?.name ?? ' '}
      subtitle={ex ? `${muscleLabel(ex.primary_muscle)} · ${ex.equipment}` : undefined}
      right={
        <PressableScale onPress={() => router.back()} accessibilityLabel="Back">
          <Text variant="title" tone="muted">
            ✕
          </Text>
        </PressableScale>
      }>
      {!ex ? <Skeleton height={200} /> : null}

      {slot && ex ? (
        <TargetCard key={`${slot.id}:${slot.exercise.id}:${slot.sets}:${slot.rep_min}:${slot.rep_max}`} slot={slot} ex={ex} unit={unit} />
      ) : null}

      <SectionHeader
        title="Estimated 1RM"
        right={best ? <Text variant="label" tone="muted">best {formatLoad(best, unit)}</Text> : null}
      />
      <Card>
        {series.isLoading ? (
          <Skeleton height={160} />
        ) : (
          <LineChart values={values.map((v) => toDisplay(v, unit))} format={(v) => `${num(v)} ${unit}`} />
        )}
      </Card>

      <SectionHeader title="Recent sessions" />
      {history.isLoading ? <Skeleton height={120} /> : null}
      {(history.data ?? []).map((h) => (
        <Card key={h.session_id} style={{ gap: space.xs }}>
          <View style={ui.between}>
            <Text variant="label">
              {new Date(h.date).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}
            </Text>
            {h.best_e1rm_kg > 0 ? (
              <Text variant="caption" tone="muted">
                e1RM {formatLoad(h.best_e1rm_kg, unit)}
              </Text>
            ) : null}
          </View>
          <Text tone="muted" style={{ fontVariant: ['tabular-nums'] }}>
            {h.sets
              .filter((s) => s.set_type !== 'warmup')
              .map(
                (s) =>
                  `${s.load_kg > 0 ? formatLoad(s.load_kg, unit, false) + '×' : ''}${s.reps}${ex?.is_timed ? 's' : ''}${
                    s.set_type === 'drop' ? ' (drop)' : ''
                  }${s.side ? ` ${s.side[0].toUpperCase()}` : ''}`,
              )
              .join('   ')}
          </Text>
        </Card>
      ))}
      {history.data?.length === 0 ? (
        <Card>
          <Text tone="faint">No history yet.</Text>
        </Card>
      ) : null}
    </Screen>
  );
}
