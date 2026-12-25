import { useEffect, useState } from "react";
import { Link2, Link2Off } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { lookupEHR } from "../../../lib/api";
import { ehrVendorStatus, linkRecord } from "../../../lib/api-tools";
import { looksLikeSomeoneElse, myConnection } from "../../../lib/ehr";
import { plain } from "../../../lib/format";
import { useRequest } from "../../../hooks/useRequest";
import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { ConnectionCard } from "../../ehr/ConnectionCard";
import { Doubt } from "../../ehr/FindPerson";
import { AskAboutAllergies, RecordFacts } from "../../ehr/RecordFacts";
import { SaveToRecord } from "../../ehr/SaveToRecord";
import { ActionButton, ErrorNote, Panel } from "../../ui/kit";
import { TextField } from "../../ui/forms";

export default function EhrTab() {
  const { hospitalId, patientId, patient, error, reloadPatient, ehrFhirId } = usePatientWorkspace();
  const { pathname, search: query } = useLocation();
  const connection = useRequest(myConnection, "We couldn't check your connection.");
  const { run: loadConnection } = connection;
  const status = useRequest(ehrVendorStatus, "We couldn't check the connection.");
  const found = useRequest(lookupEHR, "We couldn't look this patient up.");
  const { run: loadStatus } = status;
  const { run: search } = found;
  const [typedId, setTypedId] = useState("");
  const link = useRequest(linkRecord, "We couldn't save that link.");

  useEffect(() => {
    void loadStatus(hospitalId);
    void loadConnection(hospitalId);
  }, [hospitalId, loadStatus, loadConnection]);
  useEffect(() => void search(hospitalId, patientId), [hospitalId, patientId, ehrFhirId, search]);

  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!patient) return <div className="h-40 animate-pulse rounded-xl bg-surface-lowest shadow-soft" role="status" aria-label="Loading" />;

  const setLink = async (id: string) => {
    if (await link.run(hospitalId, patientId, id)) {
      setTypedId("");
      reloadPatient();
    }
  };
  const record = found.data?.record ?? null;
  const searchable = found.data?.reason !== "not_connected";
  const mine = connection.data?.connected ? connection.data : null;
  const online = !!mine || (status.data?.online ?? false);
  // A link only counts in the system it was made in: the same id is someone else elsewhere.
  const ehrLinked = !!ehrFhirId && (mine ? patient.ehr_home === mine.home : !patient.ehr_home);
  const linkedElsewhere = !!ehrFhirId && !ehrLinked;
  const system = mine?.place ?? plain(status.data?.vendor ?? "the record system");
  const doubt = record && looksLikeSomeoneElse({ name: patient.name, age: patient.medical_info?.age }, record);

  return (
    <div className="space-y-4">
      {status.error && <ErrorNote>{status.error}</ErrorNote>}
      {connection.error && <ErrorNote>{connection.error}</ErrorNote>}
      {connection.data && !mine && (status.data?.online ? null : <ConnectionCard hospitalId={hospitalId} connection={connection.data} back={pathname + query} onChange={() => void loadConnection(hospitalId)} />)}
      {linkedElsewhere && (
        <p className="well p-4 text-[15px] text-text-muted">
          {mine ? `This chart is linked to a record in another system, not ${mine.place}. Linking them here replaces that.` : "This chart is linked to a hospital record. Connect to that hospital to see it."}
        </p>
      )}

      {(ehrLinked || online || searchable) && !(linkedElsewhere && !mine) && (
        <Panel title={mine ? `Their record at ${mine.place}` : "Their hospital record"}>
          {ehrLinked && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <p className="flex items-center gap-2 text-[15px]">
                <Link2 size={17} className="text-primary" aria-hidden />
                Linked to record {ehrFhirId}
              </p>
              <ActionButton onClick={() => void setLink("")} busy={link.busy} variant="dark" icon={Link2Off}>
                Remove the link
              </ActionButton>
            </div>
          )}
          {found.busy && <p className="text-[15px] text-text-muted">Looking for a match</p>}
          {found.error && <ErrorNote>{found.error}</ErrorNote>}
          {!found.busy && <AskAboutAllergies gaps={found.data?.allergies_to_ask_about} />}
          {!found.busy && record && <RecordFacts record={record} />}
          {!found.busy && doubt && <Doubt>{doubt}</Doubt>}
          {!found.busy && record?.fhir_id && !ehrLinked && online && (
            <>
              <p className="mt-4 text-[15px] text-text-muted">Check the name and date of birth with the patient before you link them.</p>
              <ActionButton onClick={() => void setLink(record.fhir_id!)} busy={link.busy} icon={Link2} className="mt-3">
                Yes, this is them
              </ActionButton>
            </>
          )}
          {!found.busy && !record && !ehrLinked && !found.error && (
            <>
              <p className="mb-3 text-[15px] text-text-muted">
                We didn't find anyone with the same name and date of birth.{" "}
                {mine && (
                  <>
                    <Link to={`/${hospitalId}/clinician/tools?tab=records`} className="font-medium text-primary underline underline-offset-2">
                      Search by name
                    </Link>{" "}
                    instead, or type
                  </>
                )}
                {mine ? " their record ID if you have it." : "If you have their record ID from the hospital's system, type it here."}
              </p>
              <div className="flex flex-wrap items-end gap-3">
                <TextField label="Record ID" value={typedId} onChange={setTypedId} onEnter={() => typedId.trim() && void setLink(typedId.trim())} maxLength={64} />
                <ActionButton onClick={() => (typedId.trim() ? void setLink(typedId.trim()) : link.setError("Type the record ID first."))} busy={link.busy} icon={Link2}>
                  Link
                </ActionButton>
              </div>
            </>
          )}
          {link.error && (
            <div className="mt-3">
              <ErrorNote onDismiss={() => link.setError(null)}>{link.error}</ErrorNote>
            </div>
          )}
        </Panel>
      )}

      <SaveToRecord
        key={ehrFhirId}
        hospitalId={hospitalId}
        patient={patient}
        connection={mine}
        system={system}
        online={online}
        fhirId={ehrLinked ? ehrFhirId : null}
      />
    </div>
  );
}
