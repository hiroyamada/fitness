import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  api,
  saveToken,
  unwrap,
  type CustomItem,
  type ProfileIn,
  type ProgramExercise,
  type Session,
} from '@/api/client';
import type { Unit } from '@/lib/units';

export const keys = {
  profile: ['profile'] as const,
  program: ['program'] as const,
  today: ['today'] as const,
  session: (id: string) => ['session', id] as const,
  finish: (id: string) => ['finish', id] as const,
  sessions: ['sessions'] as const,
  overview: ['overview'] as const,
  volume: (weeks: number) => ['volume', weeks] as const,
  e1rm: (id: string) => ['e1rm', id] as const,
  exercise: (id: string) => ['exercise', id] as const,
  exerciseHistory: (id: string) => ['exercise-history', id] as const,
  exercises: (pattern?: string) => ['exercises', pattern ?? 'all'] as const,
  aiStatus: ['ai-status'] as const,
  auth: ['auth'] as const,
};

export const useAuthStatus = () =>
  useQuery({ queryKey: keys.auth, queryFn: () => unwrap(api.GET('/auth/status')), retry: 0, staleTime: 60_000 });

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (password: string) => unwrap(api.POST('/auth/login', { body: { password } })),
    onSuccess: async ({ token }) => {
      await saveToken(token);
      await qc.invalidateQueries();
    },
  });
}

export const useProfile = () =>
  useQuery({ queryKey: keys.profile, queryFn: () => unwrap(api.GET('/profile')) });

export function useUnit(): Unit {
  const { data } = useProfile();
  return (data?.unit ?? 'kg') as Unit;
}

export const useToday = () => useQuery({ queryKey: keys.today, queryFn: () => unwrap(api.GET('/today')) });

export const useProgram = () =>
  useQuery({ queryKey: keys.program, queryFn: () => unwrap(api.GET('/program')) });

export const useSession = (id: string) =>
  useQuery({
    queryKey: keys.session(id),
    queryFn: () => unwrap(api.GET('/sessions/{session_id}', { params: { path: { session_id: id } } })),
  });

export const useSessions = () =>
  useQuery({
    queryKey: keys.sessions,
    queryFn: () => unwrap(api.GET('/sessions', { params: { query: { limit: 50 } } })),
  });

/** Finished workouts that started in one calendar month (local time). */
export const useMonthSessions = (year: number, month: number) =>
  useQuery({
    queryKey: [...keys.sessions, 'month', year, month] as const,
    queryFn: () =>
      unwrap(
        api.GET('/sessions', {
          params: {
            query: {
              limit: 200,
              since: new Date(year, month, 1).toISOString(),
              until: new Date(year, month + 1, 1).toISOString(),
            },
          },
        }),
      ),
  });

export const useOverview = () =>
  useQuery({ queryKey: keys.overview, queryFn: () => unwrap(api.GET('/analytics/overview')) });

export const useVolume = (weeks = 8) =>
  useQuery({
    queryKey: keys.volume(weeks),
    queryFn: () => unwrap(api.GET('/analytics/volume', { params: { query: { weeks } } })),
  });

export const useE1rm = (exerciseId: string) =>
  useQuery({
    queryKey: keys.e1rm(exerciseId),
    queryFn: () =>
      unwrap(api.GET('/analytics/e1rm/{exercise_id}', { params: { path: { exercise_id: exerciseId } } })),
  });

export const useExercise = (exerciseId: string) =>
  useQuery({
    queryKey: keys.exercise(exerciseId),
    queryFn: () =>
      unwrap(api.GET('/exercises/{exercise_id}', { params: { path: { exercise_id: exerciseId } } })),
  });

export const useExerciseHistory = (exerciseId: string) =>
  useQuery({
    queryKey: keys.exerciseHistory(exerciseId),
    queryFn: () =>
      unwrap(
        api.GET('/exercises/{exercise_id}/history', {
          params: { path: { exercise_id: exerciseId }, query: { limit: 10 } },
        }),
      ),
  });

