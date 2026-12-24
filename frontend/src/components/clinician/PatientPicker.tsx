import { useEffect, useState } from "react";
import { getPatientDetail, getPatients } from "../../lib/api";
import { errorText } from "../../lib/errors";
import type { PatientDetail, PatientSummary } from "../../types";
import { FieldLabel, inputClass } from "../ui/kit";

/** The hospital's real patients, for any tool that works on one of them. */
export function useHospitalPatients(hospitalId: string) {
  const [patients, setPatients] = useState<PatientSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getPatients(hospitalId, "all").then(
      ({ patients }) => live && setPatients(patients),
      (e) => live && setError(errorText(e, "We couldn't load your patients.")),
    );
    return () => {
      live = false;
    };
  }, [hospitalId]);
  return { patients, error };
}

/** The full chart of the chosen patient, or null until it arrives. */
export function useChart(hospitalId: string, patientId: string) {
  const [chart, setChart] = useState<PatientDetail | null>(null);
  useEffect(() => {
    let live = true;
    setChart(null);
    if (patientId) {
      getPatientDetail(hospitalId, patientId).then(
        (p) => live && setChart(p),
        () => {},
      );
    }
    return () => {
      live = false;
    };
  }, [hospitalId, patientId]);
  return chart;
}

export function PatientPicker({
  hospitalId,
  value,
  onChange,
  label = "Patient",
  optional = false,
}: {
  hospitalId: string;
  value: string;
  onChange: (patientId: string, patient: PatientSummary | null) => void;
  label?: string;
  /** Lets the tool run with nobody chosen. */
  optional?: boolean;
}) {
  const { patients, error } = useHospitalPatients(hospitalId);
  const empty =
    error ?? (patients === null ? "Loading patients" : patients.length === 0 ? "No patients on the board yet" : optional ? "No patient" : "Choose a patient");
  return (
    <label className="flex min-w-0 flex-col gap-1.5">
      <FieldLabel>{label}</FieldLabel>
      <select
        value={value}
        disabled={!patients?.length}
        onChange={(e) => onChange(e.target.value, patients?.find((p) => p.patient_id === e.target.value) ?? null)}
        className={inputClass}
      >
        <option value="">{empty}</option>
        {patients?.map((p) => (
          <option key={p.patient_id} value={p.patient_id}>
            {p.name || "Unnamed patient"}
            {p.esi_level ? `, level ${p.esi_level}` : ""}
            {p.status && p.status !== "waiting" ? ", seen" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}
