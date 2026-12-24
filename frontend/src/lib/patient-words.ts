import { useEffect, useState } from "react";
import en from "./patient-words/en.json";

/**
 * Everything the patient's own pages say, one file per check-in language. `choices` is only what
 * a button shows. The English on the left is still what gets saved, because the safety rules read it.
 */
export type PatientWords = typeof en;

const OTHERS = import.meta.glob<{ default: PatientWords }>(["./patient-words/*.json", "!./patient-words/en.json"]);

/** Null only while another language is on its way. English if it never arrives. */
export function usePatientWords(language: string | undefined): PatientWords | null {
  const load = OTHERS[`./patient-words/${language}.json`];
  const [got, setGot] = useState<{ language?: string; words: PatientWords } | null>(null);
  useEffect(() => {
    if (!load) return;
    let live = true;
    load()
      .then((m) => live && setGot({ language, words: { ...en, ...m.default, choices: { ...en.choices, ...m.default.choices } } }))
      .catch(() => live && setGot({ language, words: en }));
    return () => {
      live = false;
    };
  }, [language, load]);
  if (!load) return en;
  return got && got.language === language ? got.words : null;
}

export function choice(words: PatientWords | null, value: string): string {
  return (words?.choices as Record<string, string> | undefined)?.[value] ?? value;
}
