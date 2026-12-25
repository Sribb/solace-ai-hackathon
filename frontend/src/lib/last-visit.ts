import type { IntakeResponse } from "../types";

/**
 * The answer to the check-in this tab just finished, so its page can show at once.
 * Kept in memory only. Nothing is saved on the device, which may be a shared tablet.
 */
let last: IntakeResponse | null = null;

export const rememberVisit = (result: IntakeResponse) => {
  last = result;
};

export const lastVisit = (patientId: string) => (last?.patient_id === patientId ? last : null);

export const forgetVisit = () => {
  last = null;
};
