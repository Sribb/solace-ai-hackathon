import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { getPatientDetail } from "../../lib/api";
import { errorText } from "../../lib/errors";
import type { PatientDetail } from "../../types";

/**
 * The open chart, shared by the header and every tab. A tab takes no props: it reads the
 * patient from here, and calls `reloadPatient` after it changes something on the chart.
 */
export type PatientWorkspaceValue = {
  hospitalId: string;
  patientId: string;
  patient: PatientDetail | null;
  /** True only until the chart first arrives, so a refresh never wipes what a tab is showing. */
  loading: boolean;
  error: string | null;
  reloadPatient: () => void;
  /** The patient's id in the hospital's own record system, once it has been linked. */
  ehrFhirId: string | null;
  ehrLinked: boolean;
};

const PatientWorkspaceContext = createContext<PatientWorkspaceValue | null>(null);

export function PatientWorkspaceProvider({ hospitalId, patientId, children }: { hospitalId: string; patientId: string; children: ReactNode }) {
  const [patient, setPatient] = useState<PatientDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const reloadPatient = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    if (!patientId) return setError("That patient isn't on the board.");
    let live = true;
    getPatientDetail(hospitalId, patientId).then(
      (p) => {
        if (!live) return;
        setPatient(p);
        setError(null);
      },
      (e) => live && setError(errorText(e, "We couldn't open this chart.")),
    );
    return () => {
      live = false;
    };
  }, [hospitalId, patientId, version]);

  const ehrFhirId = patient?.ehr_fhir_id || null;
  return (
    <PatientWorkspaceContext.Provider
      value={{ hospitalId, patientId, patient, loading: !patient && !error, error, reloadPatient, ehrFhirId, ehrLinked: !!ehrFhirId }}
    >
      {children}
    </PatientWorkspaceContext.Provider>
  );
}

export function usePatientWorkspace(): PatientWorkspaceValue {
  const ctx = useContext(PatientWorkspaceContext);
  if (!ctx) throw new Error("usePatientWorkspace must be used inside PatientWorkspaceProvider");
  return ctx;
}
