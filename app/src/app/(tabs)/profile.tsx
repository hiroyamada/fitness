import { router } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import type { Profile, ProfileIn } from '@/api/client';
import { Button, Card, ErrorCard, Screen, Skeleton, Text } from '@/components/ui';
import { FIELD_ORDER, fields } from '@/features/profile/fields';
import { confirm } from '@/lib/confirm';
import { useProfile, useProgram, useSaveProfile } from '@/lib/queries';
import { color, space } from '@/theme/tokens';

export default function ProfileScreen() {
  const { data, isLoading, error, refetch } = useProfile();

  if (isLoading) {
    return (
      <Screen title="Profile">
        <Skeleton height={400} />
      </Screen>
    );
  }
  if (error) {
    return (
      <Screen title="Profile">
        <ErrorCard error={error} onRetry={() => void refetch()} />
      </Screen>
    );
  }
  if (!data) {
    return (
      <Screen title="Profile">
        <Button label="Set up your program" onPress={() => router.push('/onboarding')} />
      </Screen>
    );
  }

  return <ProfileForm key={JSON.stringify(data)} data={data} />;
}

function ProfileForm({ data }: { data: Profile }) {
  const save = useSaveProfile();
  const program = useProgram();
  const [draft, setDraft] = useState<ProfileIn>(data);
  const [saved, setSaved] = useState(false);

  const structural =
    draft.goal !== data.goal ||
    draft.experience !== data.experience ||
    draft.days_per_week !== data.days_per_week ||
    draft.session_minutes !== data.session_minutes ||
    [...(draft.equipment ?? [])].sort().join() !== [...(data.equipment ?? [])].sort().join();
  const dirty = structural || draft.unit !== data.unit;

  async function onSave() {
    const written = program.data && !program.data.adaptive_volume;
    const message = written
      ? `This replaces your plan “${program.data?.name ?? 'Your plan'}” with a generated program. Your history carries over.`
      : 'These changes build a new program. Your history and current weights carry over.';
    if (structural && !(await confirm('Regenerate program?', message, 'Regenerate'))) {
      return;
    }
    // Unit-only changes shouldn't reset the program.
    await save.mutateAsync({ body: { ...draft, timezone: data.timezone }, regenerate: structural });
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  }

  return (
    <Screen
      title="Profile"
      footer={
        dirty || saved ? (
          <View style={{ gap: space.sm }}>
            {save.error ? <Text style={{ color: color.danger }}>{save.error.message}</Text> : null}
            <Button
              label={saved ? 'Saved' : structural ? 'Save & regenerate program' : 'Save'}
              onPress={onSave}
              loading={save.isPending}
              disabled={saved}
            />
          </View>
        ) : undefined
      }>
      {FIELD_ORDER.map((k) => {
        const f = fields[k];
        return (
          <Card key={k} style={{ gap: space.md }}>
            <Text variant="label" tone="muted">
              {f.title.toUpperCase()}
            </Text>
            <f.Field value={draft} onChange={setDraft} />
          </Card>
        );
      })}
      <Text variant="caption" tone="faint" style={{ textAlign: 'center' }}>
        Time zone: {data.timezone}
      </Text>
    </Screen>
  );
}
