import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { TripStatus } from "../components/ehr/TripStatus";
import { currentTrip, finishTrip } from "../lib/ehr";
import { errorText } from "../lib/errors";

type Outcome = { title: string; text: string; chosen?: boolean };

const PROBLEMS: Record<string, (place: string) => Outcome> = {
  cancelled: (place) => ({ title: "You didn't connect", text: `Nothing was shared from ${place}. You can try again whenever you like.`, chosen: true }),
  refused: (place) => ({
    title: `${place} said no`,
    text: "Its record system wouldn't let Solace connect. Your hospital's IT team may need to approve Solace first.",
  }),
  expired: () => ({ title: "That took too long", text: "For safety, each sign-in works once and only for 10 minutes. Start again and you'll be right back." }),
};

/** Where the hospital sends the browser back to. */
export default function EHRCallback() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [trip] = useState(currentTrip);
  const [stopped, setStopped] = useState<Outcome | null>(null);
  const [held, setHeld] = useState<{ who: string; place: string } | null>(null);
  const ran = useRef(false); // the code works once, and React runs effects twice in development

  // The address could have been typed by anyone, so only a plain workspace name is used from it.
  const asked = params.get("hospital") ?? "";
  const hospitalId = trip?.hospitalId ?? (/^[a-z0-9-]{1,64}$/i.test(asked) ? asked : "demo");
  const place = trip?.place || "the hospital";
  const home = `/${hospitalId}/clinician`;

  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    const code = params.get("code");
    const problem = params.get("problem");
    if (problem || !code) return setStopped((PROBLEMS[problem ?? ""] ?? PROBLEMS.expired)(place));
    if (!trip) {
      return setStopped({ title: "This sign-in started somewhere else", text: "It can only be finished in the tab where it began. Start again from here." });
    }
    finishTrip(code, trip).then(
      (done) => {
        if (done.status === "needs_link") return setHeld({ who: done.who, place: done.place });
        const person = done.person && `${home}/tools?tab=records&person=${encodeURIComponent(done.person)}`;
        navigate(person || trip.backTo, { replace: true });
      },
      (e) => setStopped({ title: "We couldn't finish that", text: errorText(e, `${place} signed you in, but we couldn't connect. Please start again.`) }),
    );
  }, [params, navigate, trip, place, home]);

  if (held) {
    return (
      <TripStatus
        look="next"
        title="One more step, just this once"
        text={`${held.place} knows you as ${held.who}. Sign in to Solace the usual way now, and we'll connect the two. After that, your hospital sign-in is all you need.`}
      >
        <Link to={home} replace className="btn btn-primary btn-lg w-full">
          Sign in to Solace
        </Link>
      </TripStatus>
    );
  }
  if (stopped) {
    return (
      <TripStatus look={stopped.chosen ? "back" : "stopped"} title={stopped.title} text={stopped.text}>
        <Link to={`/${hospitalId}/ehr${trip ? `?back=${encodeURIComponent(trip.backTo)}` : ""}`} replace className="btn btn-primary btn-lg w-full">
          Try again
        </Link>
        <Link to={trip?.backTo ?? home} replace className="btn btn-quiet w-full">
          Back to Solace
        </Link>
      </TripStatus>
    );
  }
  return <TripStatus look="working" title="Almost there" text={`Finishing your sign-in with ${place}.`} />;
}
