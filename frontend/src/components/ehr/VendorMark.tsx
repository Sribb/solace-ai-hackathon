import type { Vendor } from "../../lib/ehr";

/** A record system's initial on its own color. We don't use their logos: this is our page, not theirs. */
export function VendorMark({ vendor, size = 36 }: { vendor: Pick<Vendor, "label" | "color">; size?: number }) {
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-md font-semibold text-white"
      style={{ background: vendor.color, width: size, height: size, fontSize: size * 0.44 }}
    >
      {vendor.label.slice(0, 1).toUpperCase()}
    </span>
  );
}
