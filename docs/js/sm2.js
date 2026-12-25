// Standard SM-2 spaced repetition & updated_at LWW sync merge (matching core/sm2.py)

export const MIN_EF = 1.3;
export const DEFAULT_EF = 2.5;

export const Rating = {
  FORGET: 1,
  FUZZY: 2,
  KNOW: 3,
};

export function nowIsoUtc(ms = Date.now()) {
  return new Date(ms).toISOString().replace('Z', '+00:00');
}

export function parseTsMs(isoStr) {
  if (!isoStr) return null;
  const ms = Date.parse(isoStr);
  return Number.isNaN(ms) ? null : ms;
}

export function strictlyNewerIsoUtc(prevIso) {
  const prevMs = parseTsMs(prevIso);
  const nowMs = Date.now();
  const nextMs = prevMs !== null && prevMs >= nowMs ? prevMs + 5 : nowMs;
  return nowIsoUtc(nextMs);
}

export function calculateNextReview(progress, wordId, rating, nowDate = new Date()) {
  const base = progress || {
    word_id: wordId,
    easiness_factor: DEFAULT_EF,
    interval: 0,
    repetitions: 0,
    next_review_at: '',
    wrong_count: 0,
    updated_at: '',
    dirty: false,
  };

  const quality = rating === Rating.FORGET ? 1 : rating === Rating.FUZZY ? 3 : 5;
  const delta = 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02);
  const newEf = Math.max(MIN_EF, Math.round((Number(base.easiness_factor || DEFAULT_EF) + delta) * 10000) / 10000);

  let newReps;
  let newInterval;
  let newWrong;
  if (quality < 3) {
    newReps = 0;
    newInterval = 1;
    newWrong = Number(base.wrong_count || 0) + 1;
  } else {
    const prevReps = Number(base.repetitions || 0);
    if (prevReps === 0) newInterval = 1;
    else if (prevReps === 1) newInterval = 6;
    else newInterval = Math.max(1, Math.round(Number(base.interval || 1) * newEf));
    newReps = prevReps + 1;
    newWrong = Number(base.wrong_count || 0);
  }

  const nextDue = new Date(nowDate.getTime() + newInterval * 86400 * 1000);
  const prevUpdatedMs = parseTsMs(base.updated_at);
  const updatedMs = prevUpdatedMs !== null && prevUpdatedMs >= nowDate.getTime()
    ? prevUpdatedMs + 5
    : nowDate.getTime();
  return {
    word_id: wordId,
    easiness_factor: newEf,
    interval: newInterval,
    repetitions: newReps,
    next_review_at: nowIsoUtc(nextDue.getTime()),
    wrong_count: newWrong,
    updated_at: nowIsoUtc(updatedMs),
    dirty: true,
  };
}

export function previewIntervals(progress, wordId) {
  const fuzzy = calculateNextReview(progress, wordId, Rating.FUZZY);
  const know = calculateNextReview(progress, wordId, Rating.KNOW);
  return {
    [Rating.FORGET]: '本轮重学',
    [Rating.FUZZY]: `${fuzzy.interval}天后`,
    [Rating.KNOW]: `${know.interval}天后`,
  };
}

export function mergeProgressRecord(local, remote) {
  const cleanRemote = {
    word_id: String(remote.word_id),
    easiness_factor: Number(remote.easiness_factor !== undefined && remote.easiness_factor !== null ? remote.easiness_factor : DEFAULT_EF),
    interval: Number(remote.interval !== undefined && remote.interval !== null ? remote.interval : 0),
    repetitions: Number(remote.repetitions !== undefined && remote.repetitions !== null ? remote.repetitions : 0),
    next_review_at: String(remote.next_review_at || ''),
    wrong_count: Number(remote.wrong_count || 0),
    updated_at: String(remote.updated_at || ''),
    dirty: false,
  };

  if (!local) return { winner: cleanRemote, changed: true };

  const localMs = parseTsMs(local.updated_at);
  const remoteMs = parseTsMs(cleanRemote.updated_at);
  let remoteWins = false;

  if (remoteMs !== null && localMs === null) {
    remoteWins = true;
  } else if (remoteMs !== null && localMs !== null) {
    if (remoteMs > localMs) {
      remoteWins = true;
    } else if (remoteMs === localMs) {
      if (
        cleanRemote.repetitions > local.repetitions ||
        (cleanRemote.repetitions === local.repetitions && cleanRemote.wrong_count > local.wrong_count)
      ) {
        remoteWins = true;
      }
    }
  }

  return remoteWins ? { winner: cleanRemote, changed: true } : { winner: local, changed: false };
}
