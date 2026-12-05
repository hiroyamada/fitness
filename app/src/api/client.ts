import createClient from 'openapi-fetch';
import Constants from 'expo-constants';

import type { components, paths } from './schema';

/**
 * Typed client generated from the FastAPI OpenAPI schema.
 * Regenerate after changing the API: `make gen-client` from the repo root.
 *
 * The simulator reaches the Mac at localhost. A physical phone needs the Mac's LAN IP,
 * so we derive it from the Metro host the app was loaded from.
 */
function apiBaseUrl(): string {
  const fromEnv = process.env.EXPO_PUBLIC_API_URL;
  if (fromEnv) return fromEnv;
  const host = Constants.expoConfig?.hostUri?.split(':')[0] ?? 'localhost';
  return `http://${host}:8000`;
}

export const api = createClient<paths>({ baseUrl: apiBaseUrl() });

export type ProgressIn = components['schemas']['ProgressIn'];
export type ProgressOut = components['schemas']['ProgressOut'];
