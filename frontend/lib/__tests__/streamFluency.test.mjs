import test from "node:test";
import assert from "node:assert/strict";
import { computeTypewriterStep, createTextCoalescer } from "../streamFluency.ts";

test("computeTypewriterStep accumulates fractional carry without 22.6~60fps 1-char deadlock", () => {
  // At 23fps (dt = 43.478ms) with baseCps = 45, legacy Math.floor((dt / 1000) * 45)
  // truncated 1.956 down to 1 char/frame, halving output speed.
  // With carry + effectiveCps = baseCps + 2.0 * lag, fractional progress is preserved.
  const dtMs = 1000 / 23;
  let shown = 0;
  let carry = 0;
  const target = 200;
  let multiCharFrames = 0;

  for (let frame = 0; frame < 10; frame += 1) {
    const prev = shown;
    const res = computeTypewriterStep(shown, target, dtMs, { baseCps: 45, carry });
    assert.ok(res.nextLen >= prev, "shown length must be monotonic");
    assert.ok(res.carry >= 0 && res.carry < 1, "carry must stay in [0, 1)");
    if (res.nextLen - prev > 1) multiCharFrames += 1;
    shown = res.nextLen;
    carry = res.carry;
  }

  assert.equal(multiCharFrames, 10, `expected >1 char per frame at 23fps, got ${multiCharFrames}`);
  assert.ok(shown > 100, `expected fast catch-up beyond 10 chars, got ${shown}`);

  // At 60fps with tiny lag (lag=1, baseCps=45 -> effectiveCps=47 -> 0.783 chars/frame):
  // Frame 1 accumulates fractional carry instead of stalling at 0 forever; Frame 2 completes!
  const f1 = computeTypewriterStep(0, 1, 1000 / 60, { baseCps: 45, carry: 0 });
  assert.equal(f1.nextLen, 0);
  assert.ok(f1.carry > 0.7 && f1.carry < 0.85, `unexpected frame 1 carry: ${f1.carry}`);

  const f2 = computeTypewriterStep(f1.nextLen, 1, 1000 / 60, { baseCps: 45, carry: f1.carry });
  assert.equal(f2.nextLen, 1);
  assert.equal(f2.carry, 0, "carry must clear upon reaching targetLen");

  // At 45fps with lag=2 (baseCps=45 -> effectiveCps=49 -> 1.0888 chars/frame):
  // Carry accumulates across frames so occasional frames emit 2 chars rather than deadlocking at 1.
  let c = 0;
  let emittedTwo = false;
  for (let i = 0; i < 15; i += 1) {
    const res = computeTypewriterStep(0, 2, 1000 / 45, { baseCps: 45, carry: c });
    if (res.nextLen === 2) {
      emittedTwo = true;
      break;
    }
    c = res.carry;
  }
  assert.equal(emittedTwo, true, "fractional carry must break 1-char/frame deadlock in 22.6~60fps band");
});

test("computeTypewriterStep accelerates smoothly on 60Hz burst backlog", () => {
  const dtMs = 1000 / 60;
  const target = 2000;
  let shown = 0;
  let carry = 0;

  // First frame at lag=2000: effectiveCps = 45 + 4000 = 4045 -> ~67 chars in one 60Hz frame
  const first = computeTypewriterStep(shown, target, dtMs, { baseCps: 45, carry });
  const expectedFirstStep = Math.floor((dtMs / 1000) * (45 + 2.0 * target));
  assert.equal(first.nextLen, expectedFirstStep);
  assert.ok(first.nextLen > 60, `burst catch-up should exceed 60 chars/frame, got ${first.nextLen}`);

  // Over 1 second (60 frames at 60Hz) of a 2000-char burst, should drain >85% of backlog
  shown = 0;
  carry = 0;
  for (let i = 0; i < 60; i += 1) {
    const step = computeTypewriterStep(shown, target, dtMs, { baseCps: 45, carry });
    assert.ok(step.nextLen >= shown && step.nextLen <= target);
    shown = step.nextLen;
    carry = step.carry;
  }
  assert.ok(shown >= 1700, `expected >= 1700 chars revealed in 1s at 60Hz, got ${shown}`);
});

test("computeTypewriterStep jumps immediately to targetLen with zero tail when streamDone is true", () => {
  const res = computeTypewriterStep(12, 3500, 16.67, {
    baseCps: 45,
    streamDone: true,
    carry: 0.87,
  });
  assert.deepEqual(res, { nextLen: 3500, carry: 0 });

  const zeroDt = computeTypewriterStep(0, 800, 0, { streamDone: true, carry: 0.5 });
  assert.deepEqual(zeroDt, { nextLen: 800, carry: 0 });
});

test("computeTypewriterStep shrink-clamps and clears carry when targetLen <= shownLen", () => {
  // replace_text resets target to 0
  assert.deepEqual(
    computeTypewriterStep(120, 0, 16.67, { baseCps: 45, carry: 0.64 }),
    { nextLen: 0, carry: 0 },
  );

  // target shrinks below shown
  assert.deepEqual(
    computeTypewriterStep(80, 25, 16.67, { baseCps: 45, carry: 0.91 }),
    { nextLen: 25, carry: 0 },
  );

  // already caught up (target === shown)
  assert.deepEqual(
    computeTypewriterStep(42, 42, 16.67, { baseCps: 45, carry: 0.33 }),
    { nextLen: 42, carry: 0 },
  );
});

test("computeTypewriterStep handles zero/negative/non-finite edge inputs safely", () => {
  assert.deepEqual(
    computeTypewriterStep(-5, 10, 0, { carry: 0.4 }),
    { nextLen: 0, carry: 0.4 },
  );
  assert.deepEqual(
    computeTypewriterStep(0, 10, -16, { carry: 0.25 }),
    { nextLen: 0, carry: 0.25 },
  );
  assert.deepEqual(
    computeTypewriterStep(Number.NaN, Number.NaN, Number.NaN, { carry: Number.NaN }),
    { nextLen: 0, carry: 0 },
  );
});

test("createTextCoalescer preserves order, supports non-destructive peek, and clears on flush", () => {
  const coalescer = createTextCoalescer();

  assert.equal(coalescer.hasPending(), false);
  assert.equal(coalescer.peek(), "");
  assert.equal(coalescer.flush(), "");

  // Ignoring empty chunks keeps hasPending false
  coalescer.append("");
  assert.equal(coalescer.hasPending(), false);

  // Batch 1: consecutive data.text fragments coalesce in FIFO order
  coalescer.append("你好，");
  coalescer.append("今天");
  coalescer.append("天气不错。");

  assert.equal(coalescer.hasPending(), true);
  assert.equal(coalescer.peek(), "你好，今天天气不错。");
  // peek must not drain buffer
  assert.equal(coalescer.hasPending(), true);
  assert.equal(coalescer.peek(), "你好，今天天气不错。");

  // Flush before a non-text event returns full coalesced text and resets state
  assert.equal(coalescer.flush(), "你好，今天天气不错。");
  assert.equal(coalescer.hasPending(), false);
  assert.equal(coalescer.peek(), "");
  assert.equal(coalescer.flush(), "");

  // Batch 2 after control event starts fresh with no leakage from Batch 1
  coalescer.append("下一段");
  coalescer.append("内容");
  assert.equal(coalescer.hasPending(), true);
  assert.equal(coalescer.flush(), "下一段内容");
  assert.equal(coalescer.hasPending(), false);
});
