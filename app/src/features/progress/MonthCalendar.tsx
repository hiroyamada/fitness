import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { Card, PressableScale, Text, ui } from '@/components/ui';
import { useMonthSessions } from '@/lib/queries';
import { color, radius, space } from '@/theme/tokens';

const WEEKDAYS = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

/** This month's days, with the days you trained marked. Tap one to open that workout. */
export function MonthCalendar() {
  const today = new Date();
  const [month, setMonth] = useState(() => new Date(today.getFullYear(), today.getMonth(), 1));
  const [picked, setPicked] = useState<string | null>(null);
  const sessions = useMonthSessions(month.getFullYear(), month.getMonth());

  const byDay = new Map<string, { id: string; name: string }[]>();
  for (const s of sessions.data ?? []) {
    const k = dayKey(new Date(s.started_at));
    byDay.set(k, [{ id: s.id, name: s.name }, ...(byDay.get(k) ?? [])]); // API is newest first
  }

  const daysInMonth = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const lead = (month.getDay() + 6) % 7; // Monday first
  const cells: (Date | null)[] = [
    ...Array.from({ length: lead }, () => null),
    ...Array.from({ length: daysInMonth }, (_, i) => new Date(month.getFullYear(), month.getMonth(), i + 1)),
  ];
  while (cells.length % 7) cells.push(null);
  const isCurrentMonth = month.getFullYear() === today.getFullYear() && month.getMonth() === today.getMonth();

  function shift(by: number) {
    setPicked(null);
    setMonth(new Date(month.getFullYear(), month.getMonth() + by, 1));
  }
  function onDay(d: Date) {
    const list = byDay.get(dayKey(d));
    if (!list) return;
    if (list.length === 1) router.push(`/history/${list[0].id}`);
    else setPicked(dayKey(d));
  }
  const pickedList = picked ? (byDay.get(picked) ?? []) : [];

  return (
    <Card style={{ gap: space.md }}>
      <View style={ui.between}>
        <PressableScale haptic="none" onPress={() => shift(-1)} hitSlop={12} accessibilityLabel="Previous month">
          <Text tone="muted">‹</Text>
        </PressableScale>
        <Text variant="label">
          {month.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}
          {sessions.data ? <Text variant="label" tone="muted">{`  ·  ${sessions.data.length} workouts`}</Text> : null}
        </Text>
        <PressableScale
          haptic="none"
          onPress={() => shift(1)}
          disabled={isCurrentMonth}
          hitSlop={12}
          accessibilityLabel="Next month"
          style={isCurrentMonth ? { opacity: 0.25 } : undefined}>
          <Text tone="muted">›</Text>
        </PressableScale>
      </View>

      <View style={styles.grid}>
        {WEEKDAYS.map((w, i) => (
          <View key={`h${i}`} style={styles.cell}>
            <Text variant="caption" tone="faint">
              {w}
            </Text>
          </View>
        ))}
        {cells.map((d, i) => {
          if (!d) return <View key={`e${i}`} style={styles.cell} />;
          const trained = byDay.has(dayKey(d));
          const isToday = dayKey(d) === dayKey(today);
          return (
            <View key={dayKey(d)} style={styles.cell}>
              <PressableScale
                haptic={trained ? 'light' : 'none'}
                disabled={!trained}
                onPress={() => onDay(d)}
                accessibilityLabel={`${d.toDateString()}${trained ? ', workout' : ''}`}
                style={[
                  styles.day,
                  trained && styles.trained,
                  isToday && !trained && styles.today,
                  picked === dayKey(d) && styles.picked,
                ]}>
                <Text variant="label" style={{ color: trained ? color.accentText : isToday ? color.text : color.textMuted }}>
                  {d.getDate()}
                </Text>
              </PressableScale>
            </View>
          );
        })}
      </View>

      {pickedList.map((s) => (
        <PressableScale key={s.id} haptic="none" onPress={() => router.push(`/history/${s.id}`)}>
          <View style={[ui.between, { paddingVertical: space.xs }]}>
            <Text>{s.name}</Text>
            <Text tone="muted">›</Text>
          </View>
        </PressableScale>
      ))}
    </Card>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  cell: { width: `${100 / 7}%`, alignItems: 'center', paddingVertical: 3 },
  day: { width: 34, height: 34, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center' },
  trained: { backgroundColor: color.accent },
  today: { borderWidth: 1, borderColor: color.textMuted },
  picked: { borderWidth: 2, borderColor: color.text },
});
