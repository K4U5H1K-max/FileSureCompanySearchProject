import { useState } from 'react';
import type { CompanyResultItem } from '../types/api';
import { HighlightText } from './HighlightText';

interface ResultCardProps {
  item: CompanyResultItem;
  isSuggestion?: boolean;
  isSelected?: boolean;
  onSelect: (item: CompanyResultItem) => void;
  onQuickSearch: (query: string) => void;
}

export function ResultCard({
  item,
  isSuggestion = false,
  isSelected = false,
  onSelect,
  onQuickSearch,
}: ResultCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleCopyCin = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(item.company_number);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard API unavailable
    }
  };

  const scorePct = Math.round(item.similarity_score * 1000) / 10;
  const hasBreakdown = Object.keys(item.score_breakdown).length > 0;
  const highlightName = item.matched_field === 'name';
  const highlightOldName = item.matched_field === 'old_name';
  const highlightCin = item.matched_field === 'company_number';

  const confidenceTier =
    item.similarity_score >= 0.85
      ? 'high'
      : item.similarity_score >= 0.55
        ? 'medium'
        : 'low';

  return (
    <article
      className={`result-row ${isSuggestion ? 'is-suggestion' : ''} ${isSelected ? 'is-selected' : ''}`}
      onClick={() => onSelect(item)}
      role="button"
      tabIndex={0}
      aria-pressed={isSelected}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onSelect(item);
        }
      }}
    >
      {/* Concentric editorial row grid: fixed balanced columns for every row */}
      <div className="row-grid">
        {/* Primary Column: Company identity & editorial metadata */}
        <div className="row-primary">
          <div className="row-title-line">
            <h3 className="row-name">
              {highlightName ? (
                <HighlightText text={item.name} spans={item.highlight_spans} />
              ) : (
                item.name
              )}
            </h3>
            {isSelected && <span className="selected-dot" title="Showing on map" aria-hidden="true" />}
          </div>

          {item.old_name && (
            <p className="row-old-name">
              Formerly{' '}
              {highlightOldName ? (
                <HighlightText text={item.old_name} spans={item.highlight_spans} />
              ) : (
                item.old_name
              )}
            </p>
          )}

          {item.former_name_note && (
            <p className="row-note">{item.former_name_note}</p>
          )}

          <div className="row-meta-line">
            <code className="row-cin">
              {highlightCin ? (
                <HighlightText text={item.company_number} spans={item.highlight_spans} />
              ) : (
                item.company_number
              )}
            </code>
            <span className="meta-sep" aria-hidden="true">·</span>
            <span className="row-state">{item.state}</span>
            <span className="meta-sep" aria-hidden="true">·</span>
            <span className="row-year">Est. {item.incorporated_year}</span>
            <span className="meta-sep" aria-hidden="true">·</span>
            <span className="row-capital">{item.capital_display}</span>
          </div>
        </div>

        {/* Status Column (concentric alignment across rows) */}
        <div className="row-status-col">
          <span className={`status-badge tone-${item.status_tone}`}>{item.status}</span>
          {item.is_verified_identity ? (
            <span className="row-sub-flag is-verified">Verified CIN</span>
          ) : (
            <span className="row-sub-flag">{item.match_badge}</span>
          )}
        </div>

        {/* Confidence Column (visual match confidence bar + %) */}
        <div className="row-confidence-col" title={`Match confidence: ${item.similarity_score.toFixed(4)}`}>
          <div className="confidence-top">
            <span className="confidence-label">Match</span>
            <span className={`confidence-pct tier-${confidenceTier}`}>{scorePct.toFixed(1)}%</span>
          </div>
          <div className="confidence-track" aria-hidden="true">
            <div
              className={`confidence-fill tier-${confidenceTier}`}
              style={{ width: `${Math.min(Math.max(scorePct, 6), 100)}%` }}
            />
          </div>
        </div>
      </div>

      {/* Quiet secondary action row */}
      <div className="row-actions" onClick={(e) => e.stopPropagation()}>
        <button type="button" className="row-action-link" onClick={handleCopyCin}>
          {copied ? 'CIN copied' : 'Copy CIN'}
        </button>
        <button
          type="button"
          className="row-action-link"
          onClick={() => onQuickSearch(item.company_number)}
        >
          Search by CIN
        </button>
        <button
          type="button"
          className="row-action-link"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
        >
          {expanded ? 'Hide details' : hasBreakdown ? 'Details & score' : 'Details'}
        </button>
        <span className="row-map-hint">Click row to locate on map</span>
      </div>

      {expanded && (
        <div className="row-expanded" onClick={(e) => e.stopPropagation()}>
          <div className="expanded-kv-grid">
            <div>
              <span className="meta-key">Incorporated:</span> {item.incorporated}
            </div>
            <div>
              <span className="meta-key">Matched Field:</span> <code>{item.matched_field}</code>
            </div>
            <div>
              <span className="meta-key">Match Type:</span> <code>{item.match_type}</code>
            </div>
            <div>
              <span className="meta-key">Capital (INR):</span>{' '}
              <code>{item.paid_up_capital_inr.toLocaleString('en-IN')}</code>
            </div>
          </div>

          {hasBreakdown && (
            <div className="score-breakdown">
              <div className="score-breakdown-title">Score Breakdown (debug)</div>
              <table className="breakdown-table">
                <thead>
                  <tr>
                    <th>Signal</th>
                    <th>Value</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(item.score_breakdown).map(([signal, value]) => (
                    <tr key={signal}>
                      <td><code>{signal}</code></td>
                      <td><code>{value.toFixed(4)}</code></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </article>
  );
}
