import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { TripStatus } from "../components/ehr/TripStatus";
import { leaveFor } from "../lib/ehr";
import { errorText } from "../lib/errors";

/**
 * Solace opened from inside a hospital's record system. It tells us which hospital (`iss`) and
 * which open chart (`launch`), and the clinician is usually signed in there already.
 */
export default function EHROpen() {
  const { hospitalId = "demo" } = useParams();
  const [params] = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const ran = useRef(false);

  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    const url = params.get("iss");
    const launch = params.get("launch");
    if (!url || !launch) return setError("This page only works when it's opened from inside your hospital's record system.");
    leaveFor({ url, name: "" }, { hospitalId, launch, backTo: `/${hospitalId}/clinician` }).catch((e) =>
      setError(errorText(e, "We couldn't connect to your record system. Close this and open Solace from the chart again.")),
    );
  }, [params, hospitalId]);

  if (!error) return <TripStatus look="working" title="Opening Solace" text="Checking with your hospital's record system." />;
  return (
    <TripStatus look="stopped" title="Solace couldn't open" text={error}>
      <Link to={`/${hospitalId}/ehr`} className="btn btn-primary btn-lg w-full">
        Sign in here instead
      </Link>
    </TripStatus>
  );
}
