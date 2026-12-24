import { useState } from "react";
import { Activity, Beaker, Check, ScanLine, UserPlus } from "lucide-react";
import { saveChosenOrders } from "../../lib/api";
import { when } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import type { ChosenOrders, WorkupOrders } from "../../types";
import { ErrorNote, Section } from "../ui/kit";

type Props = { hospitalId: string; patientId: string; orders: WorkupOrders; chosen?: ChosenOrders | null };

const GROUPS = [
  { key: "labs", title: "Labs", Icon: Beaker },
  { key: "imaging", title: "Imaging", Icon: ScanLine },
  { key: "monitoring", title: "Monitoring", Icon: Activity },
  { key: "consults", title: "Consults", Icon: UserPlus },
] as const;

/** Suggested orders. The clinician picks, and the picks stay on the chart for the next person. */
export function WorkupPanel({ hospitalId, patientId, orders, chosen }: Props) {
  const all = [...new Set(GROUPS.flatMap((g) => orders[g.key] ?? []))];
  const save = useRequest(saveChosenOrders, "We couldn't save those orders. Please try again.");
  const saved = save.data ?? chosen ?? null;
  const [edits, setEdits] = useState<string[] | null>(null);
  const picked = edits ?? saved?.orders ?? [];
  if (all.length === 0) return null;

  const toggle = (order: string) => setEdits(picked.includes(order) ? picked.filter((o) => o !== order) : [...picked, order]);
  const store = async () => {
    if (await save.run(hospitalId, patientId, picked)) setEdits(null);
  };
  return (
    <Section
      title="Suggested orders"
      aside={
        <button type="button" onClick={() => setEdits(all)} className="btn btn-quiet btn-sm">
          Pick all {all.length}
        </button>
      }
    >
      <div className="panel flex flex-col gap-4 p-5">
        {GROUPS.map(({ key, title, Icon }) =>
          orders[key]?.length ? (
            <div key={key}>
              <div className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium text-text-muted">
                <Icon size={13} aria-hidden />
                {title}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {orders[key].map((order) => {
                  const on = picked.includes(order);
                  return (
                    <button
                      key={order}
                      type="button"
                      aria-pressed={on}
                      onClick={() => toggle(order)}
                      className={`inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 py-1 text-left text-[13px] font-medium transition-colors ${
                        on ? "bg-primary text-white" : "bg-surface-low text-ink hover:bg-primary-fixed"
                      }`}
                    >
                      {on && <Check size={11} aria-hidden />}
                      {order}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null,
        )}
        {orders.rationale && <p className="border-t border-line pt-3 text-[13px] leading-relaxed text-text-muted">{orders.rationale}</p>}
        <div className="flex flex-wrap items-center gap-3">
          {edits && (
            <button type="button" onClick={() => void store()} disabled={save.busy} className="btn btn-primary btn-sm">
              {save.busy ? "Saving" : picked.length ? `Save ${picked.length} to the chart` : "Save with none picked"}
            </button>
          )}
          <p className="text-[13px] text-text-muted" role="status">
            {!edits && saved?.orders.length
              ? `${saved.orders.length} picked by ${saved.by}, ${when(saved.at)}. Place them in your order system too.`
              : "Tap the ones you want. Solace keeps your picks on the chart. It doesn't send them to the lab."}
          </p>
        </div>
        {save.error && <ErrorNote onDismiss={() => save.setError(null)}>{save.error}</ErrorNote>}
      </div>
    </Section>
  );
}
