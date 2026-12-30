import type { UIGuidance } from '../types/api';

interface GuidanceBannerProps {
  guidance: UIGuidance;
  onSelectExample: (example: string) => void;
}

export function GuidanceBanner({ guidance, onSelectExample }: GuidanceBannerProps) {
  return (
    <section className="guidance-banner" aria-live="polite">
      <h3 className="guidance-title">{guidance.title}</h3>
      <p className="guidance-message">{guidance.message}</p>

      {guidance.hints.length > 0 && (
        <ul className="guidance-hints">
          {guidance.hints.map((hint) => (
            <li key={hint}>{hint}</li>
          ))}
        </ul>
      )}

      {guidance.examples.length > 0 && (
        <div className="guidance-examples">
          <span className="guidance-examples-label">Try:</span>
          {guidance.examples.map((example) => (
            <button
              key={example}
              type="button"
              className="chip-button"
              onClick={() => onSelectExample(example)}
            >
              {example}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
