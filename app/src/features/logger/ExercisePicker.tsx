import { useMemo, useState } from 'react';
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import Animated, { SlideInDown } from 'react-native-reanimated';
import { SafeAreaView } from 'react-native-safe-area-context';

import type { Exercise, PlanItem } from '@/api/client';
import { ErrorCard, PressableScale, Text } from '@/components/ui';
import { useExercises } from '@/lib/queries';
import { color, radius, space } from '@/theme/tokens';

export type PickRequest = { item: PlanItem; onPick: (ex: Exercise) => void };

/** Bottom sheet to choose a replacement: same movement pattern first, then everything, searchable. */
export function ExercisePicker({ req, onClose }: { req: PickRequest | null; onClose: () => void }) {
  if (!req) return null;
  return <PickerSheet key={`${req.item.order}:${req.item.exercise_id}`} req={req} onClose={onClose} />;
}

function PickerSheet({ req, onClose }: { req: PickRequest; onClose: () => void }) {
  const exercises = useExercises();
  const [q, setQ] = useState('');
  const current = exercises.data?.find((e) => e.id === req.item.exercise_id);

  const { similar, rest } = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const all = (exercises.data ?? []).filter(
      (e) => e.id !== req.item.exercise_id && (!needle || e.name.toLowerCase().includes(needle)),
    );
    if (!current) return { similar: [] as Exercise[], rest: all };
    const isSimilar = (e: Exercise) => e.pattern === current.pattern || e.primary_muscle === current.primary_muscle;
    return { similar: all.filter(isSimilar), rest: all.filter((e) => !isSimilar(e)) };
  }, [exercises.data, q, current, req.item.exercise_id]);

  function pick(ex: Exercise) {
    req.onPick(ex);
    onClose();
  }

  const row = (ex: Exercise) => (
    <PressableScale key={ex.id} haptic="none" onPress={() => pick(ex)} style={styles.row}>
      <Text variant="body" numberOfLines={1}>
        {ex.name}
      </Text>
      <Text variant="caption" tone="faint" numberOfLines={1}>
        {ex.primary_muscle.replace(/_/g, ' ')} · {ex.equipment}
      </Text>
    </PressableScale>
  );

  return (
    <Modal transparent visible animationType="fade" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="Close" />
      <Animated.View entering={SlideInDown.springify().damping(20).stiffness(220)} style={styles.sheet}>
        <SafeAreaView edges={['bottom']} style={{ gap: space.md, flex: 1 }}>
          <View style={styles.handle} />
          <Text variant="label" tone="muted" style={{ textAlign: 'center' }}>
            REPLACE {req.item.name.toUpperCase()}
          </Text>
          <TextInput
            value={q}
            onChangeText={setQ}
            placeholder="Search exercises"
            placeholderTextColor={color.textFaint}
            autoCorrect={false}
            style={styles.search}
          />
          {exercises.error ? <ErrorCard error={exercises.error} onRetry={() => void exercises.refetch()} /> : null}
          {exercises.isLoading ? <ActivityIndicator color={color.accent} /> : null}
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 2, paddingBottom: space.lg }}>
            {similar.length ? (
              <Text variant="caption" tone="accent" style={styles.section}>
                SIMILAR
              </Text>
            ) : null}
            {similar.map(row)}
            {rest.length ? (
              <Text variant="caption" tone="faint" style={styles.section}>
                {similar.length ? 'EVERYTHING ELSE' : 'ALL EXERCISES'}
              </Text>
            ) : null}
            {rest.map(row)}
            {exercises.data && !similar.length && !rest.length ? (
              <Text variant="caption" tone="muted" style={{ textAlign: 'center', padding: space.lg }}>
                No exercises match “{q}”.
              </Text>
            ) : null}
          </ScrollView>
        </SafeAreaView>
      </Animated.View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { ...StyleSheet.absoluteFill, backgroundColor: 'rgba(0,0,0,0.55)' },
  sheet: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    height: '80%',
    backgroundColor: color.surface,
    borderTopLeftRadius: radius.lg + 8,
    borderTopRightRadius: radius.lg + 8,
    padding: space.lg,
    maxWidth: 520,
    alignSelf: 'center',
    width: '100%',
  },
  handle: { alignSelf: 'center', width: 40, height: 4, borderRadius: 2, backgroundColor: color.border },
  search: {
    height: 44,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    backgroundColor: color.surfaceRaised,
    color: color.text,
    fontSize: 17,
  },
  section: { marginTop: space.sm, marginBottom: space.xs },
  row: { paddingVertical: space.sm, paddingHorizontal: space.xs, borderRadius: radius.sm, gap: 2 },
});
