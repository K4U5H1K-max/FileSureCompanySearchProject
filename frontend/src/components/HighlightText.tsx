import type { HighlightSpan } from '../types/api';

interface HighlightTextProps {
  text: string;
  spans: HighlightSpan[];
}

export function HighlightText({ text, spans }: HighlightTextProps) {
  if (!spans.length) {
    return <>{text}</>;
  }

  const normalized = [...spans]
    .filter((s) => s.start >= 0 && s.end > s.start && s.start < text.length)
    .sort((a, b) => a.start - b.start || a.end - b.end);

  if (!normalized.length) {
    return <>{text}</>;
  }

  // Merge overlapping spans
  const merged: HighlightSpan[] = [normalized[0]];
  for (let i = 1; i < normalized.length; i += 1) {
    const prev = merged[merged.length - 1];
    const curr = normalized[i];
    if (curr.start <= prev.end) {
      prev.end = Math.max(prev.end, curr.end);
    } else {
      merged.push({ ...curr });
    }
  }

  const parts: React.ReactNode[] = [];
  let cursor = 0;

  for (const span of merged) {
    const end = Math.min(span.end, text.length);
    if (span.start > cursor) {
      parts.push(<span key={`t-${cursor}`}>{text.slice(cursor, span.start)}</span>);
    }
    parts.push(
      <mark key={`m-${span.start}`} className="match-highlight">
        {text.slice(span.start, end)}
      </mark>
    );
    cursor = end;
  }

  if (cursor < text.length) {
    parts.push(<span key={`t-${cursor}`}>{text.slice(cursor)}</span>);
  }

  return <>{parts}</>;
}
