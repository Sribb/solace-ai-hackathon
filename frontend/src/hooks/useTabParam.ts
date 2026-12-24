import { useSearchParams } from "react-router-dom";
import type { TabItem } from "../components/ui/Tabs";

/** The open tab lives in the address, so refresh, the back button and shared links keep it. */
export function useTabParam<T extends string>(tabs: TabItem<T>[], first: T): [T, (key: T) => void] {
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab = tabs.find((t) => t.key === asked)?.key ?? first;
  const set = (key: T) =>
    setParams((now) => {
      const next = new URLSearchParams(now);
      next.set("tab", key);
      return next;
    });
  return [tab, set];
}
