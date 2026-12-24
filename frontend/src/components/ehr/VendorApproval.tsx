import { useId, useState } from "react";
import { ChevronDown, ExternalLink, TriangleAlert } from "lucide-react";
import type { SetupVendor } from "../../lib/ehr";
import { CopyButton, Facts, Pill, type Tone } from "../ui/outcome";
import { VendorMark } from "./VendorMark";

const state = (v: SetupVendor): [string, Tone] =>
  v.ready ? ["Ready", "good"] : v.test_ready ? ["Test system only", "watch"] : ["Not approved yet", "calm"];

const LINK_WORDS = { online: "Open their sign-up page", email: "Read their instructions", ask: "Open their form" } as const;

/** One record system: what to do to get its yes, and everything its form asks for. */
export function VendorApproval({ vendor: v, launch }: { vendor: SetupVendor; launch: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const [word, tone] = state(v);
  const a = v.approval;
  const letter = a.letter.replace("{launch}", launch);
  return (
    <li>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)} className="flex w-full items-center gap-x-4 py-3 text-left">
        <VendorMark vendor={v} size={32} />
        <span className="min-w-0 flex-1">
          <span className="block font-medium">{v.label}</span>
          <span className="block text-[13px] text-text-muted">{v.adds.length ? `Reads, and adds ${v.adds.join(" and ").toLowerCase()}` : "Reads only"}</span>
        </span>
        <Pill tone={tone}>{word}</Pill>
        <ChevronDown size={17} className={`shrink-0 text-text-muted transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && (
        <div id={id} className="space-y-5 pb-6 text-[15px] leading-relaxed sm:pl-12">
          <ol className="list-decimal space-y-1.5 pl-5 marker:text-text-muted">
            {a.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
            <li>
              Put the client ID they give you in the server setting <span className="break-all font-medium">{v.setting}</span>, and its secret in the same name
              ending in SECRET. Restart Solace.
            </li>
          </ol>
          {a.watch && (
            <p className="flex items-start gap-2.5 rounded-xl bg-warning-container px-4 py-3 text-warning">
              <TriangleAlert size={17} className="mt-0.5 shrink-0" aria-hidden />
              {a.watch}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <a href={a.link} target="_blank" rel="noreferrer" className="btn btn-primary btn-sm">
              {LINK_WORDS[a.door]} <ExternalLink size={13} aria-hidden />
              <span className="sr-only">for {v.label}, opens a new tab</span>
            </a>
            {letter && <CopyButton text={letter} label="Copy the whole email" />}
            {a.mail_to && <CopyButton text={a.mail_to} label={`Copy ${a.mail_to}`} />}
          </div>
          <Facts
            items={[
              ["Cost", a.cost],
              ["How long", a.wait],
              ["Then each site", a.then],
            ]}
          />
          <details>
            <summary className="cursor-pointer font-medium">What to put on the form</summary>
            <ul className="mt-3 divide-y divide-line">
              {a.answers.map(({ name, value }) => (
                <li key={name} className="flex flex-wrap items-start gap-x-4 gap-y-2 py-3">
                  <div className="min-w-0 flex-1 basis-64">
                    <p className="text-[13px] text-text-muted">{name}</p>
                    <p className="break-words">{value}</p>
                  </div>
                  <CopyButton text={value} />
                </li>
              ))}
            </ul>
          </details>
          {letter && (
            <details>
              <summary className="cursor-pointer font-medium">Read the email first</summary>
              <pre className="well mt-2 max-h-96 overflow-auto whitespace-pre-wrap break-words p-4 font-sans text-[15px] leading-relaxed">{letter}</pre>
            </details>
          )}
        </div>
      )}
    </li>
  );
}
