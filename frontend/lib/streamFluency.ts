export interface TypewriterStepOptions {
  baseCps?: number;
  streamDone?: boolean;
  carry?: number;
}

export interface TypewriterStepResult {
  nextLen: number;
  carry: number;
}

export interface TextCoalescer {
  append(chunk: string): void;
  flush(): string;
  peek(): string;
  hasPending(): boolean;
}

const DEFAULT_BASE_CPS = 45;
const LAG_CATCHUP_FACTOR = 2.0;

/**
 * Compute the next visible character count for the streaming typewriter.
 *
 * - Uses a floating-point carry accumulator so sub-character progress is never
 *   truncated away at 22.6~60fps (avoiding the 1 char/frame deadlock).
 * - Scales catch-up speed linearly with backlog: effectiveCps = baseCps + 2.0 * lag.
 * - Jumps straight to targetLen with zero carry once streamDone is true.
 * - Shrink-clamps to targetLen and clears carry when targetLen <= shownLen
 *   (e.g. replace_text or bubble reset).
 */
export function computeTypewriterStep(
  shownLen: number,
  targetLen: number,
  dtMs: number,
  opts: TypewriterStepOptions = {},
): TypewriterStepResult {
  const safeShown = Number.isFinite(shownLen) ? Math.max(0, Math.floor(shownLen)) : 0;
  const safeTarget = Number.isFinite(targetLen) ? Math.max(0, Math.floor(targetLen)) : 0;

  if (safeTarget <= safeShown) {
    return { nextLen: safeTarget, carry: 0 };
  }

  if (opts.streamDone === true) {
    return { nextLen: safeTarget, carry: 0 };
  }

  const baseCps =
    typeof opts.baseCps === 'number' && Number.isFinite(opts.baseCps) && opts.baseCps >= 0
      ? opts.baseCps
      : DEFAULT_BASE_CPS;
  const prevCarry =
    typeof opts.carry === 'number' && Number.isFinite(opts.carry) && opts.carry >= 0
      ? opts.carry
      : 0;
  const safeDtMs = Number.isFinite(dtMs) && dtMs > 0 ? dtMs : 0;

  const lag = safeTarget - safeShown;
  const effectiveCps = baseCps + LAG_CATCHUP_FACTOR * lag;
  const budget = prevCarry + (safeDtMs / 1000) * effectiveCps;
  const step = Math.floor(budget);

  if (step <= 0) {
    return { nextLen: safeShown, carry: budget };
  }

  const nextLen = Math.min(safeTarget, safeShown + step);
  const nextCarry = nextLen >= safeTarget ? 0 : budget - step;
  return { nextLen, carry: nextCarry };
}

/**
 * Coalesces consecutive SSE data.text fragments within a single reader.read()
 * batch so callers commit one React state update per batch, flushing immediately
 * before any non-text control event (card/status/replace_text/crisis/image/done).
 */
export function createTextCoalescer(): TextCoalescer {
  let buffer = '';
  return {
    append(chunk: string): void {
      if (typeof chunk === 'string' && chunk.length > 0) {
        buffer += chunk;
      }
    },
    flush(): string {
      if (buffer.length === 0) return '';
      const out = buffer;
      buffer = '';
      return out;
    },
    peek(): string {
      return buffer;
    },
    hasPending(): boolean {
      return buffer.length > 0;
    },
  };
}
