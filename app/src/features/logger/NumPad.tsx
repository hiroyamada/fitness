import * as Haptics from 'expo-haptics';
import { useState } from 'react';
import { Modal, Pressable, StyleSheet, View } from 'react-native';
import Animated, { SlideInDown } from 'react-native-reanimated';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, PressableScale, Text } from '@/components/ui';
import { num } from '@/lib/units';
import { color, radius, space } from '@/theme/tokens';

export type NumPadRequest = {
  title: string;
  value: number;
  suffix: string;
  step: number;
  decimals: boolean;
  onDone: (v: number) => void;
};

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '.', '0', '⌫'];

/** Bottom-sheet number pad: big targets, plate-sized ± steps, never the system keyboard. */
export function NumPad({ req, onClose }: { req: NumPadRequest | null; onClose: () => void }) {
  if (!req) return null;
  // Keyed so each request starts from a fresh state.
  return <NumPadSheet key={`${req.title}:${req.value}`} req={req} onClose={onClose} />;
}

function NumPadSheet({ req, onClose }: { req: NumPadRequest; onClose: () => void }) {
  const [text, setText] = useState(() => num(req.value, 2));
  const [fresh, setFresh] = useState(true);
  const value = Number.parseFloat(text) || 0;

  function press(k: string) {
    void Haptics.selectionAsync();
    if (k === '⌫') {
      setText((t) => (fresh ? '' : t.slice(0, -1)));
      setFresh(false);
      return;
    }
    if (k === '.' && (!req.decimals || (!fresh && text.includes('.')))) return;
    setText((t) => {
      const base = fresh ? '' : t;
      const next = base + k;
      return next.length > 6 ? base : next;
    });
    setFresh(false);
  }

  function bump(dir: 1 | -1) {
    void Haptics.selectionAsync();
    setText(num(Math.max(0, value + dir * req.step), 2));
    setFresh(true);
  }

  function done() {
    req.onDone(Math.max(0, value));
    onClose();
  }

  return (
    <Modal transparent visible animationType="fade" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="Close" />
      <Animated.View entering={SlideInDown.springify().damping(20).stiffness(220)} style={styles.sheet}>
        <SafeAreaView edges={['bottom']} style={{ gap: space.md }}>
          <View style={styles.handle} />
          <Text variant="label" tone="muted" style={{ textAlign: 'center' }}>
            {req.title.toUpperCase()}
          </Text>
          <View style={styles.display}>
            <PressableScale onPress={() => bump(-1)} style={styles.bump} accessibilityLabel={`Minus ${req.step}`}>
              <Text variant="label">−{num(req.step, 2)}</Text>
            </PressableScale>
            <Text variant="display" style={{ minWidth: 140, textAlign: 'center' }}>
              {text || '0'}
              <Text variant="title" tone="muted">
                {' '}
                {req.suffix}
              </Text>
            </Text>
            <PressableScale onPress={() => bump(1)} style={styles.bump} accessibilityLabel={`Plus ${req.step}`}>
              <Text variant="label">+{num(req.step, 2)}</Text>
            </PressableScale>
          </View>
          <View style={styles.grid}>
            {KEYS.map((k) => (
              <PressableScale
                key={k}
                haptic="none"
                onPress={() => press(k)}
                style={[styles.key, k === '.' && !req.decimals && { opacity: 0.25 }]}
                accessibilityLabel={k === '⌫' ? 'Delete' : k}>
                <Text variant="title">{k}</Text>
              </PressableScale>
            ))}
          </View>
          <Button label="Done" onPress={done} />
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
    backgroundColor: color.surface,
    borderTopLeftRadius: radius.lg + 8,
    borderTopRightRadius: radius.lg + 8,
    padding: space.lg,
    paddingBottom: space.xl,
    maxWidth: 520,
    alignSelf: 'center',
    width: '100%',
  },
  handle: { alignSelf: 'center', width: 40, height: 4, borderRadius: 2, backgroundColor: color.border },
  display: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: space.sm },
  bump: {
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    borderRadius: radius.pill,
    backgroundColor: color.surfaceRaised,
    minWidth: 64,
    alignItems: 'center',
  },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  key: {
    width: '31.5%',
    flexGrow: 1,
    height: 56,
    borderRadius: radius.md,
    backgroundColor: color.surfaceRaised,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
