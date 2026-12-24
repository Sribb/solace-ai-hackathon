import { useMemo, useState } from "react";
import { Check, Search } from "lucide-react";
import { LANGUAGES, t, type LangCode } from "../../lib/i18n";
import { EntryLayout } from "../shell/EntryLayout";
import { CtaButton } from "../ui/Button";

type Props = {
  selected: LangCode;
  onSelect: (code: LangCode) => void;
  onContinue: () => void;
};

// Lower case with accents removed, so "espanol" finds Español.
const norm = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");

/**
 * The first screen a patient sees. Every language is on show in its own script, because
 * someone who can't read English has to spot theirs by sight. Typing narrows the list and
 * matches the English name, the native name or the language code.
 */
export function LanguageGate({ selected, onSelect, onContinue }: Props) {
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = norm(query.trim());
    if (!q) return LANGUAGES;
    return LANGUAGES.filter(
      (l) => norm(l.english).includes(q) || norm(l.native).includes(q) || l.code.toLowerCase().startsWith(q)
    );
  }, [query]);

  return (
    <EntryLayout
      headlineAs="h1"
      headline={t("language_gate_title", selected)}
      sub={t("language_gate_subtitle", selected)}
    >
      <div className="relative">
        <Search
          size={17}
          className="pointer-events-none absolute start-3.5 top-1/2 -translate-y-1/2 text-text-muted"
          aria-hidden
        />
        <input
          type="text"
          inputMode="search"
          autoComplete="off"
          aria-label="Search languages"
          placeholder="Search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || !filtered[0]) return;
            e.preventDefault();
            onSelect(filtered[0].code);
            setQuery("");
          }}
          className="field field-lg w-full !ps-10"
        />
      </div>

      <ul className="-mx-2 mt-3 grid max-h-[42dvh] grid-cols-2 gap-1 overflow-y-auto px-2 py-1">
        {filtered.map((lang) => {
          const isSelected = lang.code === selected;
          return (
            <li key={lang.code}>
              <button
                type="button"
                aria-pressed={isSelected}
                onClick={() => onSelect(lang.code)}
                className={`flex min-h-[56px] w-full items-center justify-between gap-2 rounded-md px-3 py-1.5 text-start transition-colors ${
                  isSelected ? "bg-primary-fixed" : "hover:bg-surface-low"
                }`}
              >
                <span className="min-w-0">
                  <span lang={lang.code} className="block truncate text-[17px] font-medium leading-snug">
                    {lang.native}
                  </span>
                  <span className="block truncate text-[13px] leading-snug text-text-muted">{lang.english}</span>
                </span>
                {isSelected && <Check size={17} strokeWidth={2.25} className="shrink-0 text-primary" aria-hidden />}
              </button>
            </li>
          );
        })}
        {filtered.length === 0 && (
          <li className="col-span-2 px-3 py-6 text-center text-[15px] text-text-muted">
            We don't have that language yet. Please ask the front desk for help.
          </li>
        )}
      </ul>

      <CtaButton type="button" fullWidth onClick={onContinue} className="mt-4">
        {t("continue_button", selected)}
      </CtaButton>
    </EntryLayout>
  );
}
