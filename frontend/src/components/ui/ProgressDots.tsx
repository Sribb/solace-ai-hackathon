type Props = {
  total: number;
  current: number; // 1-based
};

/** One continuous bar. Fills smoothly as the patient moves through check-in. */
export function ProgressDots({ total, current }: Props) {
  return (
    <div
      role="progressbar"
      aria-valuemin={1}
      aria-valuemax={total}
      aria-valuenow={current}
      aria-label={`Step ${current} of ${total}`}
      className="h-1.5 w-28 overflow-hidden rounded-full bg-surface-high"
    >
      <div
        className="h-full origin-left rounded-full bg-primary transition-transform duration-500 ease-hero"
        style={{ transform: `scaleX(${Math.min(1, current / total)})` }}
      />
    </div>
  );
}
