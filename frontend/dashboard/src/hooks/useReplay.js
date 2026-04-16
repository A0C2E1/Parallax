/**
 * useReplay — manages the requestAnimationFrame replay loop.
 *
 * Advances currentTime by deltaMs * speed each frame. Stops when
 * currentTime reaches the end of the timeline range.
 */

import { useEffect, useRef, useCallback } from 'react';
import useStore from '../store';

export default function useReplay() {
  const replay = useStore((s) => s.replay);
  const advanceReplay = useStore((s) => s.advanceReplay);
  const startReplay = useStore((s) => s.startReplay);
  const stopReplay = useStore((s) => s.stopReplay);
  const setReplaySpeed = useStore((s) => s.setReplaySpeed);
  const timelineRange = useStore((s) => s.timelineRange);

  const rafRef = useRef(null);
  const lastFrameRef = useRef(null);

  const tick = useCallback(
    (now) => {
      const state = useStore.getState();
      if (!state.replay.active) {
        lastFrameRef.current = null;
        return;
      }

      if (lastFrameRef.current !== null) {
        const deltaMs = now - lastFrameRef.current;
        advanceReplay(deltaMs);
      }

      lastFrameRef.current = now;
      rafRef.current = requestAnimationFrame(tick);
    },
    [advanceReplay],
  );

  useEffect(() => {
    if (replay.active) {
      lastFrameRef.current = null;
      rafRef.current = requestAnimationFrame(tick);
    }

    return () => {
      if (rafRef.current) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [replay.active, tick]);

  const play = useCallback(() => {
    const start = replay.currentTime || timelineRange.start;
    startReplay(start);
  }, [replay.currentTime, timelineRange.start, startReplay]);

  const pause = useCallback(() => {
    stopReplay();
  }, [stopReplay]);

  const stop = useCallback(() => {
    stopReplay();
  }, [stopReplay]);

  return {
    isPlaying: replay.active,
    currentTime: replay.currentTime,
    speed: replay.speed,
    play,
    pause,
    stop,
    setSpeed: setReplaySpeed,
  };
}
