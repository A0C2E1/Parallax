/**
 * LoadingFallback — lightweight spinner for React.lazy Suspense boundaries.
 *
 * Minimal component with no dependencies — must load instantly since it's
 * shown while heavier components are being fetched.
 */

export default function LoadingFallback({ label = 'Loading...' }) {
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        height: '100%',
        width: '100%',
        background: 'var(--bg-panel)',
        color: 'var(--text-muted)',
        fontFamily: 'var(--font-mono)',
        fontSize: '11px',
        gap: '8px',
        letterSpacing: '0.04em',
      }}
    >
      <div className="loading-spinner" />
      <span>{label}</span>
    </div>
  );
}
