import { HTMLAttributes } from "react";

type Props = HTMLAttributes<HTMLDivElement> & {
  tone?: "lowest" | "low" | "high";
  dense?: boolean;
};

export function Card({ tone = "lowest", dense, className = "", ...rest }: Props) {
  const surface = tone === "lowest" ? "panel" : tone === "low" ? "well" : "rounded-xl bg-surface-high";
  return <div className={`${surface} ${dense ? "p-4" : "p-5 sm:p-6"} ${className}`} {...rest} />;
}
