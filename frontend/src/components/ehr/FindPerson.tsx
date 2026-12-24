import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowLeft, ChevronRight, Link2, Search, TriangleAlert } from "lucide-react";
import { linkRecord } from "../../lib/api-tools";
import { findPeople, looksLikeSomeoneElse, openPerson, type FoundPerson } from "../../lib/ehr";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { PatientPicker, useChart } from "../clinician/PatientPicker";
import { TextField } from "../ui/forms";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { RecordFacts } from "./RecordFacts";

/** Look someone up in the hospital's own records, then tie them to a chart here. */
export function FindPerson({ hospitalId, place, tip }: { hospitalId: string; place: string; tip: string }) {
  const [params, setParams] = useSearchParams();
  const open = params.get("person") ?? "";
  const [family, setFamily] = useState("");
  const [given, setGiven] = useState("");
  const [born, setBorn] = useState("");
  const { data: people, busy, error, setError, run } = useRequest(findPeople, "We couldn't search just now. Try again in a moment.");

  const setOpen = (id: string) =>
    setParams((now) => {
      const next = new URLSearchParams(now);
      if (id) next.set("person", id);
      else next.delete("person");
      return next;
    });
  const search = () => {
    if (family.trim().length < 2) return setError("Type at least two letters of their last name.");
    void run(hospitalId, { family: family.trim(), given: given.trim(), birth_date: born });
  };

  if (open) return <OpenPerson hospitalId={hospitalId} fhirId={open} onBack={() => setOpen("")} />;
  return (
    <Panel title={`Find someone at ${place}`}>
      <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-[1fr_1fr_1fr_auto]">
        <TextField label="Last name" value={family} onChange={setFamily} onEnter={search} maxLength={80} />
        <TextField label="First name" value={given} onChange={setGiven} onEnter={search} maxLength={80} />
        <TextField label="Date of birth" type="date" value={born} onChange={setBorn} />
        <ActionButton onClick={search} busy={busy} icon={Search}>
          Search
        </ActionButton>
      </div>
      {tip && !people && <p className="mt-3 text-[15px] text-text-muted">{tip}</p>}
      {error && (
        <div className="mt-4">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}
      {people && !error && (
        <div className="mt-4" role="status">
          {people.length === 0 ? (
            <p className="text-[15px] text-text-muted">Nobody by that name. Check the spelling, or try the last name on its own.</p>
          ) : (
            <ul className="divide-y divide-line">
              {people.map((p) => (
                <li key={p.fhir_id}>
                  <button type="button" onClick={() => setOpen(p.fhir_id)} className="flex w-full items-center gap-3 rounded-md px-2 py-3 text-left hover:bg-ink/5">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{p.name || "No name recorded"}</span>
                      <span className="block truncate text-[13px] text-text-muted">{describe(p)}</span>
                    </span>
                    <ChevronRight size={17} className="shrink-0 text-text-muted" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Panel>
  );
}

export function Doubt({ children }: { children: string }) {
  return (
    <p role="alert" className="mt-3 flex items-start gap-2.5 rounded-xl bg-warning-container px-4 py-3 text-[15px] text-warning">
      <TriangleAlert size={17} className="mt-0.5 shrink-0" aria-hidden />
      {children}
    </p>
  );
}

const describe = (p: FoundPerson) =>
  [p.dob && `Born ${p.dob}`, p.sex && plain(p.sex), p.mrn && `record ${p.mrn}`].filter(Boolean).join(", ");

function OpenPerson({ hospitalId, fhirId, onBack }: { hospitalId: string; fhirId: string; onBack: () => void }) {
  const { data, busy, error, run } = useRequest(openPerson, "We couldn't open that record.");
  const link = useRequest(linkRecord, "We couldn't save that link.");
  const [patientId, setPatientId] = useState("");
  useEffect(() => void run(hospitalId, fhirId), [hospitalId, fhirId, run]);
  const chart = data?.chart;
  const chosen = useChart(hospitalId, patientId);
  const doubt = data && chosen && looksLikeSomeoneElse({ name: chosen.name, age: chosen.medical_info?.age }, data.record);

  const save = async () => {
    if (!patientId) return link.setError("Choose who this is on your board first.");
    if (await link.run(hospitalId, patientId, fhirId)) void run(hospitalId, fhirId);
  };
  return (
    <Panel>
      <button type="button" onClick={onBack} className="btn btn-quiet btn-sm -ml-2 mb-3">
        <ArrowLeft size={15} aria-hidden /> Back to search
      </button>
      {error && <ErrorNote>{error}</ErrorNote>}
      {busy && !data && <p className="text-[15px] text-text-muted">Opening their record</p>}
      {data && (
        <>
          <RecordFacts record={data.record} />
          <div className="mt-5 border-t border-line pt-4">
            {chart ? (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="flex items-center gap-2 text-[15px]">
                  <Link2 size={17} className="text-primary" aria-hidden /> Linked to {chart.name || "a patient"}'s chart here
                </p>
                <Link to={`/${hospitalId}/clinician/patient/${chart.patient_id}?tab=ehr`} className="btn btn-primary">
                  Open their chart
                </Link>
              </div>
            ) : (
              <>
                <p className="mb-3 text-[15px] text-text-muted">Is this person on your board? Check their name and date of birth with them before you link the two.</p>
                <div className="flex flex-wrap items-end gap-3">
                  <div className="min-w-56 flex-1">
                    <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Patient on your board" />
                  </div>
                  <ActionButton onClick={() => void save()} busy={link.busy || (!!patientId && !chosen)} variant={doubt ? "dark" : "primary"} icon={Link2}>
                    {doubt ? "Link them anyway" : "Link them"}
                  </ActionButton>
                </div>
                {doubt && <Doubt>{doubt}</Doubt>}
              </>
            )}
            {link.error && (
              <div className="mt-3">
                <ErrorNote onDismiss={() => link.setError(null)}>{link.error}</ErrorNote>
              </div>
            )}
          </div>
        </>
      )}
    </Panel>
  );
}
