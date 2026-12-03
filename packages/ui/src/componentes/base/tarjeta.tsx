import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

export function Tarjeta({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-tarjeta border border-line bg-white p-4 md:p-6", className)}>{children}</div>;
}
