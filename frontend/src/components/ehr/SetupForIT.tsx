import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { setupFacts, type Approval } from "../../lib/ehr";
import { useRequest } from "../../hooks/useRequest";
import { ErrorNote } from "../ui/kit";
import { CopyButton } from "../ui/outcome";
import { VendorApproval } from "./VendorApproval";

const DOORS: [Approval["door"], string, string][] = [
  ["online", "Apply online", "Make an account, fill in one form, and paste the answers from here."],
  ["email", "Send one email", "It's written for you. Fill in the parts in brackets."],
  ["ask", "Ask them first", "These start with a form or a call, and take longer."],
];

/** What it takes to get Solace approved by each record system, and turned on. */
export function SetupForIT({ hospitalId }: { hospitalId: string }) {
  const [open, setOpen] = useState(false);
  const { data, busy, error, run } = useRequest(setupFacts, "We couldn't load the setup details.");
  const toggle = () => {
    if (!open && !data) void run(hospitalId);
    setOpen(!open);
  };
  const launch = `${window.location.origin}/${hospitalId}/ehr/open`;
  const addresses: [string, string, string][] = data
    ? [
        ["Redirect address", data.redirect_url, "Where the record system sends people back after they sign in."],
        ["Launch address", launch, "Opens Solace from a button inside the record system."],
        ["Public key address", data.keys_url, "For systems that check a signing key instead of a password."],
      ]
    : [];

  return (
    <section className="panel p-5">
      <button type="button" onClick={toggle} aria-expanded={open} className="flex w-full items-center justify-between gap-3 text-left">
        <span>
          <span className="block text-[17px] font-medium">For your IT team</span>
          <span className="block text-[15px] text-text-muted">Get Solace approved by your record system. Each one asks once.</span>
        </span>
        <ChevronDown size={18} className={`shrink-0 text-text-muted transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && (
        <div className="mt-5 space-y-7 border-t border-line pt-5">
          {error && <ErrorNote>{error}</ErrorNote>}
          {busy && <p className="text-[15px] text-text-muted">Loading the details</p>}
          {data && (
            <>
              <div>
                <h3 className="font-medium">Every form asks for these addresses</h3>
                <ul className="mt-3 space-y-3">
                  {addresses.map(([name, value, why]) => (
                    <li key={name} className="well flex flex-wrap items-center gap-x-4 gap-y-2 p-3.5">
                      <div className="min-w-0 flex-1 basis-64">
                        <p className="font-medium">{name}</p>
                        <p className="break-all text-[15px]">{value}</p>
                        <p className="text-[13px] text-text-muted">{why}</p>
                      </div>
                      <CopyButton text={value} />
                    </li>
                  ))}
                </ul>
              </div>
              {DOORS.map(([door, title, why]) => (
                <div key={door}>
                  <h3 className="font-medium">{title}</h3>
                  <p className="text-[15px] text-text-muted">{why}</p>
                  <ul className="mt-2 divide-y divide-line">
                    {data.vendors
                      .filter((v) => v.approval.door === door)
                      .map((v) => (
                        <VendorApproval key={v.id} vendor={v} launch={launch} />
                      ))}
                  </ul>
                </div>
              ))}
            </>
          )}
        </div>
      )}
    </section>
  );
}
