import { useEffect, useState } from "react";
import { ClipboardCheck, HeartHandshake } from "lucide-react";
import { createReferrals, screenSocialNeeds, type SocialReferral } from "../../lib/api-ops";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { CheckField } from "../ui/forms";
import { CopyButton, List, Outcome, Pill } from "../ui/outcome";

const QUESTIONS: [string, string][] = [
  ["homelessness", "I don't have a steady place to live."],
  ["housing_instability", "I'm worried about losing my housing."],
  ["food_insecurity", "Food has run out before I had money for more."],
  ["transportation", "Getting to visits, work or the store is hard."],
  ["utilities", "My power, gas or water was cut off, or may be."],
  ["interpersonal_safety", "I don't feel safe with someone in my life."],
  ["financial_strain", "Paying for basics is hard."],
  ["social_isolation", "I rarely see or talk to people I'm close to."],
  ["childcare", "I miss work or visits because I have no childcare."],
  ["education", "I'd like help with reading or school."],
  ["incarceration", "I was in jail or prison in the past year."],
];

const LABELS: Record<string, string> = {
  homelessness: "No steady housing",
  housing_instability: "May lose housing",
  food_insecurity: "Food",
  transportation: "Transport",
  utilities: "Power, gas or water",
  interpersonal_safety: "Safety",
  financial_strain: "Money for basics",
  social_isolation: "Being alone",
  childcare: "Childcare",
  education: "Reading or school",
  incarceration: "Leaving jail or prison",
};

function asText(referrals: SocialReferral[], patientName: string): string {
  return referrals
    .map((r) => `Referral for ${patientName || "this patient"}\nNeed: ${LABELS[r.domain] ?? r.domain}${r.urgent ? " (urgent)" : ""}\nType of help: ${r.resource_category}\nThe patient agreed to share this.`)
    .join("\n\n");
}

/** Ask about daily needs, then write the referrals. Works for one chosen patient. */
export function SocialNeeds({ hospitalId, patientId, patientName = "" }: { hospitalId: string; patientId: string; patientName?: string }) {
  const [yes, setYes] = useState<Record<string, boolean>>({});
  const [agreed, setAgreed] = useState(false);
  const screen = useRequest(screenSocialNeeds, "We couldn't check those answers. Please try again.");
  const referrals = useRequest(createReferrals, "We couldn't write the referrals. Please try again.");
  const { clear: clearScreen } = screen;
  const { clear: clearReferrals } = referrals;

  // One patient's answers must never carry over to the next.
  useEffect(() => {
    setYes({});
    setAgreed(false);
    clearScreen();
    clearReferrals();
  }, [patientId, clearScreen, clearReferrals]);

  const check = () => {
    clearReferrals();
    void screen.run(hospitalId, Object.fromEntries(QUESTIONS.map(([key]) => [key, !!yes[key]])));
  };
  const write = () => {
    if (!screen.data) return;
    if (!patientId) return referrals.setError("Choose the patient first.");
    if (!agreed) return referrals.setError("Ask the patient before you share anything about them.");
    void referrals.run(hospitalId, screen.data, patientId, agreed);
  };
  const found = screen.data;

  return (
    <div className="space-y-4">
      <Panel title="Ask the patient">
        <fieldset>
          <legend className="mb-3 text-[15px] text-text-muted">Tick anything that is true for them.</legend>
          <div className="grid grid-cols-1 gap-x-8 gap-y-3 md:grid-cols-2">
            {QUESTIONS.map(([key, text]) => (
              <CheckField
                key={key}
                checked={!!yes[key]}
                onChange={(v) => {
                  setYes({ ...yes, [key]: v });
                  clearScreen();
                  clearReferrals();
                }}
              >
                {text}
              </CheckField>
            ))}
          </div>
        </fieldset>
        <ActionButton onClick={check} busy={screen.busy} icon={ClipboardCheck} className="mt-5">
          See what would help
        </ActionButton>
      </Panel>
      {screen.error && <ErrorNote>{screen.error}</ErrorNote>}
      {found && (
        <Outcome
          tone={found.urgent ? "bad" : found.risk_count ? "watch" : "good"}
          title={
            found.risk_count === 0
              ? "No needs right now"
              : found.urgent
                ? "This needs help today"
                : `${found.risk_count} ${found.risk_count === 1 ? "thing" : "things"} to help with`
          }
        >
          {found.needs.length > 0 && (
            <ul className="space-y-2">
              {found.needs.map((n) => (
                <li key={n.domain} className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                  <span className="font-medium">{LABELS[n.domain] ?? n.domain}</span>
                  {n.urgent && <Pill tone="bad">Urgent</Pill>}
                  <span className="text-text-muted">
                    {n.resource_category}. Code for the chart: {n.z_code}, {n.z_label.toLowerCase()}.
                  </span>
                </li>
              ))}
            </ul>
          )}
          {found.positive_domains.includes("interpersonal_safety") && (
            <p>Speak to them alone first. The National Domestic Violence Hotline is 1-800-799-7233, any time.</p>
          )}
        </Outcome>
      )}
      {found && found.risk_count > 0 && (
        <Panel title="Write the referrals">
          <CheckField checked={agreed} onChange={setAgreed}>
            The patient agreed to share this with community groups.
          </CheckField>
          <ActionButton onClick={write} busy={referrals.busy} icon={HeartHandshake} className="mt-4">
            Write the referrals
          </ActionButton>
          {referrals.error && (
            <div className="mt-4">
              <ErrorNote>{referrals.error}</ErrorNote>
            </div>
          )}
          {referrals.data && (
            <div role="status" className="mt-4 space-y-3 text-[15px]">
              <p className="font-medium">
                {referrals.data.length} {referrals.data.length === 1 ? "referral is" : "referrals are"} written, not sent.
              </p>
              <List items={referrals.data.map((r) => `${LABELS[r.domain] ?? r.domain}: ${r.resource_category}`)} />
              <p className="text-text-muted">This workspace isn't connected to a referral network yet. Copy these and send them to the group you use.</p>
              <CopyButton text={asText(referrals.data, patientName)} label="Copy the referrals" />
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}
