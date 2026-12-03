import { cn } from "../../lib/utils";

export function Esqueleto({ className }: { className?: string }) {
  return (
    <div
      data-esqueleto
      aria-hidden="true"
      className={cn("animate-pulse rounded-control bg-navy-50 motion-reduce:animate-none", className)}
    />
  );
}
