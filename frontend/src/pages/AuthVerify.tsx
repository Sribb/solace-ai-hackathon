import { useEffect, useRef, useState } from "react";
import { useParams, useNavigate, useLocation, useSearchParams, Link } from "react-router-dom";
import { Loader2, CircleCheck, CircleAlert } from "lucide-react";
import { EntryLayout } from "../components/shell/EntryLayout";
import { verifyMagicLink } from "../lib/api";
import { saveSession } from "../lib/session";
import { errorText } from "../lib/errors";

// Landing page for the emailed magic link: /:hospitalId/auth/verify?token=...
// Redeems the single-use token for a session, then drops the clinician into
// their workspace dashboard.
type Phase = "verifying" | "ok" | "error";

const HEADING: Record<Phase, string> = {
  verifying: "Checking your link",
  ok: "You're signed in",
  error: "That link didn't work",
};

export default function AuthVerify() {
  const { hospitalId = "" } = useParams<{ hospitalId: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const [phase, setPhase] = useState<Phase>("verifying");
  const [message, setMessage] = useState("This only takes a second.");
  const ran = useRef(false); // guard React 18 StrictMode double-invoke (token is single-use)

  // Preserve whichever prefix the link used: provisioned `/h/:id` vs legacy `/:id`.
  const prefix = location.pathname.startsWith("/h/") ? "/h" : "";
  const dashboard = `${prefix}/${hospitalId}/clinician`;

  useEffect(() => {
    if (ran.current) return;
    ran.current = true;

    const token = params.get("token");
    if (!token) {
      setPhase("error");
      setMessage("This link is missing its sign-in token. Request a new one.");
      return;
    }

    verifyMagicLink(hospitalId, token)
      .then((resp) => {
        saveSession(resp);
        setPhase("ok");
        setMessage("Opening your waiting room.");
        window.setTimeout(() => navigate(dashboard, { replace: true }), 700);
      })
      .catch((e) => {
        setPhase("error");
        setMessage(errorText(e, "This link is invalid or has expired. Request a new one."));
      });
  }, [hospitalId, params, navigate, dashboard]);

  return (
    <EntryLayout>
      <div role="status" aria-live="polite" className="flex flex-col items-center gap-3 py-4 text-center">
        {phase === "verifying" && <Loader2 size={32} strokeWidth={1.75} className="animate-spin text-primary" aria-hidden />}
        {phase === "ok" && <CircleCheck size={32} strokeWidth={1.75} className="text-primary" aria-hidden />}
        {phase === "error" && <CircleAlert size={32} strokeWidth={1.75} className="text-error" aria-hidden />}
        <h1 className="mt-1 text-[26px] font-medium leading-tight">{HEADING[phase]}</h1>
        <p className="text-[15px] leading-relaxed text-text-muted">{message}</p>
      </div>
      {phase === "error" && (
        <Link to={dashboard} className="btn btn-primary btn-lg mt-4 w-full">
          Get a new link
        </Link>
      )}
    </EntryLayout>
  );
}
