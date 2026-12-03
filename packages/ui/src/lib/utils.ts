import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

// Versión inicial; la Task 2 registra los tokens propios en tailwind-merge.
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
