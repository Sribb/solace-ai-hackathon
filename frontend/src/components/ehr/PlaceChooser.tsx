import { useEffect, useState } from "react";
import { ChevronRight, FlaskConical, Search, X } from "lucide-react";
import { findPlaces, lastPlace, type Choices, type Place, type VendorChoice } from "../../lib/ehr";
import { useRequest } from "../../hooks/useRequest";
import { ErrorNote } from "../ui/kit";
import { VendorMark } from "./VendorMark";

const FIRST = 6;
/** A system with this few places can simply list them. */
const FEW = 12;

/** Find your hospital by name, or start from the record system it uses. */
export function PlaceChooser({
  hospitalId,
  choices,
  vendorId,
  onVendor,
  onPick,
}: {
  hospitalId: string;
  choices: Choices;
  vendorId: string;
  onVendor: (id: string) => void;
  onPick: (place: Place) => void;
}) {
  const [text, setText] = useState("");
  const [all, setAll] = useState(false);
  const { data, busy, error, run, clear } = useRequest(findPlaces, "We couldn't search just now. Try again in a moment.");
  const vendor = choices.vendors.find((v) => v.id === vendorId);
  const last = lastPlace(hospitalId);
  const asked = text.trim();
  const ready = asked.length >= 2 || (!!vendor && vendor.places <= FEW);

  useEffect(() => {
    if (!ready) return clear();
    const t = window.setTimeout(() => void run(asked, vendorId), asked ? 220 : 0);
    return () => window.clearTimeout(t);
  }, [asked, vendorId, ready, run, clear]);

  const total = choices.vendors.reduce((n, v) => n + v.places, 0);
  const shown = all ? choices.vendors : choices.vendors.slice(0, FIRST);

  return (
    <div className="flex flex-col gap-5">
      {vendor && (
        <div className="well flex items-center gap-3 p-2.5">
          <VendorMark vendor={vendor} size={32} />
          <span className="min-w-0 flex-1 truncate font-medium">{vendor.label}</span>
          <button type="button" onClick={() => onVendor("")} aria-label={`Stop looking only at ${vendor.label}`} className="btn btn-quiet h-9 w-9 px-0">
            <X size={16} aria-hidden />
          </button>
        </div>
      )}

      <label className="relative block">
        <span className="sr-only">Hospital or clinic name</span>
        <Search size={18} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted" aria-hidden />
        <input
          type="search"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={vendor ? `Search ${vendor.places.toLocaleString()} on ${vendor.label}` : "Hospital or clinic name"}
          autoComplete="off"
          maxLength={80}
          className="field field-lg w-full pl-11 [&::-webkit-search-cancel-button]:appearance-none"
        />
      </label>

      {error && <ErrorNote>{error}</ErrorNote>}
      <p role="status" className="sr-only">
        {data ? `${data.total} found` : busy ? "Searching" : ""}
      </p>

      {vendor?.note && <p className="text-sm leading-relaxed text-text-muted">{vendor.note}</p>}

      {ready && data && data.places.length > 0 && (
        <div className={busy ? "opacity-60 transition-opacity" : "transition-opacity"}>
          <ul className="-mx-2 flex max-h-[336px] flex-col overflow-y-auto">
            {data.places.map((p) => (
              <li key={`${p.vendor.id} ${p.name} ${p.url}`}>
                <PlaceRow place={p} onPick={onPick} />
              </li>
            ))}
          </ul>
          {data.total > data.places.length && (
            <p className="mt-2 text-[13px] text-text-muted">
              Showing {data.places.length} of {data.total.toLocaleString()}. Type more of the name to narrow it down.
            </p>
          )}
        </div>
      )}
      {ready && data && data.places.length === 0 && !busy && (
        <p className="text-[15px] leading-relaxed text-text-muted">
          <span className="font-medium text-ink">Nothing by that name.</span> Try fewer words, or the name of the health system that runs it.
        </p>
      )}

      {!ready && !vendor && (
        <>
          {last && (
            <div>
              <p className="label mb-1.5">Last time</p>
              <div className="-mx-2">
                <PlaceRow place={last} onPick={onPick} />
              </div>
            </div>
          )}
          <div>
            <p className="label mb-2">Or start with the record system</p>
            <ul className="grid grid-cols-2 gap-2">
              {shown.map((v) => (
                <li key={v.id} className="min-w-0">
                  <VendorButton vendor={v} onClick={() => onVendor(v.id)} />
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => setAll(!all)} aria-expanded={all} className="btn btn-quiet btn-sm mt-2 -ml-2">
              {all ? "Show fewer" : `Show all ${choices.vendors.length}`}
            </button>
          </div>
        </>
      )}

      {vendor?.test && !asked && <TestRow place={vendor.test} onPick={onPick} />}
      {choices.practice && !vendor && !asked && <TestRow place={choices.practice} onPick={onPick} />}

      {!vendor && !asked && (
        <p className="text-[13px] leading-relaxed text-text-muted">
          {total.toLocaleString()} US hospitals and clinics, from public lists kept by the government, Epic and Oracle.
        </p>
      )}
    </div>
  );
}

function VendorButton({ vendor, onClick }: { vendor: VendorChoice; onClick: () => void }) {
  const [name, was] = vendor.label.split(" ("); // "Oracle Health (Cerner)": many still know it by the old name
  return (
    <button type="button" onClick={onClick} className="btn btn-secondary h-12 w-full justify-start gap-2.5 px-2.5">
      <VendorMark vendor={vendor} size={28} />
      <span className="min-w-0 text-left leading-tight">
        <span className="block truncate text-[15px]">{name}</span>
        {was && <span className="block truncate text-[12px] font-normal text-text-muted">{was.replace(")", "")}</span>}
      </span>
    </button>
  );
}

const rowClass = "flex w-full items-center gap-3 rounded-md px-2 py-2.5 text-left transition-colors hover:bg-ink/5";

function PlaceRow({ place, onPick }: { place: Place; onPick: (p: Place) => void }) {
  return (
    <button type="button" onClick={() => onPick(place)} className={rowClass}>
      <VendorMark vendor={place.vendor} />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{place.name}</span>
        <span className="block truncate text-[13px] text-text-muted">
          {place.test ? "Made-up patients" : [place.vendor.label, place.town].filter(Boolean).join(", ")}
        </span>
      </span>
      <ChevronRight size={17} className="shrink-0 text-text-muted" aria-hidden />
    </button>
  );
}

function TestRow({ place, onPick }: { place: Place; onPick: (p: Place) => void }) {
  return (
    <button type="button" onClick={() => onPick(place)} className="flex w-full items-center gap-3 rounded-xl bg-primary-fixed p-3.5 text-left text-primary-container transition-shadow hover:shadow-soft">
      <FlaskConical size={20} strokeWidth={1.75} className="shrink-0" aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{place.vendor.kind === "practice" ? "Try it with made-up patients" : `Use the ${place.name}`}</span>
        <span className="block text-[13px]">
          {place.vendor.kind === "practice" ? "A public practice hospital with a real sign-in" : "Made-up patients. You need a test login from them."}
        </span>
      </span>
      <ChevronRight size={17} className="shrink-0" aria-hidden />
    </button>
  );
}
