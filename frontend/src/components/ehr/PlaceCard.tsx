import { useEffect, useState } from "react";
import { ArrowLeft, Eye, PenLine } from "lucide-react";
import { leaveFor, rememberPlace, type Place } from "../../lib/ehr";
import { errorText } from "../../lib/errors";
import { Button, CtaButton } from "../ui/Button";
import { ErrorNote } from "../ui/kit";
import { VendorMark } from "./VendorMark";

/** "Notes, diagnoses and triage level" */
const sentence = (words: string[]) =>
  words.map((w, i) => (i ? w.toLowerCase() : w)).join(", ").replace(/, ([^,]*)$/, " and $1");

/** The last screen before the hospital's own sign-in page: what happens next, and what Solace gets. */
export function PlaceCard({
  place,
  hospitalId,
  backTo,
  practice,
  testsOnly,
  onBack,
  onPick,
}: {
  place: Place;
  hospitalId: string;
  backTo: string;
  practice: Place | null;
  /** The public demo, which never opens a real hospital's records. */
  testsOnly: boolean;
  onBack: () => void;
  onPick: (p: Place) => void;
}) {
  const [leaving, setLeaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isPractice = place.vendor.kind === "practice";
  const system = isPractice ? "the practice hospital" : place.vendor.label;
  const blocked = testsOnly && !place.test ? "demo" : !place.ready ? "not-approved" : null;

  // Pressing Back on their page brings this one back exactly as it was left.
  useEffect(() => {
    const again = (e: PageTransitionEvent) => e.persisted && setLeaving(false);
    window.addEventListener("pageshow", again);
    return () => window.removeEventListener("pageshow", again);
  }, []);

  const go = async () => {
    setLeaving(true);
    setError(null);
    try {
      rememberPlace(hospitalId, place);
      await leaveFor(place, { hospitalId, backTo });
    } catch (e) {
      setError(errorText(e, `We couldn't open the sign-in page for ${place.name}. Try again in a minute.`));
      setLeaving(false);
    }
  };

  return (
    <div>
      <button type="button" onClick={onBack} className="btn btn-quiet btn-sm -ml-2 mb-4">
        <ArrowLeft size={15} aria-hidden /> Choose another
      </button>
      <div className="flex items-center gap-3.5">
        <VendorMark vendor={place.vendor} size={46} />
        <div className="min-w-0">
          <h1 className="text-[24px] font-medium leading-tight">{place.name}</h1>
          <p className="mt-0.5 text-[15px] text-text-muted">
            {place.test ? "Made-up patients" : ["Uses " + place.vendor.label, place.town].filter(Boolean).join(", ")}
          </p>
        </div>
      </div>

      {blocked ? (
        <div className="mt-6 space-y-4 text-[15px] leading-relaxed">
          <p className="well p-4">
            {blocked === "demo" ? (
              <>
                <span className="font-medium">This is the public demo.</span> Every patient in it is made up, so it doesn't open real hospital
                records. In your own workspace, the next step would be {place.vendor.label}'s sign-in page.
              </>
            ) : (
              <>
                <span className="font-medium">{place.vendor.label} hasn't approved Solace yet.</span> Each record system has to say yes once before
                anyone can sign in through it. Your IT team can start that from Clinical tools, Record system.
              </>
            )}
          </p>
          {practice && (
            <Button type="button" fullWidth onClick={() => onPick(practice)}>
              Try it with made-up patients
            </Button>
          )}
        </div>
      ) : (
        <>
          <ol className="mt-6 space-y-3 text-[15px] leading-snug">
            {[
              isPractice ? "Pick any doctor on the next page. The password is already filled in." : `Sign in on their own page with ${place.vendor.login}.`,
              "Say yes when it asks if Solace may connect.",
              "You come straight back here.",
            ].map((step, i) => (
              <li key={step} className="flex gap-3">
                <span aria-hidden className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary-fixed text-[13px] font-medium text-primary-container">
                  {i + 1}
                </span>
                <span className="pt-0.5">{step}</span>
              </li>
            ))}
          </ol>
          {place.vendor.tip && <p className="mt-4 text-[15px] leading-relaxed text-text-muted">{place.vendor.tip}</p>}
          <dl className="well mt-5 space-y-3 p-4 text-[15px] leading-snug">
            <div className="flex gap-3">
              <Eye size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-primary" aria-hidden />
              <div>
                <dt className="font-medium">Solace can read</dt>
                <dd className="text-text-muted">Allergies, medicines, conditions and past visits</dd>
              </div>
            </div>
            <div className="flex gap-3">
              <PenLine size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-primary" aria-hidden />
              <div>
                <dt className="font-medium">{place.vendor.adds.length ? "Solace can add, only when you press Save" : "Solace can't add anything"}</dt>
                <dd className="text-text-muted">
                  {place.vendor.adds.length ? `${sentence(place.vendor.adds)}, if your hospital allows it` : `${place.vendor.why_not} You can still copy notes across.`}
                </dd>
              </div>
            </div>
          </dl>
          {error && (
            <div className="mt-4">
              <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
            </div>
          )}
          <div className="mt-5">
            <CtaButton type="button" fullWidth loading={leaving} onClick={() => void go()}>
              {leaving ? "Opening the sign-in page" : isPractice ? "Continue" : `Continue to ${system}`}
            </CtaButton>
          </div>
          <p className="mt-4 text-[13px] leading-relaxed text-text-muted">
            Solace never sees your {isPractice ? "" : "hospital "}password. The connection ends when you sign out.
          </p>
        </>
      )}
    </div>
  );
}
