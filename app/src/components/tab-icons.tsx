import type { ColorValue } from 'react-native';
import Svg, { Path } from 'react-native-svg';

/** Outline tab icons for web, matching the SF Symbols used by the native tab bar. 24×24 grid. */
const paths = {
  today: 'M13 2 4 14h7l-1 8 9-12h-7z',
  program: 'M5 4h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM3 10h18M8 2v4M16 2v4',
  progress: 'M3 3v16a2 2 0 0 0 2 2h16M7 15l4-5 4 3 6-7M16 6h5v5',
  profile: 'M12 3a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9zM4 21v-1a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v1',
} as const;

/** Icons drawn as one closed shape can be filled when selected. */
const fillable: ReadonlySet<keyof typeof paths> = new Set(['today', 'profile']);

export function TabIcon({
  name,
  color,
  size = 24,
  focused,
}: {
  name: keyof typeof paths;
  color: ColorValue;
  size?: number;
  focused: boolean;
}) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24">
      <Path
        d={paths[name]}
        stroke={color}
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
        fill={focused && fillable.has(name) ? color : 'none'}
      />
    </Svg>
  );
}
