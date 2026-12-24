import { useEffect } from "react";
import { isRTL } from "../lib/i18n";

/** Tells the browser which language the page is in, so Arabic, Persian and Urdu read right to left. */
export function usePageLanguage(language: string) {
  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("dir", isRTL(language) ? "rtl" : "ltr");
    root.setAttribute("lang", language);
    return () => {
      root.setAttribute("dir", "ltr");
      root.setAttribute("lang", "en");
    };
  }, [language]);
}
