/**
 * CIDDisplay — reusable component for displaying IPFS Content Identifiers.
 *
 * Truncated display with copy-to-clipboard, full CID tooltip, and
 * optional IPFS gateway link.
 */

import { useState, useCallback, memo } from 'react';
import { Copy, Check, ExternalLink } from 'lucide-react';
import './cid-display.css';

const GATEWAY_BASE = 'http://localhost:8080/ipfs/';

function CIDDisplay({ cid, gateway = false }) {
  const [copied, setCopied] = useState(false);

  const truncated = cid
    ? `${cid.slice(0, 8)}…${cid.slice(-4)}`
    : '—';

  const handleCopy = useCallback(async (e) => {
    e.stopPropagation();
    if (!cid) return;
    try {
      await navigator.clipboard.writeText(cid);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback for insecure contexts
      const ta = document.createElement('textarea');
      ta.value = cid;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }, [cid]);

  if (!cid) return <span className="cid cid--empty">—</span>;

  return (
    <span className="cid" title={cid}>
      <span className="cid__text">{truncated}</span>

      <button className="cid__copy" onClick={handleCopy} title="Copy CID">
        {copied ? <Check size={10} /> : <Copy size={10} />}
      </button>

      {copied && <span className="cid__toast">Copied</span>}

      {gateway && (
        <a
          className="cid__link"
          href={`${GATEWAY_BASE}${cid}`}
          target="_blank"
          rel="noopener noreferrer"
          title="Open in IPFS gateway"
          onClick={(e) => e.stopPropagation()}
        >
          <ExternalLink size={10} />
        </a>
      )}
    </span>
  );
}

export default memo(CIDDisplay);
