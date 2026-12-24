import type { ReactNode } from "react";
import type { EHRRecord } from "../../lib/api";
import { Facts } from "../ui/outcome";

type Listed = "allergies" | "medications" | "conditions";

/**
 * One list from a hospital record. "None listed" is only said when the hospital really sent an
 * empty list. One that failed to load has to look different, above all for allergies.
 */
export function listed(record: EHRRecord, key: Listed): ReactNode {
  if (record.missing?.includes(key)) return <span className="font-medium text-error">Couldn't be read. Check the hospital's own chart.</span>;
  const items = record[key].filter((x) => x && x.toLowerCase() !== "none").join(", ");
  if (record.partial?.includes(key)) {
    return (
      <>
        {items} <span className="font-medium text-error">There are more. See the hospital's own chart.</span>
      </>
    );
  }
  return items || "None listed";
}

export function RecordFacts({ record }: { record: EHRRecord }) {
  return (
    <Facts
      items={[
        ["Name", record.name],
        ["Date of birth", record.dob],
        ["Record number", record.mrn],
        ["Allergies", listed(record, "allergies")],
        ["Medicines", listed(record, "medications")],
        ["Conditions", listed(record, "conditions")],
      ]}
    />
  );
}
