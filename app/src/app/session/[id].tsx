import { useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, ErrorCard, PressableScale, Skeleton, Text, ui } from '@/components/ui';
import { ExerciseCard } from '@/features/logger/ExerciseCard';
import { ExercisePicker, type PickRequest } from '@/features/logger/ExercisePicker';
import { NumPad, type NumPadRequest } from '@/features/logger/NumPad';
import { RestTimer } from '@/features/logger/RestTimer';
import { progressOf } from '@/features/logger/state';
import { clearLoggerState, useLogger } from '@/features/logger/useLogger';
import { confirm } from '@/lib/confirm';
import { keys, useDiscardSession, useReplaceItem, useSession, useUnit } from '@/lib/queries';
import { formatDuration } from '@/lib/units';
import { drain } from '@/sync/outbox';
import { color, radius, space } from '@/theme/tokens';

function Elapsed({ since }: { since: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <Text variant="label" tone="muted" style={{ fontVariant: ['tabular-nums'] }}>
      {formatDuration((now - new Date(since).getTime()) / 1000)}
    </Text>
  );
}

export default function LoggerScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const session = useSession(id);
  const unit = useUnit();
  const qc = useQueryClient();
  const discard = useDiscardSession();
  const { state, pending, edit, toggle, addSet, removeRow, setRest, swapItem } = useLogger(session.data);
  const { mutateAsync: replaceAsync } = useReplaceItem();
  const [pad, setPad] = useState<NumPadRequest | null>(null);
  const [picking, setPicking] = useState<PickRequest | null>(null);
  const [replaceError, setReplaceError] = useState<string | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [finishError, setFinishError] = useState<string | null>(null);

  // A finished session opened here (deep link / back nav) goes to its summary.
  useEffect(() => {
    if (session.data?.finished_at) router.replace(`/summary/${id}`);
  }, [session.data?.finished_at, id]);

  const onRemove = useCallback(
    async (b: number, r: number) => {
      if (await confirm('Remove set?', 'This set will be deleted.', 'Remove', true)) removeRow(b, r);
    },
    [removeRow],
  );

  // Read through a ref so the callback stays stable and the memoised cards don't all re-render.
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);
  const onReplace = useCallback(
    (b: number) => {
      const block = stateRef.current?.blocks[b];
      if (!block) return;
      const item = block.item;
      setPicking({
        item,
        onPick: async (ex) => {
          const logged = block.rows.filter((r) => r.done).length;
          if (
            logged > 0 &&
            !(await confirm(
              `Replace ${item.name}?`,
              `${logged} logged set${logged > 1 ? 's' : ''} of ${item.name} will be removed.`,
              'Replace',
              true,
            ))
          ) {
            return;
          }
          setReplaceError(null);
          // Let queued set writes land first so none arrive for the old lift afterwards.
          if (!(await drain(id))) {
            setReplaceError("Couldn't sync with the server, so nothing was replaced. Check your connection and try again.");
            return;
          }
          try {
            const s = await replaceAsync({ sessionId: id, order: item.order, exerciseId: ex.id });
            const next = s.plan.find((p) => p.order === item.order);
            if (next) swapItem(b, next);
          } catch (e) {
            setReplaceError(e instanceof Error ? e.message : 'Replace failed.');
          }
        },
      });
    },
    [id, replaceAsync, swapItem],
  );

  if (session.error) {
    return (
      <SafeAreaView style={styles.screen}>
        <View style={{ padding: space.lg }}>
          <ErrorCard error={session.error} onRetry={() => void session.refetch()} />
          <Button label="Close" variant="ghost" onPress={() => router.back()} />
        </View>
      </SafeAreaView>
    );
  }
  if (!session.data || !state) {
    return (
      <SafeAreaView style={[styles.screen, { padding: space.lg, gap: space.lg }]}>
        <Skeleton height={60} />
        <Skeleton height={260} />
        <Skeleton height={260} />
      </SafeAreaView>
    );
  }

  const { done, total } = progressOf(state);

  async function onFinish() {
    if (done < total && !(await confirm('Finish early?', `${total - done} planned sets aren't checked off. Unchecked sets won't count.`, 'Finish'))) {
      return;
    }
    setFinishing(true);
    setFinishError(null);
    const synced = await drain(id);
    if (!synced) {
      setFinishing(false);
      setFinishError("Some sets haven't synced yet. Check your connection and try again — nothing is lost.");
      return;
    }
    await clearLoggerState(id);
    void qc.invalidateQueries({ queryKey: keys.session(id) });
    router.replace(`/summary/${id}`);
  }

  async function onDiscard() {
    if (!(await confirm('Discard workout?', 'All sets from this session will be deleted.', 'Discard', true))) return;
    await discard.mutateAsync(id);
    await clearLoggerState(id);
    router.back();
  }

  return (
    <SafeAreaView edges={['top']} style={styles.screen}>
      <View style={styles.header}>
        <PressableScale onPress={() => router.back()} style={styles.iconBtn} accessibilityLabel="Minimise">
          <Text variant="title">⌄</Text>
        </PressableScale>
        <View style={{ alignItems: 'center', flex: 1 }}>
          <Text variant="body" style={{ fontWeight: '700' }} numberOfLines={1}>
            {session.data.name}
          </Text>
          <View style={ui.row}>
            <Elapsed since={session.data.started_at} />
            <Text variant="label" tone="faint">
              ·
            </Text>
            <Text variant="label" tone="muted">
              {done}/{total} sets
            </Text>
            {pending > 0 ? (
              <Text variant="label" style={{ color: color.warning }}>
                · {pending} syncing
              </Text>
            ) : null}
          </View>
        </View>
        <Button label="Finish" small onPress={onFinish} loading={finishing} style={{ minWidth: 84 }} />
      </View>
      <View style={styles.progressTrack}>
        <View style={[styles.progressFill, { width: `${total ? (done / total) * 100 : 0}%` }]} />
      </View>

      <ScrollView contentContainerStyle={styles.list} keyboardShouldPersistTaps="handled">
        {finishError ? <ErrorCard error={new Error(finishError)} /> : null}
        {replaceError ? <ErrorCard error={new Error(replaceError)} /> : null}
        {state.blocks.map((block, b) => {
          const g = block.item.superset_group;
          const inSuperset =
            g != null &&
            (state.blocks[b - 1]?.item.superset_group === g || state.blocks[b + 1]?.item.superset_group === g);
          return (
            <ExerciseCard
              key={`${block.item.order}-${block.item.exercise_id}`}
              block={block}
              b={b}
              unit={unit}
              inSuperset={inSuperset}
              onEdit={edit}
              onToggle={toggle}
              onAdd={addSet}
              onRemove={onRemove}
              onReplace={onReplace}
              openPad={setPad}
            />
          );
        })}
        <Button label="Discard workout" variant="danger" onPress={onDiscard} />
      </ScrollView>

      <View style={styles.dock} pointerEvents="box-none">
        <RestTimer endsAt={state.restEndsAt} totalSec={state.restTotalSec} onChange={setRest} />
      </View>
      <NumPad req={pad} onClose={() => setPad(null)} />
      <ExercisePicker req={picking} onClose={() => setPicking(null)} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: space.md, paddingHorizontal: space.lg, paddingVertical: space.sm },
  iconBtn: { width: 40, height: 40, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center', backgroundColor: color.surface },
  progressTrack: { height: 2, backgroundColor: color.surface },
  progressFill: { height: 2, backgroundColor: color.accent },
  list: { padding: space.lg, gap: space.lg, paddingBottom: 160 },
  dock: { position: 'absolute', left: space.lg, right: space.lg, bottom: space.xl },
});
