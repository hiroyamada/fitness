import { Tabs } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { TabIcon } from '@/components/tab-icons';
import { color } from '@/theme/tokens';

const BAR_HEIGHT = 60;

/** Web tab bar: JS tabs, since native tabs don't render on web. */
export default function AppTabs() {
  const { bottom } = useSafeAreaInsets();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        // A fixed height replaces the default one, so the home-indicator inset has to be added back.
        tabBarStyle: { backgroundColor: color.bg, borderTopColor: color.border, height: BAR_HEIGHT + bottom },
        tabBarActiveTintColor: color.accent,
        tabBarInactiveTintColor: color.textMuted,
        tabBarLabelPosition: 'below-icon',
        tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
      }}>
      <Tabs.Screen name="index" options={{ title: 'Today', tabBarIcon: (p) => <TabIcon name="today" {...p} /> }} />
      <Tabs.Screen name="program" options={{ title: 'Program', tabBarIcon: (p) => <TabIcon name="program" {...p} /> }} />
      <Tabs.Screen name="progress" options={{ title: 'Progress', tabBarIcon: (p) => <TabIcon name="progress" {...p} /> }} />
      <Tabs.Screen name="profile" options={{ title: 'Profile', tabBarIcon: (p) => <TabIcon name="profile" {...p} /> }} />
    </Tabs>
  );
}
