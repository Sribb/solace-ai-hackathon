import type { ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import type { AllergyGaps, EHRRecord } from "../../lib/api";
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

/** Shown when a linked record and the check-in disagree about allergies. */
export function AskAboutAllergies({ gaps }: { gaps: AllergyGaps | null | undefined }) {
  if (!gaps) return null;
  return (
    <div role="note" className="mb-4 rounded-xl bg-error-container p-4 text-[15px] leading-relaxed">
      <p className="flex items-center gap-2 font-medium text-error">
        <AlertTriangle size={17} className="shrink-0" aria-hidden /> Ask about allergies
      </p>
      {gaps.not_said.length > 0 && (
        <p className="mt-1">
          The hospital's record lists <strong className="font-medium">{gaps.not_said.join(", ")}</strong>. They didn't say so at check-in.
        </p>
      )}
      {gaps.not_in_record.length > 0 && (
        <p className="mt-1">
          They told us about <strong className="font-medium">{gaps.not_in_record.join(", ")}</strong>. The hospital's record doesn't list it.
        </p>
      )}
    </div>
  );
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
