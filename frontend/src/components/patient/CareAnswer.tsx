import { Link } from "react-router-dom";
import { Home, Hospital, Video } from "lucide-react";
import type { PatientWords } from "../../lib/patient-words";
import type { IntakeResponse } from "../../types";

type Answer = NonNullable<IntakeResponse["care_recommendation"]>;

/** Where the patient should go now: stay here, a video visit, or home. */
export function CareAnswer({ answer, hospitalId, words }: { answer: Answer; hospitalId: string; words: PatientWords }) {
  const said = {
    ed_now: [words.ed_now_title, words.ed_now_body],
    ed: [words.ed_title, words.ed_body],
    urgent: [words.urgent_title, words.urgent_body],
    telehealth: [words.telehealth_title, words.telehealth_body],
    self_care: [words.self_care_title, words.self_care_body],
    schedule: [answer.label, answer.rationale],
  }[answer.destination];
  const staying = answer.destination === "ed_now" || answer.destination === "ed" || answer.destination === "urgent";
  const urgent = answer.severity === "critical" || answer.severity === "high";
  const Icon = staying ? Hospital : answer.destination === "self_care" ? Home : Video;
  return (
    <section className={`rounded-xl p-5 ${urgent ? "bg-error-container" : "panel"}`}>
      <div className={`flex items-center gap-2 text-[15px] ${urgent ? "text-error" : "text-primary"}`}>
        <Icon size={16} aria-hidden /> {words.what_now}
      </div>
      <h2 className="mt-2 text-[26px] font-medium leading-tight">{said[0]}</h2>
      <p className="mt-2 text-[17px] leading-relaxed">{said[1]}</p>
      {/* Someone told to stay is already here, so only the other answers can be booked. */}
      {!staying && (
        <Link to={`/${hospitalId}/schedule`} className="btn btn-primary btn-lg mt-4 w-full">
          {words.book}
        </Link>
      )}
    </section>
  );
}
