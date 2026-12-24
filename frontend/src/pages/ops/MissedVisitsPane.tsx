import { useState } from "react";
import { CalendarClock, Scale } from "lucide-react";
import { checkMissedFairness, planReminders, predictMissed } from "../../lib/api-ops";
import { localInput, num, toUtc, when } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, RowsEditor, SelectField, TextField, makeRow } from "../../components/ui/forms";
import { List, Outcome, type Tone } from "../../components/ui/outcome";

const TIER: Record<string, [string, Tone]> = {
  low: ["Likely to come", "good"],
  medium: ["Might miss it", "watch"],
  high: ["Likely to miss it", "bad"],
};
const percent = (x: number) => `${Math.round(x * 100)}%`;
const inTwoDays = () => localInput(new Date(Date.now() + 48 * 3600_000));

async function assess(hospitalId: string, body: Parameters<typeof predictMissed>[1]) {
  const risk = await predictMissed(hospitalId, body);
  const plan = await planReminders(hospitalId, risk.tier, body.appointment_iso);
  return { risk, reminders: plan.reminders };
}

export default function MissedVisitsPane({ hospitalId }: { hospitalId: string }) {
  const [at, setAt] = useState(inTwoDays);
  const [missed, setMissed] = useState("");
  const [kept, setKept] = useState("");
  const [kind, setKind] = useState("follow_up");
  const [phone, setPhone] = useState(true);
  const { data, busy, error, setError, run } = useRequest(assess, "We couldn't work that out. Please try again.");

  const check = () => {
    const iso = toUtc(at);
    if (!iso || new Date(iso) < new Date()) return setError("Pick a visit time that is still to come.");
    void run(hospitalId, {
      appointment_iso: iso,
      prior_no_shows: num(missed) ?? 0,
      prior_completed: num(kept) ?? 0,
      visit_type: kind,
      booking_lead_days: Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 86_400_000)),
      has_phone: phone,
    });
  };
  const [title, tone] = data ? TIER[data.risk.tier] ?? TIER.medium : TIER.medium;
  const toSend = data?.reminders.filter((r) => new Date(r.send_iso) > new Date()) ?? [];

  return (
    <div className="space-y-4">
      <Panel title="Will they make it to this visit?">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <TextField label="Visit time" type="datetime-local" value={at} onChange={setAt} />
          <SelectField
            label="Kind of visit"
            value={kind}
            onChange={setKind}
            options={[
              { value: "follow_up", label: "Follow-up" },
              { value: "new_patient", label: "New patient" },
              { value: "telehealth", label: "Video visit" },
              { value: "procedure", label: "Procedure" },
            ]}
          />
          <TextField label="Visits missed before" type="number" min={0} step={1} value={missed} onChange={setMissed} placeholder="0" />
          <TextField label="Visits kept before" type="number" min={0} step={1} value={kept} onChange={setKept} placeholder="0" />
        </div>
        <CheckField checked={phone} onChange={setPhone} className="mt-4">
          We have a working phone number
        </CheckField>
        <ActionButton onClick={check} busy={busy} icon={CalendarClock} className="mt-4">
          Check and plan reminders
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <Outcome tone={tone} title={title} aside={`${percent(data.risk.no_show_probability)} chance of missing it`}>
          {!phone ? (
            <p>Get a phone number or an address first. Reminders have nowhere to go.</p>
          ) : toSend.length ? (
            <>
              <p>Reminders to send:</p>
              <List items={toSend.map((r) => `${r.channel === "voice" ? "Call" : "Text"}, ${when(r.send_iso)}`)} />
            </>
          ) : (
            <p>The visit is too soon for scheduled reminders. Call them now.</p>
          )}
          <p className="text-sm text-text-muted">This was learned from made-up visits, not your clinic's. Use it to decide who to call, never to refuse a visit.</p>
        </Outcome>
      )}
      <FairnessCheck hospitalId={hospitalId} />
    </div>
  );
}

function FairnessCheck({ hospitalId }: { hospitalId: string }) {
  const [rows, setRows] = useState(() => [makeRow(), makeRow()]);
  const { data, busy, error, setError, run } = useRequest(checkMissedFairness, "We couldn't compare those groups.");
  const compare = () => {
    const records = rows
      .filter((r) => r.group?.trim())
      .map((r) => ({ group: r.group.trim(), prior_no_shows: num(r.missed ?? "") ?? 0, prior_completed: num(r.kept ?? "") ?? 0 }));
    if (new Set(records.map((r) => r.group.toLowerCase())).size < 2) return setError("Add patients from at least two groups.");
    void run(hospitalId, records);
  };
  const groups = Object.entries(data?.by_group ?? {});
  const few = groups.some(([, g]) => g.n < 5);
  return (
    <Panel title="Is it fair to every group?">
      <p className="mb-4 max-w-2xl text-[15px] leading-relaxed text-text-muted">
        Add one row per patient. A group can be a language, an insurance type or a neighborhood.
      </p>
      <RowsEditor
        label="Patients to compare"
        rows={rows}
        onChange={setRows}
        addLabel="Add a patient"
        columns={[
          { key: "group", label: "Group", placeholder: "Spanish", grow: 2 },
          { key: "missed", label: "Visits missed", type: "number" },
          { key: "kept", label: "Visits kept", type: "number" },
        ]}
      />
      <ActionButton onClick={compare} busy={busy} variant="dark" icon={Scale} className="mt-4">
        Compare groups
      </ActionButton>
      {error && (
        <div className="mt-4">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}
      {data && (
        <div className="mt-4">
          <Outcome
            tone={few ? "calm" : data.flag ? "watch" : "good"}
            title={few ? "Too few patients to judge" : data.flag ? "The groups come out differently" : "The groups come out about the same"}
          >
            <List
              items={groups.map(([name, g]) => `${name}: ${g.n} ${g.n === 1 ? "patient" : "patients"}, ${percent(g.mean_no_show_probability)} average chance of missing a visit`)}
            />
            <p className="text-text-muted">
              {few
                ? "Each group needs at least 5 patients before a difference means anything."
                : data.flag
                  ? "Look into why before you change who gets reminders."
                  : "Check again when your patients change."}
            </p>
          </Outcome>
        </div>
      )}
    </Panel>
  );
}
