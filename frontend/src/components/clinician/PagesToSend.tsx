import { useEffect, useState, type ReactNode } from "react";
import { Download, PenLine } from "lucide-react";
import { pagesAsPdf, type PageSection } from "../../lib/api-inbox";
import { saveFile } from "../../lib/download";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { AreaField } from "../ui/forms";
import { CopyButton } from "../ui/outcome";

/** Something written for an insurer. The clinician can change any word before it leaves. */
export function PagesToSend({
  hospitalId,
  title,
  fileName,
  sections,
  children,
}: {
  hospitalId: string;
  title: string;
  fileName: string;
  sections: PageSection[];
  children?: ReactNode;
}) {
  const [pages, setPages] = useState(sections);
  const [editing, setEditing] = useState(false);
  const pdf = useRequest(pagesAsPdf, "We couldn't make the PDF.");
  // Compared as text, because the same words arrive as a new list on every render.
  const words = JSON.stringify(sections);
  useEffect(() => {
    setPages(JSON.parse(words) as PageSection[]);
    setEditing(false);
  }, [words]);

  const text = pages.map((s) => [s.heading, s.body].filter(Boolean).join("\n")).join("\n\n");
  const download = async () => {
    const file = await pdf.run(hospitalId, pages);
    if (file) saveFile(file, `${fileName}.pdf`);
  };

  return (
    <Panel>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-[17px] font-medium tracking-editorial">{title}</h2>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn btn-secondary btn-sm" aria-pressed={editing} onClick={() => setEditing(!editing)}>
            <PenLine size={14} aria-hidden />
            {editing ? "Done editing" : "Edit the wording"}
          </button>
          <CopyButton text={text} />
          <ActionButton onClick={() => void download()} busy={pdf.busy} icon={Download} className="btn-sm">
            Download PDF
          </ActionButton>
        </div>
      </div>
      {pdf.error && (
        <div className="mb-3">
          <ErrorNote onDismiss={() => pdf.setError(null)}>{pdf.error}</ErrorNote>
        </div>
      )}
      <div className="space-y-4">
        {pages.map((s, i) =>
          editing ? (
            <AreaField
              key={i}
              label={s.heading || "Letter"}
              value={s.body}
              onChange={(body) => setPages((now) => now.map((x, j) => (j === i ? { ...x, body } : x)))}
              rows={Math.min(18, Math.max(3, s.body.split("\n").length + Math.ceil(s.body.length / 120)))}
              maxLength={30000}
            />
          ) : (
            <section key={i}>
              {s.heading && <h3 className="text-[15px] font-medium">{s.heading}</h3>}
              <p className="mt-1 max-w-3xl whitespace-pre-wrap break-words text-[15px] leading-relaxed">{s.body}</p>
            </section>
          ),
        )}
      </div>
      {children}
    </Panel>
  );
}
