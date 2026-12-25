import { useCallback, useEffect, useState } from "react";
import { Mail } from "lucide-react";
import {
  approveAccessRequest,
  denyAccessRequest,
  inviteTeammate,
  listAccessRequests,
  listCareTeam,
  removeTeammate,
  resetSecondStep,
  type AccessRequest,
  type CareTeamMember,
} from "../../lib/api";
import { errorText } from "../../lib/errors";
import { useSession } from "../../hooks/useSession";
import { Button } from "../ui/Button";
import { ErrorNote } from "../ui/kit";

const ROLES = ["attending", "resident", "nurse", "clinician", "admin"];

type Asking = { id: string; to: "reset" | "remove" };

const QUESTIONS = {
  reset: {
    ask: (name: string) => `Did ${name} lose their phone? We'll sign them out. Next time they sign in, they'll connect a new one.`,
    yes: "Reset their code",
    done: (name: string) => `${name} can connect a new phone next time they sign in.`,
  },
  remove: {
    ask: (name: string) => `Take ${name} off the team? They'll be signed out right away and can't sign in again.`,
    yes: "Remove",
    done: (name: string) => `${name} is off the team.`,
  },
};

/** Who can get in to this clinic: invite people, answer requests, and close access when someone leaves. */
export function TeamManager({ hospitalId }: { hospitalId: string }) {
  const me = useSession()?.clinician_id;
  const [team, setTeam] = useState<CareTeamMember[] | null>(null);
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("clinician");
  const [asking, setAsking] = useState<Asking | null>(null);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [people, waiting] = await Promise.all([listCareTeam(hospitalId), listAccessRequests(hospitalId)]);
    setTeam(people.members);
    setRequests(waiting.requests);
  }, [hospitalId]);

  useEffect(() => {
    load().catch((e) => setError(errorText(e, "We couldn't load your team. Refresh the page to try again.")));
  }, [load]);

  /** Do one thing, say what happened, and show the new list. */
  async function act(work: () => Promise<unknown>, success: string, failure: string) {
    if (busy) return false;
    setBusy(true);
    setError(null);
    setSaid(null);
    try {
      await work();
      setSaid(success);
      setAsking(null);
      await load();
      return true;
    } catch (e) {
      setError(errorText(e, failure));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function invite(e: React.FormEvent) {
    e.preventDefault();
    const to = email.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to)) return setError("Enter a valid email address.");
    const sent = await act(
      () => inviteTeammate(hospitalId, to, name.trim(), role),
      `Invite sent to ${to}. The link works for 15 minutes.`,
      "That invite didn't send. Please try again.",
    );
    if (sent) {
      setEmail("");
      setName("");
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <form onSubmit={invite} className="flex flex-col gap-2">
        <h2 className="mb-1 text-[17px] font-medium">Invite a teammate</h2>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Teammate's email" placeholder="teammate@hospital.org" className="field" />
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} aria-label="Teammate's name" placeholder="Name (optional)" className="field" />
        </div>
        <div className="flex items-center gap-2">
          <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value)} className="field capitalize">
            {ROLES.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
          <Button type="submit" disabled={busy || !email.trim()} className="flex-1">
            <Mail size={15} aria-hidden /> Send invite
          </Button>
        </div>
      </form>

      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      <p role="status" className={said ? "text-[15px] font-medium text-primary" : "sr-only"}>
        {said}
      </p>

      {requests.length > 0 && (
        <section>
          <h2 className="mb-2 text-[17px] font-medium">Asking to join</h2>
          <ul className="flex flex-col gap-2">
            {requests.map((r) => (
              <li key={r.request_id} className="flex items-center justify-between gap-3 rounded-md bg-surface-low px-3 py-2">
                <Person name={r.name} detail={r.email} />
                <div className="flex shrink-0 gap-1.5">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => act(() => approveAccessRequest(hospitalId, r.request_id), `Invite sent to ${r.email}.`, "We couldn't approve that. Please try again.")}
                    className="btn btn-secondary btn-sm"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => act(() => denyAccessRequest(hospitalId, r.request_id), `${r.name} was turned down.`, "We couldn't do that. Please try again.")}
                    className="btn btn-quiet btn-sm"
                  >
                    Deny
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {team && (
        <section>
          <h2 className="mb-1 text-[17px] font-medium">On your team</h2>
          <ul className="divide-y divide-line">
            {team.map((m) => {
              const who = m.name || m.email;
              const open = asking?.id === m.clinician_id ? asking.to : null;
              return (
                <li key={m.clinician_id} className="py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                    <Person name={who} detail={m.role} capitalize />
                    {m.clinician_id === me ? (
                      <span className="text-[13px] text-text-muted">You</span>
                    ) : (
                      <div className="flex shrink-0 gap-1.5">
                        <button type="button" onClick={() => setAsking({ id: m.clinician_id, to: "reset" })} aria-label={`${who} lost their phone`} className="btn btn-quiet btn-sm">
                          Lost phone
                        </button>
                        <button type="button" onClick={() => setAsking({ id: m.clinician_id, to: "remove" })} aria-label={`Remove ${who}`} className="btn btn-quiet btn-sm">
                          Remove
                        </button>
                      </div>
                    )}
                  </div>
                  {open && (
                    <div className="well mt-2 p-3.5">
                      <p className="text-[15px] leading-relaxed">{QUESTIONS[open].ask(who)}</p>
                      <div className="mt-3 flex gap-2">
                        <button
                          type="button"
                          autoFocus
                          disabled={busy}
                          onClick={() =>
                            act(
                              () => (open === "reset" ? resetSecondStep : removeTeammate)(hospitalId, m.clinician_id),
                              QUESTIONS[open].done(who),
                              "That didn't go through, so nothing changed. Please try again.",
                            )
                          }
                          className={`btn btn-sm ${open === "remove" ? "btn-danger" : "btn-primary"}`}
                        >
                          {QUESTIONS[open].yes}
                        </button>
                        <button type="button" onClick={() => setAsking(null)} className="btn btn-quiet btn-sm">
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}

function Person({ name, detail, capitalize }: { name: string; detail: string; capitalize?: boolean }) {
  return (
    <div className="min-w-0">
      <div className="truncate text-[15px] font-medium">{name}</div>
      <div className={`truncate text-[13px] text-text-muted ${capitalize ? "capitalize" : ""}`}>{detail}</div>
    </div>
  );
}
