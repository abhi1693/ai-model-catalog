export function Skeleton({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={className ? "placeholder " + className : "placeholder"}
    />
  );
}
