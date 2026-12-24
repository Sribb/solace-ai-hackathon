/**
 * Tour registry. Each entry is a self-contained tour definition; pages reference
 * a tour by its id when mounting <TourLauncher tourId="..." />.
 *
 * Anchor strings here MUST match `data-tour="<anchor>"` attributes added to the
 * corresponding page. Steps whose anchor is missing at runtime are skipped
 * gracefully (see useTour), so a tour never breaks if a panel is conditionally
 * rendered (e.g. the patient detail drawer is closed).
 */

import type { TourDefinition } from "./tour-types";

export const CLINICIAN_DASHBOARD_TOUR: TourDefinition = {
  id: "clinician-dashboard-v1",
  label: "Dashboard tour",
  steps: [
    {
      id: "intro",
      title: "Welcome to Solace",
      body: "This takes about a minute. It shows you the waiting room and where everything lives. You can skip it and come back any time.",
    },
    {
      id: "stats",
      title: "Your shift at a glance",
      body: "How many people are waiting, who is in more pain, and how long the wait is. It updates on its own every few seconds.",
      anchor: "stat-strip",
      placement: "bottom",
    },
    {
      id: "queue",
      title: "Who needs you first",
      body: "Everyone who has checked in, sorted by need. The number is their priority: 1 is the most urgent, 5 the least. Pick a person to open their chart.",
      anchor: "patient-queue",
      placement: "top",
    },
    {
      id: "refine",
      title: "Vitals make the score better",
      body: "The first number comes from what the patient told us. Add their vitals in the chart and Solace scores them again, and shows what changed its mind.",
    },
    {
      id: "nav",
      title: "Everything else is here",
      body: "Notes, messages, letters and clinical tools. This menu stays put as you move around.",
      anchor: "admin-nav",
      placement: "right",
    },
    {
      id: "qr",
      title: "How patients check in",
      body: "They scan this code with their phone. Open it full screen to show it in the waiting room. New people appear in your list on their own.",
      anchor: "checkin-qr",
      placement: "right",
    },
    {
      id: "help",
      title: "See this again",
      body: "Press this button whenever you want the tour back.",
      anchor: "tour-launcher",
      placement: "left",
    },
  ],
};

export const TOUR_REGISTRY: Record<string, TourDefinition> = {
  [CLINICIAN_DASHBOARD_TOUR.id]: CLINICIAN_DASHBOARD_TOUR,
};
