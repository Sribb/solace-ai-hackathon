import { useState } from "react";
import { ExternalLink, Send, Video } from "lucide-react";
import { makeVideoLink } from "../../lib/api-ops";
import { sendMessage } from "../../lib/api-messages";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, SelectField, TextField } from "../../components/ui/forms";
import { CopyButton } from "../../components/ui/outcome";
import { PatientPicker } from "../../components/clinician/PatientPicker";

const SERVICES = [
  { value: "doxy", label: "Doxy.me" },
  { value: "zoom", label: "Zoom" },
  { value: "teams", label: "Microsoft Teams" },
];

export default function VideoVisitPane({ hospitalId }: { hospitalId: string }) {
  const [provider, setProvider] = useState("doxy");
  const [room, setRoom] = useState("");
  const [passcode, setPasscode] = useState("");
  const [subject, setSubject] = useState("");
  const [patientId, setPatientId] = useState("");
  const [message, setMessage] = useState("");
  const link = useRequest(makeVideoLink, "We couldn't make that link.");
  const sent = useRequest(sendMessage, "Your message wasn't sent. Please try again.");

  const make = async () => {
    sent.clear();
    const made = await link.run(hospitalId, { provider, room, passcode, subject });
    if (made) setMessage(made.patient_message ?? "");
  };
  const send = () => {
    if (!patientId) return sent.setError("Choose who to send it to.");
    void sent.run(hospitalId, patientId, message.trim());
  };

  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <SelectField
            label="Video service"
            value={provider}
            onChange={(v) => {
              setProvider(v);
              setRoom("");
              link.clear();
              sent.clear();
            }}
            options={SERVICES}
          />
          {provider === "doxy" && <TextField label="Your room name" value={room} onChange={setRoom} onEnter={make} placeholder="drchen" hint="The last part of your doxy.me address." />}
          {provider === "zoom" && (
            <>
              <TextField label="Your meeting ID" value={room} onChange={setRoom} onEnter={make} placeholder="123 456 7890" />
              <TextField label="Passcode, if you use one" value={passcode} onChange={setPasscode} onEnter={make} />
            </>
          )}
          {provider === "teams" && <TextField label="Meeting name" value={subject} onChange={setSubject} onEnter={make} placeholder="Follow-up visit" />}
        </div>
        <ActionButton onClick={make} busy={link.busy} icon={Video} className="mt-4">
          Make the link
        </ActionButton>
      </Panel>
      {link.error && <ErrorNote>{link.error}</ErrorNote>}
      {link.data && (
        <Panel title={link.data.patient_can_join ? "Your link is ready" : "Finish setting it up in Teams"}>
          <p className="break-all text-[15px]">{link.data.url}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <a href={link.data.url} target="_blank" rel="noreferrer" className="btn btn-secondary btn-sm">
              <ExternalLink size={14} aria-hidden />
              Open {link.data.provider}
            </a>
            <CopyButton text={link.data.url} label="Copy link" />
          </div>
          {!link.data.patient_can_join ? (
            <p className="mt-4 text-[15px] leading-relaxed text-text-muted">
              Teams gives you the patient's link once you save the meeting there. Copy it from Teams and send it from Messages.
            </p>
          ) : (
            <div className="mt-5 max-w-xl space-y-3 border-t border-line pt-5">
              <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Send it to" />
              <AreaField label="Message" value={message} onChange={setMessage} rows={3} maxLength={4000} />
              {sent.error && <ErrorNote>{sent.error}</ErrorNote>}
              {sent.data ? (
                <p role="status" className="text-[15px] font-medium text-success">
                  Sent. It's on the patient's page now.
                </p>
              ) : (
                <ActionButton onClick={send} busy={sent.busy} icon={Send}>
                  Send to patient
                </ActionButton>
              )}
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}
