import { formatStampProgress, isTenthCoffeeFree } from "../logic/stamps";

interface PointsBadgeProps {
  points: number;
}

export function PointsBadge({ points }: PointsBadgeProps) {
  const nextFree = isTenthCoffeeFree(points);
  return (
    <div
      className={nextFree ? "loyalty-pill loyalty-pill--free" : "loyalty-pill"}
      data-testid="loyalty-badge"
    >
      <span>{formatStampProgress(points)}</span>
      {nextFree && <span className="loyalty-pill__tag">Next coffee free</span>}
    </div>
  );
}
