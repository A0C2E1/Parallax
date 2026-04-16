/**
 * ReplayControls — transport bar for historical replay mode.
 *
 * Play/pause/stop, speed selector (1× – 50×), time display, progress bar,
 * and "Go Live" to exit replay.
 */

import { useEffect, useRef, useCallback } from 'react';
import { Play, Pause, Square, Radio } from 'lucide-react';
import { format } from 'date-fns';
import clsx from 'clsx';
import useStore from '../../store';

const SPEEDS = [1, 2, 5, 10, 50];

export default function ReplayControls() {
  const replay = useStore((s) => s.replay);
  const timelineRange = useStore((s) => s.timelineRange);
  const startReplay = useStore((s) => s.startReplay);
  const stopReplay = useStore((s) => s.stopReplay);
  const setReplaySpeed = useStore((s) => s.setReplaySpeed);
  const advanceReplay = useStore((s) => s.advanceReplay);
  const setTimelineRange = useStore((s) => s.setTimelineRange);

  const rafRef = useRef(null);
  const lastFrameRef = useRef(null);

  // ------------------------------------------------------------------
  // rAF replay loop
  // ------------------------------------------------------------------
  const tick = useCallback(
    (now) => {
      if (!useStore.getState().replay.active) {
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
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, [replay.active, tick]);

  // ------------------------------------------------------------------
  // Handlers
  // ------------------------------------------------------------------
  const handlePlayPause = () => {
    if (replay.active) {
      // Pause — keep currentTime, just stop advancing
      stopReplay();
    } else {
      // Play — start from current position or from range start
      const startTime = replay.currentTime || timelineRange.start;
      startReplay(startTime);
    }
  };

  const handleStop = () => {
    stopReplay();
  };

  const handleGoLive = () => {
    stopReplay();
    setTimelineRange(
      new Date(Date.now() - 7 * 86_400_000),
      new Date(),
    );
  };

  // Progress fraction
  const rangeMs = timelineRange.end.getTime() - timelineRange.start.getTime();
  const progress =
    replay.currentTime && rangeMs > 0
      ? (replay.currentTime.getTime() - timelineRange.start.getTime()) / rangeMs
      : 0;

  const displayTime = replay.currentTime || new Date();

  return (
    <div className="replay-controls">
      {/* Transport buttons */}
      <div className="replay-controls__transport">
        <button
          className={clsx('replay-btn', { 'replay-btn--active': replay.active })}
          onClick={handlePlayPause}
          title={replay.active ? 'Pause' : 'Play'}
        >
          {replay.active ? <Pause size={14} /> : <Play size={14} />}
        </button>

        <button className="replay-btn" onClick={handleStop} title="Stop">
          <Square size={12} />
        </button>
      </div>

      {/* Speed selector */}
      <div className="replay-controls__speed">
        {SPEEDS.map((spd) => (
          <button
            key={spd}
            className={clsx('speed-btn', {
              'speed-btn--active': replay.speed === spd && replay.active,
            })}
            onClick={() => setReplaySpeed(spd)}
          >
            {spd}×
          </button>
        ))}
      </div>

      {/* Time display */}
      <div className="replay-controls__time">
        <span className="replay-time">
          {format(displayTime, 'yyyy-MM-dd')}
          <span className="replay-time__sep">T</span>
          {format(displayTime, 'HH:mm:ss')}
          <span className="replay-time__z">Z</span>
        </span>
      </div>

      {/* Progress bar */}
      <div className="replay-controls__progress">
        <div className="replay-progress-track">
          <div
            className="replay-progress-fill"
            style={{ width: `${Math.max(0, Math.min(100, progress * 100))}%` }}
          />
        </div>
      </div>

      {/* Go Live */}
      <button
        className={clsx('replay-btn replay-btn--live', {
          'replay-btn--live-active': !replay.active,
        })}
        onClick={handleGoLive}
        title="Go Live"
      >
        <Radio size={12} />
        <span>LIVE</span>
      </button>
    </div>
  );
}
