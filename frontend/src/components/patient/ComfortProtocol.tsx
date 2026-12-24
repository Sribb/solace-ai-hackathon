import type { ComfortAction } from "../../types";

type Props = { actions: ComfortAction[] };

/** Things the patient can do while they wait, in order. */
export function ComfortProtocol({ actions }: Props) {
  if (!actions.length) return null;
  return (
    <ol className="slab flex flex-col gap-2 p-2">
      {actions.map((action, i) => (
        <li key={`${action.title}-${i}`} className="panel flex gap-4 p-4">
          <span
            aria-hidden
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded bg-primary-fixed text-[15px] font-semibold text-primary"
          >
            {i + 1}
          </span>
          <div>
            <div className="text-[17px] font-medium leading-snug tracking-editorial">{action.title}</div>
            <div className="mt-1 text-[15px] leading-relaxed text-text-muted">{action.instruction}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}
