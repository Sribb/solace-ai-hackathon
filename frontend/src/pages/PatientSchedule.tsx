import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { ArrowLeft, Check, Loader2, Phone, User } from "lucide-react";
import { bookTime, openTimes, type Booking, type Slot } from "../lib/api-booking";
import { errorText } from "../lib/errors";
import { EntryLayout } from "../components/shell/EntryLayout";
import { FindBooking } from "../components/patient/FindBooking";
import { CtaButton } from "../components/ui/Button";
import { Logo } from "../components/ui/Logo";

/**
 * Book a visit without an account: pick a time, say who you are, keep the code.
 * Every time is shown on the hospital's own clock, wherever the visitor is.
 */
export default function PatientSchedule() {
  const { hospitalId = "demo" } = useParams<{ hospitalId: string }>();
  const [slots, setSlots] = useState<Slot[]>([]);
  const [zone, setZone] = useState("UTC");
  const [loading, setLoading] = useState(true);
  const [chosen, setChosen] = useState<Slot | null>(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState<{ appointment: Booking; texted: boolean } | null>(null);
  const [finding, setFinding] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const open = await openTimes(hospitalId);
      setZone(open.time_zone);
      setSlots(open.slots);
    } catch (e) {
      setError(errorText(e, "We couldn't load the open times. Please try again."));
    } finally {
      setLoading(false);
    }
  }, [hospitalId]);
  useEffect(() => {
    void refresh();
  }, [refresh]);

  const dayGroups = useMemo(() => {
    // "en-CA" writes a date as 2026-05-04, which sorts and reads back cleanly.
    const dayOf = new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" });
    const groups = new Map<string, Slot[]>();
    for (const s of slots) {
      const day = dayOf.format(new Date(s.iso));
      groups.set(day, [...(groups.get(day) || []), s]);
    }
    return Array.from(groups.entries());
  }, [slots, zone]);

  const [activeDay, setActiveDay] = useState<string>("");
  useEffect(() => {
    if (dayGroups.length > 0 && !dayGroups.some(([day]) => day === activeDay)) setActiveDay(dayGroups[0][0]);
  }, [dayGroups, activeDay]);

  async function submit() {
    if (!chosen || !name.trim() || !phone.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setConfirmed(
        await bookTime(hospitalId, {
          slot_iso: chosen.iso,
          patient_name: name.trim(),
          patient_phone: phone.trim(),
          reason: reason.trim(),
        }),
      );
    } catch (e) {
      if ((e as { response?: { status?: number } }).response?.status === 409) {
        setError("Someone just took that time. Please pick another.");
        setChosen(null);
        void refresh();
      } else {
        setError(errorText(e, "We couldn't book that time. Please try again."));
      }
    } finally {
      setBusy(false);
    }
  }

  if (confirmed) {
    return (
      <EntryLayout>
        <Check size={32} strokeWidth={1.75} className="text-primary" aria-hidden="true" />
        <h1 className="mt-3 text-[32px] font-medium leading-tight">You're booked</h1>
        <p className="mt-1 text-[17px] leading-relaxed">
          {confirmed.appointment.patient_name}, {confirmed.appointment.slot_label}
        </p>
        <div className="well mt-5 p-4">
          <div className="text-[13px] text-text-muted">Your code</div>
          <div className="mt-0.5 text-[32px] font-medium leading-tight tabular-nums">{confirmed.appointment.confirmation_code}</div>
        </div>
        <p className="mt-4 text-[15px] leading-relaxed text-text-muted">
          {confirmed.texted ? `We texted this to ${phone}.` : "Write this code down or take a picture of it."} To cancel, enter it on
          the booking page.
        </p>
        <Link to={`/${hospitalId}`} className="btn btn-primary btn-lg mt-6 w-full">
          Done
        </Link>
      </EntryLayout>
    );
  }

  return (
    <div className="glow flex min-h-[100dvh] flex-col">
      <header
        className="mx-auto flex w-full max-w-xl items-center gap-1 px-5 pb-2"
        style={{ paddingTop: "calc(1.25rem + env(safe-area-inset-top, 0px))" }}
      >
        <Link to={`/${hospitalId}`} aria-label="Back to check-in" className="btn btn-quiet -ml-3 h-11 w-11 px-0">
          <ArrowLeft size={20} aria-hidden />
        </Link>
        <Logo size={18} />
      </header>

      <main
        className="mx-auto flex w-full max-w-xl flex-1 flex-col gap-6 px-5 pt-6"
        style={{ paddingBottom: "calc(2.5rem + env(safe-area-inset-bottom, 0px))" }}
      >
        <div>
          <h1 className="text-[34px] font-medium leading-[1.08] sm:text-[42px]">Book your visit</h1>
          <p className="mt-2.5 text-[17px] leading-relaxed text-text-muted">
            Pick a 30-minute time. You'll get a code to keep.
          </p>
          <button type="button" onClick={() => setFinding((f) => !f)} aria-expanded={finding} className="mt-2 text-[15px] text-primary underline underline-offset-4">
            Already booked? Find or cancel your visit
          </button>
        </div>

        {finding && <FindBooking hospitalId={hospitalId} onCancelled={() => void refresh()} />}

        {loading && (
          <div role="status" className="flex items-center gap-2 text-text-muted">
            <Loader2 size={16} className="animate-spin" /> Finding open times
          </div>
        )}
        {error && !loading && (
          <div role="alert" className="rounded-xl bg-error-container px-4 py-3 text-[15px] text-error">{error}</div>
        )}

        {!loading && !error && dayGroups.length === 0 && (
          <div className="slab p-8 text-center text-[17px] leading-relaxed text-text-muted">
            There are no open times in the next 7 days. Please call the clinic.
          </div>
        )}

        {!loading && dayGroups.length > 0 && (
          <>
            {/* Day strip */}
            <div
              role="tablist"
              aria-label="Choose a day"
              className="no-scrollbar -mx-5 flex gap-2 overflow-x-auto px-5 py-1"
            >
              {dayGroups.map(([day, daySlots]) => {
                const d = new Date(day + "T12:00:00Z");
                const isActive = day === activeDay;
                const fullLabel = d.toLocaleDateString(undefined, {
                  timeZone: "UTC",
                  weekday: "long",
                  month: "long",
                  day: "numeric",
                });
                return (
                  <button
                    key={day}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    aria-label={`${fullLabel}, ${daySlots.length} slot${daySlots.length === 1 ? "" : "s"} available`}
                    onClick={() => setActiveDay(day)}
                    className={`flex min-w-[78px] shrink-0 flex-col items-center rounded-lg px-3 py-2.5 shadow-soft transition-colors ${
                      isActive ? "bg-primary text-white" : "bg-surface-lowest hover:bg-primary-fixed"
                    }`}
                  >
                    <span className="text-[13px] font-medium opacity-80">
                      {d.toLocaleDateString(undefined, { timeZone: "UTC", weekday: "short" })}
                    </span>
                    <span className="text-[17px] font-medium">
                      {d.toLocaleDateString(undefined, { timeZone: "UTC", month: "short", day: "numeric" })}
                    </span>
                    <span className={`text-xs mt-0.5 ${isActive ? "opacity-80" : "text-text-muted"}`}>
                      {daySlots.length} open
                    </span>
                  </button>
                );
              })}
            </div>

            {/* Slot grid */}
            <div role="group" aria-label="Available times" className="grid grid-cols-3 gap-2">
              {(dayGroups.find((g) => g[0] === activeDay)?.[1] || []).map((s) => {
                const t = new Date(s.iso);
                const isChosen = chosen?.iso === s.iso;
                const timeLabel = t.toLocaleTimeString([], {
                  timeZone: zone,
                  hour: "numeric",
                  minute: "2-digit",
                  hour12: true,
                });
                return (
                  <button
                    key={s.iso}
                    type="button"
                    aria-pressed={isChosen}
                    aria-label={`Book ${timeLabel}`}
                    onClick={() => setChosen(s)}
                    className={`h-12 rounded-md text-[15px] font-medium tabular-nums shadow-soft transition-colors ${
                      isChosen
                        ? "bg-primary text-white"
                        : "bg-surface-lowest hover:bg-primary-fixed"
                    }`}
                  >
                    {timeLabel}
                  </button>
                );
              })}
            </div>

            {chosen && (
              <div
                className="panel animate-rise p-5 flex flex-col gap-3"
              >
                <div>
                  <div className="text-[15px] text-text-muted">You picked</div>
                  <div className="mt-0.5 text-[22px] font-medium leading-snug tracking-editorial">{chosen.label}</div>
                </div>

                <div className="grid grid-cols-1 gap-3 mt-1">
                  <Field
                    icon={User}
                    label="Your full name"
                    value={name}
                    onChange={setName}
                    placeholder="Marcus Johnson"
                  />
                  <Field
                    icon={Phone}
                    label="Phone number"
                    value={phone}
                    onChange={setPhone}
                    placeholder="(512) 555-0177"
                    inputMode="tel"
                  />
                  <Field
                    label="Reason for visit (optional)"
                    value={reason}
                    onChange={setReason}
                    placeholder="Annual checkup"
                  />
                </div>

                <CtaButton type="button" fullWidth onClick={submit} disabled={!name.trim() || !phone.trim()} loading={busy}>
                  Book this time
                </CtaButton>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}


function Field({
  label,
  value,
  onChange,
  placeholder,
  icon: Icon,
  inputMode,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  icon?: typeof User;
  inputMode?: "tel" | "text";
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="label">{label}</span>
      <div className="relative">
        {Icon && (
          <Icon
            size={14}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-text-muted pointer-events-none"
          />
        )}
        <input
          type={inputMode || "text"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className={`field field-lg w-full ${Icon ? "!pl-9" : ""}`}
        />
      </div>
    </label>
  );
}
