import { api } from "./api";

/** Messages between a patient and their care team. */

export type Thread = {
  thread_key: string;
  patient_id: string;
  patient_name: string;
  last_message: string;
  last_message_at: string;
  awaiting_reply: boolean;
  urgent: boolean;
  message_count: number;
  unread_count: number;
};

export type ThreadMessage = {
  id: string;
  direction: "inbound" | "outbound";
  sender_name: string;
  body: string;
  created_at: string;
  tags?: string[];
  /** Sent by a workflow, so it never counts as somebody answering. */
  automatic?: boolean;
  ai_draft?: string | null;
  ai_draft_red_flags?: string[];
};

export async function listThreads(hospitalId: string): Promise<Thread[]> {
  const { data } = await api.get<{ threads: Thread[] }>(`/api/${hospitalId}/portal/threads`);
  return data.threads;
}

export async function getThread(hospitalId: string, threadKey: string): Promise<ThreadMessage[]> {
  const { data } = await api.get<{ messages: ThreadMessage[] }>(`/api/${hospitalId}/portal/thread/${encodeURIComponent(threadKey)}`);
  return data.messages;
}

export async function replyToMessage(hospitalId: string, messageId: string, body: string, usedDraft: boolean): Promise<void> {
  await api.post(`/api/${hospitalId}/portal/respond`, {
    message_id: messageId,
    body,
    ai_draft_status: usedDraft ? "accepted" : "edited",
  });
}

export async function sendMessage(hospitalId: string, patientId: string, body: string): Promise<{ thread_key: string }> {
  const { data } = await api.post<{ thread_key: string }>(`/api/${hospitalId}/portal/send`, { patient_id: patientId, body });
  return data;
}

// The patient's own side. No account: their page's address is the key.

export type PatientMessage = { id: string; from_patient: boolean; body: string; sent_at: string; needs_ok: boolean; automatic: boolean };

export async function getMyMessages(hospitalId: string, patientId: string): Promise<PatientMessage[]> {
  const { data } = await api.get<{ messages: PatientMessage[] }>(`/api/${hospitalId}/public-patients/${patientId}/messages`);
  return data.messages;
}

export async function sendMyMessage(hospitalId: string, patientId: string, body: string): Promise<{ urgent: boolean }> {
  const { data } = await api.post<{ urgent: boolean }>(`/api/${hospitalId}/public-patients/${patientId}/messages`, { body });
  return data;
}

export async function confirmMyMessage(hospitalId: string, patientId: string, messageId: string): Promise<void> {
  await api.post(`/api/${hospitalId}/public-patients/${patientId}/messages/${messageId}/ok`);
}
