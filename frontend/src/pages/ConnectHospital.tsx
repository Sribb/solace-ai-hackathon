import { useEffect } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { PlaceCard } from "../components/ehr/PlaceCard";
import { PlaceChooser } from "../components/ehr/PlaceChooser";
import { EntryLayout } from "../components/shell/EntryLayout";
import { ErrorNote } from "../components/ui/kit";
import { useRequest } from "../hooks/useRequest";
import { useSession } from "../hooks/useSession";
import { getChoices, safePath, type Place } from "../lib/ehr";

/**
 * Sign in with, or connect to, the record system a hospital already uses. The chosen place
 * lives in the browser's history, so the back button goes from it to the list.
 */
export default function ConnectHospital() {
  const { hospitalId = "demo" } = useParams();
  const { pathname, state } = useLocation();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const session = useSession();
  const { data: choices, error, run } = useRequest(getChoices, "We couldn't load the list of record systems.");
  useEffect(() => void run(hospitalId), [hospitalId, run]);

  const home = `${pathname.startsWith("/h/") ? "/h" : ""}/${hospitalId}/clinician`;
  const backTo = safePath(params.get("back"), home);
  const connecting = session?.hospital_id === hospitalId;
  const place = (state as { place?: Place } | null)?.place ?? null;
  const pick = (p: Place) => navigate({ pathname, search: params.toString() }, { state: { place: p } });
  const setVendor = (id: string) =>
    setParams((now) => {
      const next = new URLSearchParams(now);
      if (id) next.set("system", id);
      else next.delete("system");
      return next;
    });

  return (
    <EntryLayout
      headline={connecting ? "Bring in what your hospital already knows." : "Use the sign-in you already have."}
      sub={
        connecting
          ? "Allergies, medicines and past visits, next to what the patient told you today."
          : "Solace works with the record system your hospital runs, so there's no new password."
      }
    >
      {error && <ErrorNote>{error}</ErrorNote>}
      {!choices && !error && <div className="h-80 animate-pulse rounded-xl bg-surface-low" role="status" aria-label="Loading" />}
      {choices &&
        (place ? (
          <PlaceCard
            key={place.url}
            place={place}
            hospitalId={hospitalId}
            backTo={backTo}
            practice={choices.practice}
            testsOnly={choices.tests_only}
            onBack={() => navigate({ pathname, search: params.toString() }, { state: null })}
            onPick={pick}
          />
        ) : (
          <>
            <h1 className="mb-5 text-[28px] font-medium leading-tight">Where do you work?</h1>
            <PlaceChooser hospitalId={hospitalId} choices={choices} vendorId={params.get("system") ?? ""} onVendor={setVendor} onPick={pick} />
          </>
        ))}
      <Link to={backTo} className="mt-6 inline-block text-sm text-text-muted underline underline-offset-2 hover:text-ink">
        {connecting ? "Not now" : "Sign in another way"}
      </Link>
    </EntryLayout>
  );
}
