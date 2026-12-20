import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';
import createClient from 'openapi-fetch';
import { Platform } from 'react-native';

import type { components, paths } from './schema';

/**
 * Typed client generated from the FastAPI OpenAPI schema.
 * Regenerate after changing the API: `make gen-client` from the repo root.
 *
 * - EXPO_PUBLIC_API_URL wins (e.g. the home server: https://<host>.ts.net/api).
 * - The built web app is served by the API server itself, which mounts the API under /api.
 * - In development the simulator and web reach the Mac at localhost; a physical phone needs the
 *   Mac's LAN IP, so we derive it from the Metro host the app was loaded from.
 */
function apiBaseUrl(): string {
  const fromEnv = process.env.EXPO_PUBLIC_API_URL;
  if (fromEnv) return fromEnv;
  if (Platform.OS === 'web' && !__DEV__) return `${window.location.origin}/api`;
  const host = Constants.expoConfig?.hostUri?.split(':')[0] ?? 'localhost';
  return `http://${host}:8000`;
}

export const api = createClient<paths>({ baseUrl: apiBaseUrl() });

/*
 * Sign-in. The web app is served from the API's own origin, so it relies on the httpOnly cookie
 * the login sets. Native apps can't share that cookie, so they keep the token and send it.
 */
const TOKEN_KEY = 'overload.token.v1';
let token: string | null = null;
const tokenLoaded: Promise<void> =
  Platform.OS === 'web'
    ? Promise.resolve()
    : AsyncStorage.getItem(TOKEN_KEY).then(
        (t) => void (token = t),
        () => undefined,
      );

export async function saveToken(t: string | null) {
  if (Platform.OS === 'web') return;
  token = t;
  if (t) await AsyncStorage.setItem(TOKEN_KEY, t);
  else await AsyncStorage.removeItem(TOKEN_KEY);
}

const unauthorizedListeners = new Set<() => void>();
/** Called whenever the API says the user isn't signed in, so the app can show the login. */
export function onUnauthorized(fn: () => void): () => void {
  unauthorizedListeners.add(fn);
  return () => void unauthorizedListeners.delete(fn);
}

api.use({
  async onRequest({ request }) {
    await tokenLoaded;
    if (token) request.headers.set('Authorization', `Bearer ${token}`);
    return request;
  },
  onResponse({ response, schemaPath }) {
    if (response.status === 401 && !schemaPath.startsWith('/auth/')) unauthorizedListeners.forEach((fn) => fn());
    return response;
  },
});

type S = components['schemas'];
export type Profile = S['ProfileOut'];
export type ProfileIn = S['ProfileIn'];
export type Program = S['ProgramOut'];
export type ProgramDay = S['ProgramDayOut'];
export type ProgramExercise = S['ProgramExerciseOut'];
export type Today = S['TodayOut'];
export type Session = S['SessionOut'];
export type SessionListItem = S['SessionListItem'];
export type PlanItem = S['PlanItem'];
export type SetIn = S['SetIn'];
export type SetOut = S['SetOut'];
export type FinishOut = S['FinishOut'];
export type Change = S['Change'];
export type Readiness = S['Readiness'];
export type Exercise = S['ExerciseOut'];
export type Overview = S['Overview'];
export type VolumePoint = S['VolumePoint'];
export type E1rmPoint = S['E1rmPoint'];
export type ExerciseHistoryEntry = S['ExerciseHistoryEntry'];
export type AIStatus = S['AIStatus'];
export type WorkoutProposal = S['WorkoutProposal'];
export type ProposalItem = S['ProposalItem'];
export type CustomItem = S['CustomItem'];
export type SwapSuggestion = S['SwapSuggestion'];

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
  }
}

/** Unwrap an openapi-fetch result or throw, so TanStack Query sees failures. */
export async function unwrap<T>(
  p: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let res;
  try {
    res = await p;
  } catch {
    throw new ApiError('Network error — is the API running?');
  }
  if (res.error !== undefined || !res.response.ok) {
    const detail = (res.error as { detail?: unknown } | undefined)?.detail;
    throw new ApiError(typeof detail === 'string' ? detail : `HTTP ${res.response.status}`, res.response.status);
  }
  return res.data as T;
}
