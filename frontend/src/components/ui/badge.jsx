import React from "react";
import { cva } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold transition-colors",
  {
    variants: {
      variant: {
        default: "bg-rose-600/20 text-rose-200 border border-rose-500/35",
        secondary: "bg-white/10 text-slate-300",
        success: "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30",
        explore: "bg-violet-400/90 text-slate-950 font-bold",
        new: "bg-amber-400/95 text-slate-950 font-bold",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export function Badge({ className, variant, ...props }) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
