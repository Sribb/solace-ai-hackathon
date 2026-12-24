import { ESI_COLORS, UNKNOWN_ESI } from "../../lib/constants";

type Props = {
  esiLevel: number;
  size?: "sm" | "lg";
  showLabel?: boolean;
};

export function ESIBadge({ esiLevel, size = "sm", showLabel = true }: Props) {
  const cfg = ESI_COLORS[esiLevel] || UNKNOWN_ESI;
  const dim = size === "lg" ? "h-20 w-20 rounded-xl text-[40px]" : "h-11 w-11 rounded-md text-[22px]";
  return (
    <div className="flex items-center gap-4">
      <div
        key={esiLevel}
        className={`${dim} flex shrink-0 animate-rise items-center justify-center font-semibold leading-none tracking-editorial text-white`}
        style={{ background: cfg.chip, boxShadow: "inset 0 1px 0 rgba(255,255,255,0.28), 0 1px 2px rgba(20,20,19,0.18)" }}
        aria-label={`Priority ${esiLevel}, ${cfg.label}`}
        role="img"
      >
        {esiLevel}
      </div>
      {showLabel && (
        <div className="flex flex-col leading-tight">
          <span className="text-[13px] text-text-muted">Priority</span>
          <span className={`font-medium tracking-editorial ${size === "lg" ? "text-2xl" : "text-sm"}`}>
            {cfg.label}
          </span>
        </div>
      )}
    </div>
  );
}
