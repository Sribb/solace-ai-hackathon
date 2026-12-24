import type { ReactNode } from "react";
import { Logo } from "../ui/Logo";

/**
 * The way in. The landing's light field with one white card on it, used for sign-in and
 * every screen that sits between a link and the app.
 */
export function EntryLayout({
  headline,
  sub,
  headlineAs: Headline = "p",
  children,
}: {
  headline?: ReactNode;
  /** "h1" when the card has no heading of its own. */
  headlineAs?: "p" | "h1";
  sub?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="aurora flex min-h-[100dvh] flex-col">
      <div className="px-5 pt-6 sm:px-10 sm:pt-8">
        <Logo size={21} />
      </div>
      <div
        className={`mx-auto grid w-full max-w-6xl flex-1 items-center gap-8 px-5 py-8 sm:px-10 ${
          headline ? "lg:grid-cols-[1.15fr_1fr] lg:gap-16" : "justify-items-center"
        }`}
      >
        {headline && (
          <div className="max-w-xl animate-rise">
            <Headline className="text-[36px] font-normal leading-[1.02] tracking-editorial-tight sm:text-[52px] lg:text-[64px]">
              {headline}
            </Headline>
            {sub && <p className="mt-5 max-w-md text-lg leading-relaxed text-white/80">{sub}</p>}
          </div>
        )}
        <main
          className={`w-full max-w-[440px] animate-rise justify-self-center rounded-2xl bg-surface-lowest p-6 text-ink shadow-lifted sm:p-8 ${
            headline ? "lg:justify-self-end" : ""
          }`}
        >
          {children}
        </main>
      </div>
    </div>
  );
}
