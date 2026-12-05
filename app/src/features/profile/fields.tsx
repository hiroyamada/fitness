import { View } from 'react-native';

import type { ProfileIn } from '@/api/client';
import { Chip, Segmented, Stepper, Text } from '@/components/ui';
import { space } from '@/theme/tokens';

export type Equipment = 'barbell' | 'dumbbell' | 'cable' | 'machine';
export const ALL_EQUIPMENT: Equipment[] = ['barbell', 'dumbbell', 'cable', 'machine'];

export const defaultProfile = (): ProfileIn => ({
  goal: 'hypertrophy',
  experience: 'intermediate',
  days_per_week: 4,
  session_minutes: 60,
  equipment: [...ALL_EQUIPMENT],
  unit: 'kg',
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone ?? 'UTC',
});

const SPLIT_NAMES: Record<number, string> = {
  1: 'Full body',
  2: 'Full body ×2',
  3: 'Full body ×3',
  4: 'Upper / Lower',
  5: 'Push / Pull / Legs + Upper / Lower',
  6: 'Push / Pull / Legs ×2',
};

type FieldProps = { value: ProfileIn; onChange: (v: ProfileIn) => void };

export const fields = {
  goal: {
    title: "What's the goal?",
    hint: 'Hypertrophy uses moderate reps for size; strength keeps compounds heavier and lower-rep.',
    Field: ({ value, onChange }: FieldProps) => (
      <Segmented
        options={[
          { value: 'hypertrophy', label: 'Build muscle' },
          { value: 'strength', label: 'Get stronger' },
        ]}
        value={value.goal ?? 'hypertrophy'}
        onChange={(goal) => onChange({ ...value, goal })}
      />
    ),
  },
  experience: {
    title: 'How long have you been lifting?',
    hint: 'Beginners start with less volume and more reps in reserve.',
    Field: ({ value, onChange }: FieldProps) => (
      <Segmented
        options={[
          { value: 'beginner', label: '< 1 yr' },
          { value: 'intermediate', label: '1–3 yrs' },
          { value: 'advanced', label: '3+ yrs' },
        ]}
        value={value.experience ?? 'intermediate'}
        onChange={(experience) => onChange({ ...value, experience })}
      />
    ),
  },
  days: {
    title: 'Days per week',
    hint: 'This picks your split.',
    Field: ({ value, onChange }: FieldProps) => (
      <View style={{ gap: space.sm }}>
        <Stepper
          value={value.days_per_week ?? 4}
          min={1}
          max={6}
          onChange={(days_per_week) => onChange({ ...value, days_per_week })}
        />
        <Text tone="muted" style={{ textAlign: 'center' }}>
          {SPLIT_NAMES[value.days_per_week ?? 4]}
        </Text>
      </View>
    ),
  },
  minutes: {
    title: 'Session length',
    hint: "Lower-priority exercises are dropped to fit.",
    Field: ({ value, onChange }: FieldProps) => (
      <Stepper
        value={value.session_minutes ?? 60}
        min={20}
        max={120}
        step={5}
        format={(m) => `${m} min`}
        onChange={(session_minutes) => onChange({ ...value, session_minutes })}
      />
    ),
  },
  equipment: {
    title: 'Equipment you have',
    hint: 'Bodyweight moves are always available.',
    Field: ({ value, onChange }: FieldProps) => {
      const eq = (value.equipment ?? []) as Equipment[];
      return (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
          {ALL_EQUIPMENT.map((e) => (
            <Chip
              key={e}
              label={e[0].toUpperCase() + e.slice(1)}
              on={eq.includes(e)}
              onPress={() =>
                onChange({ ...value, equipment: eq.includes(e) ? eq.filter((x) => x !== e) : [...eq, e] })
              }
            />
          ))}
        </View>
      );
    },
  },
  unit: {
    title: 'Units',
    hint: 'Everything is stored in kg; this only changes display and entry.',
    Field: ({ value, onChange }: FieldProps) => (
      <Segmented
        options={[
          { value: 'kg', label: 'kg' },
          { value: 'lbs', label: 'lbs' },
        ]}
        value={value.unit ?? 'kg'}
        onChange={(unit) => onChange({ ...value, unit })}
      />
    ),
  },
} as const;

export type FieldKey = keyof typeof fields;
export const FIELD_ORDER: FieldKey[] = ['goal', 'experience', 'days', 'minutes', 'equipment', 'unit'];
