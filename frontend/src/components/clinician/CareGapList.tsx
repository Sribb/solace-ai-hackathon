import { useEffect } from "react";
import { getCareGaps } from "../../lib/api-ops";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ErrorNote, Panel } from "../ui/kit";
import { Pill, toneOf } from "../ui/outcome";

/** Checks and vaccines one patient is due for, most important first. */
export function CareGapList({ hospitalId, patientId }: { hospitalId: string; patientId: string }) {
  const { data, busy, error, run, clear } = useRequest(getCareGaps, "We couldn't check what is due.");
  useEffect(() => {
    clear();
    if (patientId) void run(hospitalId, patientId);
  }, [hospitalId, patientId, run, clear]);

  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!data) return busy ? <p className="text-[15px] text-text-muted">Checking what is due</p> : null;
  return (
    <Panel title={data.total_open_gaps ? `${data.total_open_gaps} due` : "Nothing is due"}>
      {data.patient_age == null && (
        <p className="mb-4 text-[15px] text-warning">No age is on file, so checks that depend on age are not listed.</p>
      )}
      {data.gaps.length === 0 ? (
        <p className="text-[15px] text-text-muted">This patient is up to date on everything we check.</p>
      ) : (
        <ul className="divide-y divide-line">
          {data.gaps.map((g) => (
            <li key={g.measure} className="py-3.5 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <h3 className="text-[15px] font-medium">{g.name}</h3>
                <Pill tone={g.priority === "low" ? "calm" : toneOf(g.priority)}>{plain(g.priority)}</Pill>
              </div>
              <p className="mt-1 text-[15px] leading-relaxed">{g.action}.</p>
              <p className="mt-0.5 text-sm leading-relaxed text-text-muted">
                {g.description}
                {g.last_done ? ` Last done ${g.last_done}.` : ""}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
