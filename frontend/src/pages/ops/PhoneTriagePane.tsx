import { useEffect, useState } from "react";
import { Phone } from "lucide-react";
import { listProtocols, triageCall, type TriageAdvice, type TriageProtocol } from "../../lib/api-ops";
import { errorText } from "../../lib/errors";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, SelectField } from "../../components/ui/forms";
import { Outcome, type Tone } from "../../components/ui/outcome";

const SOON: Record<string, string> = {
  now: "Go to urgent care now",
  today: "Go to urgent care today",
  "24h": "Be seen within a day",
  "this week": "Book a visit this week",
};

function adviceFor({ disposition, sla }: TriageAdvice): [string, Tone] {
  if (disposition === "911") return ["Call 911 now", "bad"];
  if (disposition === "ed_now") return ["Go to the emergency department now", "bad"];
  if (disposition === "ed") return ["Go to the emergency department today", "watch"];
  if (disposition === "urgent") return [SOON[sla] ?? "Be seen soon", "watch"];
  if (disposition === "self_care") return ["Care for it at home", "good"];
  return [plain(disposition), "watch"];
}

export default function PhoneTriagePane({ hospitalId }: { hospitalId: string }) {
  const [protocols, setProtocols] = useState<TriageProtocol[]>([]);
  const [active, setActive] = useState("");
  const [yes, setYes] = useState<Record<string, boolean>>({});
  const [loadError, setLoadError] = useState<string | null>(null);
  const { data, busy, error, run, clear } = useRequest(triageCall, "We couldn't work out the advice. Please try again.");

  useEffect(() => {
    listProtocols(hospitalId).then(
      (all) => {
        setProtocols(all);
        setActive(all[0]?.protocol ?? "");
      },
      (e) => setLoadError(errorText(e, "We couldn't load the questions.")),
    );
  }, [hospitalId]);

  const protocol = protocols.find((p) => p.protocol === active);
  const pick = (key: string) => {
    setActive(key);
    setYes({});
    clear();
  };
  // An unticked box is a "no", and is sent as one.
  const evaluate = () =>
    protocol && void run(hospitalId, protocol.protocol, Object.fromEntries(protocol.questions.map((q) => [q.key, !!yes[q.key]])));
  const [title, tone] = data ? adviceFor(data) : ["", "calm" as Tone];

  return (
    <div className="space-y-4">
      {loadError && <ErrorNote>{loadError}</ErrorNote>}
      <Panel>
        <SelectField
          label="Why is the patient calling?"
          value={active}
          onChange={pick}
          className="max-w-md"
          options={protocols.map((p) => ({ value: p.protocol, label: plain(p.chief_complaint || p.protocol) }))}
        />
        {protocol && (
          <fieldset className="mt-5">
            <legend className="label mb-3">Ask each one. Tick it if the answer is yes.</legend>
            <div className="space-y-3">
              {protocol.questions.map((q) => (
                <CheckField
                  key={q.key}
                  checked={!!yes[q.key]}
                  onChange={(v) => {
                    setYes({ ...yes, [q.key]: v });
                    clear();
                  }}
                >
                  {q.prompt}
                </CheckField>
              ))}
            </div>
          </fieldset>
        )}
        <ActionButton onClick={evaluate} busy={busy} icon={Phone} className="mt-5">
          Get the advice
        </ActionButton>
      </Panel>
      {error && <ErrorNote>{error}</ErrorNote>}
      {data && (
        <Outcome tone={tone} title={title}>
          <p>{data.reason}.</p>
          {data.instructions && <p>{data.instructions}</p>}
          {data.red_flags_triggered.length > 0 && (
            <p className="text-text-muted">Because the answer was yes to: {data.red_flags_triggered.map((f) => f.prompt).join(" ")}</p>
          )}
        </Outcome>
      )}
    </div>
  );
}