export const useExercises = (pattern?: string) =>
  useQuery({
    queryKey: keys.exercises(pattern),
    queryFn: () => unwrap(api.GET('/exercises', { params: { query: pattern ? { pattern } : {} } })),
  });

/** Finish is idempotent server-side, so the summary screen can simply "query" it. */
export const useFinish = (id: string, enabled = true) =>
  useQuery({
    queryKey: keys.finish(id),
    queryFn: () =>
      unwrap(api.POST('/sessions/{session_id}/finish', { params: { path: { session_id: id } } })),
    enabled,
    staleTime: Infinity,
  });

export function useSaveProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ body, regenerate = true }: { body: ProfileIn; regenerate?: boolean }) =>
      unwrap(api.PUT('/profile', { body, params: { query: { regenerate } } })),
    onSuccess: (program) => {
      qc.setQueryData(keys.program, program);
      void qc.invalidateQueries({ queryKey: keys.profile });
      void qc.invalidateQueries({ queryKey: keys.today });
    },
  });
}

export function useStartSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { id: string; program_day_id: number }) =>
      unwrap(api.POST('/sessions', { body })),
    onSuccess: (s: Session) => {
      qc.setQueryData(keys.session(s.id), s);
      void qc.invalidateQueries({ queryKey: keys.today });
    },
  });
}

export function useDiscardSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.DELETE('/sessions/{session_id}', { params: { path: { session_id: id } } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.today }),
  });
}

/** Swap one exercise in an unfinished workout for another. The program is unchanged. */
export function useReplaceItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, order, exerciseId }: { sessionId: string; order: number; exerciseId: string }) =>
      unwrap(
        api.PUT('/sessions/{session_id}/plan/{order}', {
          params: { path: { session_id: sessionId, order } },
          body: { exercise_id: exerciseId },
        }),
      ),
    onSuccess: (s: Session) => qc.setQueryData(keys.session(s.id), s),
  });
}

export function usePatchProgramExercise() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: number } & Partial<{
      exercise_id: string;
      sets: number;
      rep_min: number;
      rep_max: number;
      load_kg: number;
      rest_sec: number;
    }>) => unwrap(api.PATCH('/program/exercises/{pe_id}', { params: { path: { pe_id: id } }, body })),
    onSuccess: (_: ProgramExercise) => {
      void qc.invalidateQueries({ queryKey: keys.program });
      void qc.invalidateQueries({ queryKey: keys.today });
    },
  });
}

export const useAIStatus = () =>
  useQuery({ queryKey: keys.aiStatus, queryFn: () => unwrap(api.GET('/ai/status')), staleTime: 60_000 });

/** Ask the model for a one-off workout. Nothing is saved until it's started. */
export const useProposeWorkout = () =>
  useMutation({
    mutationFn: (body: { prompt: string; minutes?: number | null }) => unwrap(api.POST('/ai/workout', { body })),
  });

/** Ask the model to rank same-pattern swaps for a program slot against a reason. */
export const useSwapSuggestions = () =>
  useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      unwrap(
        api.POST('/program/exercises/{pe_id}/swap-suggestions', {
          params: { path: { pe_id: id } },
          body: { reason },
        }),
      ),
  });

export function useStartCustomSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { id: string; name: string; items: CustomItem[] }) =>
      unwrap(api.POST('/sessions/custom', { body })),
    onSuccess: (s: Session) => {
      qc.setQueryData(keys.session(s.id), s);
      void qc.invalidateQueries({ queryKey: keys.today });
    },
  });
}

/** After a workout finishes, everything derived from history is stale. */
export function invalidateAfterFinish(qc: ReturnType<typeof useQueryClient>) {
  for (const k of [keys.today, keys.program, keys.sessions, keys.overview, ['volume'], ['e1rm'], ['exercise-history']]) {
    void qc.invalidateQueries({ queryKey: k });
  }
}
