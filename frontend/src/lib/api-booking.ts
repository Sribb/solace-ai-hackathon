import { api } from "./api";

// Booking a visit without an account.

export type Slot = { iso: string; label: string; duration_min: number };
export type OpenTimes = { time_zone: string; slots: Slot[] };
export type Booking = {
  slot_iso: string;
  slot_label: string;
  patient_name: string;
  reason_short: string;
  status: string;
  confirmation_code: string;
};

export async function openTimes(hospitalId: string): Promise<OpenTimes> {
  const { data } = await api.get<OpenTimes>(`/api/${hospitalId}/appointments/availability`, { params: { days: 7 } });
  return data;
}

export async function bookTime(
  hospitalId: string,
  body: { slot_iso: string; patient_name: string; patient_phone: string; reason: string },
): Promise<{ texted: boolean; appointment: Booking }> {
  const { data } = await api.post<{ texted: boolean; appointment: Booking }>(`/api/${hospitalId}/appointments/book`, body);
  return data;
}

export async function findBooking(hospitalId: string, code: string): Promise<Booking> {
  const { data } = await api.get<Booking>(`/api/${hospitalId}/appointments/${encodeURIComponent(code)}`);
  return data;
}

export async function cancelBooking(hospitalId: string, code: string): Promise<void> {
  await api.post(`/api/${hospitalId}/appointments/cancel`, { confirmation_code: code });
}
