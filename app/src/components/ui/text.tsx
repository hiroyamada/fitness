import { Text as RNText, type TextProps } from 'react-native';

import { color, type } from '@/theme/tokens';

type Variant = keyof typeof type;
type Tone = 'default' | 'muted' | 'faint' | 'accent';

const tones: Record<Tone, string> = {
  default: color.text,
  muted: color.textMuted,
  faint: color.textFaint,
  accent: color.accent,
};

export function Text({
  variant = 'body',
  tone = 'default',
  style,
  ...rest
}: TextProps & { variant?: Variant; tone?: Tone }) {
  return <RNText {...rest} style={[type[variant], { color: tones[tone] }, style]} />;
}
