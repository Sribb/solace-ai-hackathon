import { api } from "./api";

/** Bedside scores a clinician fills in by hand. The server does the scoring, so the rules live in one place. */

type Choice = { value: string; label: string };
export type ScoreField = { key: string; label: string } & (
  | { kind: "check"; inverted?: boolean }
  | { kind: "number"; min: number; max: number }
  | { kind: "choice"; options: Choice[] }
);
export type Score = {
  key: string;
  name: string;
  use: string;
  fields: ScoreField[];
  /** Highest possible total, for "7 out of 10". */
  outOf?: number;
  /** The stroke scale sends its answers inside one group. */
  group?: string;
};

export type ScoreResult = {
  score?: number;
  risk?: string;
  severity?: string;
  action?: string;
  recommendation?: string;
  annual_stroke_risk?: string;
  mace_30d?: string;
  mortality_30d?: string;
  high_risk?: boolean;
  perc_negative?: boolean;
  failed_criteria?: string[];
  citation: string;
};

const yes = (key: string, label: string): ScoreField => ({ key, label, kind: "check" });
/** PERC asks for the absence of each thing. Ticking what is present is much harder to get wrong. */
const present = (key: string, label: string): ScoreField => ({ key, label, kind: "check", inverted: true });
const pick = (key: string, label: string, ...labels: string[]): ScoreField => ({
  key,
  label,
  kind: "choice",
  options: labels.map((l, i) => ({ value: String(i), label: l })),
});
const scale = (key: string, label: string, options: [number, string][]): ScoreField => ({
  key,
  label,
  kind: "choice",
  options: options.map(([v, l]) => ({ value: String(v), label: l })),
});
const age: ScoreField = { key: "age", label: "Age", kind: "number", min: 0, max: 120 };
const limb = (key: string, label: string) =>
  pick(key, label, "No drift", "Drifts down", "Some effort against gravity", "No effort against gravity", "No movement");

export const SCORES: Score[] = [
  {
    key: "heart",
    name: "Chest pain (HEART)",
    use: "How likely a serious heart problem is in someone with chest pain.",
    outOf: 10,
    fields: [
      pick("history", "Story", "Slightly suspicious", "Moderately suspicious", "Highly suspicious"),
      pick("ekg", "ECG", "Normal", "Nonspecific changes", "Significant ST change"),
      pick("age", "Age", "Under 45", "45 to 64", "65 or older"),
      pick("risk_factors", "Risk factors", "None", "1 or 2", "3 or more, or known artery disease"),
      pick("troponin", "Troponin", "Normal", "1 to 3 times the limit", "More than 3 times the limit"),
    ],
  },
  {
    key: "wells_pe",
    name: "Clot in the lung (Wells)",
    use: "How likely a pulmonary embolism is, before testing.",
    fields: [
      yes("clinical_signs_dvt", "Signs of a leg clot"),
      yes("pe_most_likely", "Pulmonary embolism is the most likely cause"),
      yes("hr_over_100", "Heart rate over 100"),
      yes("immobilization_or_surgery_4wk", "Surgery or bed rest in the last 4 weeks"),
      yes("prior_pe_or_dvt", "Had a clot before"),
      yes("hemoptysis", "Coughing up blood"),
      yes("malignancy", "Active cancer"),
    ],
  },
  {
    key: "perc",
    name: "Rule out a lung clot (PERC)",
    use: "Only for someone you already think is at low risk. Tick anything that is true.",
    fields: [
      present("age_under_50", "Age 50 or older"),
      present("hr_under_100", "Heart rate 100 or more"),
      present("spo2_at_least_95", "Oxygen under 95%"),
      present("no_unilateral_leg_swelling", "One leg swollen"),
      present("no_hemoptysis", "Coughing up blood"),
      present("no_recent_surgery_trauma", "Surgery or injury in the last 4 weeks"),
      present("no_prior_pe_dvt", "Had a clot before"),
      present("no_estrogen", "Taking estrogen"),
    ],
  },
  {
    key: "wells_dvt",
    name: "Clot in the leg (Wells)",
    use: "How likely a deep vein clot is, before testing.",
    fields: [
      yes("active_cancer", "Active cancer"),
      yes("paralysis_or_recent_cast", "Paralysis, or a recent leg cast"),
      yes("bedridden_3d_or_surgery_12wk", "In bed 3 days, or major surgery in the last 12 weeks"),
      yes("tenderness_along_veins", "Tender along the deep veins"),
      yes("entire_leg_swollen", "Whole leg swollen"),
      yes("calf_swelling_3cm", "Calf over 3 cm bigger than the other"),
      yes("pitting_edema", "Pitting swelling in that leg only"),
      yes("collateral_superficial_veins", "Surface veins showing that aren't varicose"),
      yes("prior_dvt", "Had a leg clot before"),
      yes("alternative_dx_likely", "Something else is at least as likely"),
    ],
  },
  {
    key: "curb65",
    name: "Pneumonia (CURB-65)",
    use: "How serious a pneumonia is, and where to treat it.",
    outOf: 5,
    fields: [
      yes("confusion", "New confusion"),
      yes("bun_over_19", "BUN over 19 mg/dL"),
      yes("rr_at_least_30", "30 or more breaths a minute"),
      yes("sbp_under_90_or_dbp_at_most_60", "Blood pressure under 90 on top, or 60 or less on the bottom"),
      yes("age_at_least_65", "Age 65 or older"),
    ],
  },
  {
    key: "qsofa",
    name: "Sepsis at the bedside (qSOFA)",
    use: "A quick look at who may do badly with an infection. A low score doesn't rule out sepsis.",
    outOf: 3,
    fields: [
      yes("rr_at_least_22", "22 or more breaths a minute"),
      yes("altered_mental", "Not thinking clearly"),
      yes("sbp_at_most_100", "Top blood pressure number 100 or less"),
    ],
  },
  {
    key: "cha2ds2_vasc",
    name: "Stroke risk with atrial fibrillation",
    use: "The CHA2DS2-VASc score, for deciding on a blood thinner.",
    outOf: 9,
    fields: [
      age,
      { key: "sex", label: "Sex", kind: "choice", options: [{ value: "F", label: "Female" }, { value: "M", label: "Male" }] },
      yes("chf", "Heart failure"),
      yes("hypertension", "High blood pressure"),
      yes("diabetes", "Diabetes"),
      yes("stroke_tia_thromboembolism", "Stroke, mini-stroke or clot before"),
      yes("vascular_disease", "Heart attack or artery disease before"),
    ],
  },
  {
    key: "centor",
    name: "Strep throat (Centor)",
    use: "Who needs a strep test.",
    fields: [
      age,
      yes("tonsillar_exudate", "White patches or swelling on the tonsils"),
      yes("tender_anterior_cervical_nodes", "Tender glands at the front of the neck"),
      yes("fever_history", "Fever over 38 °C"),
      yes("cough_absent", "No cough"),
    ],
  },
  {
    key: "gcs",
    name: "Coma scale (Glasgow)",
    use: "How awake someone is after an injury or illness.",
    outOf: 15,
    fields: [
      scale("eye", "Eyes open", [[4, "On their own"], [3, "To a voice"], [2, "To pressure"], [1, "Not at all"]]),
      scale("verbal", "Speech", [[5, "Makes sense"], [4, "Confused"], [3, "Single words"], [2, "Sounds only"], [1, "None"]]),
      scale("motor", "Best movement", [
        [6, "Follows commands"],
        [5, "Reaches toward pressure"],
        [4, "Pulls away"],
        [3, "Bends abnormally"],
        [2, "Straightens abnormally"],
        [1, "None"],
      ]),
    ],
  },
  {
    key: "nihss",
    name: "Stroke scale (NIHSS)",
    use: "How severe a stroke is. Go through it in order.",
    outOf: 42,
    group: "items",
    fields: [
      pick("loc", "Alertness", "Alert", "Wakes with a light touch", "Needs repeated or strong touch", "Not responding"),
      pick("loc_questions", "Knows the month and their age", "Both right", "One right", "Neither"),
      pick("loc_commands", "Opens and closes eyes and hand", "Does both", "Does one", "Neither"),
      pick("best_gaze", "Eye movement side to side", "Normal", "Partly limited", "Eyes forced to one side"),
      pick("visual", "Side vision", "Full", "Partial loss", "Half missing", "Blind both sides"),
      pick("facial_palsy", "Face", "Even", "Minor droop", "Lower face paralyzed", "One or both sides fully paralyzed"),
      limb("motor_arm_left", "Left arm"),
      limb("motor_arm_right", "Right arm"),
      limb("motor_leg_left", "Left leg"),
      limb("motor_leg_right", "Right leg"),
      pick("limb_ataxia", "Clumsy arm or leg", "None", "One limb", "Two limbs"),
      pick("sensory", "Feeling", "Normal", "Mild to moderate loss", "Severe or total loss"),
      pick("best_language", "Language", "Normal", "Mild to moderate trouble", "Severe trouble", "Can't speak or understand"),
      pick("dysarthria", "Slurring", "None", "Mild to moderate", "Can't be understood"),
      pick("extinction_inattention", "Ignores one side", "No", "One sense", "More than one sense"),
    ],
  },
];

export type Answers = Record<string, string | boolean>;

/** The first question still blank, or null when it's ready to score. */
export function missing(score: Score, answers: Answers): string | null {
  for (const f of score.fields) {
    if (f.kind === "check") continue;
    const a = String(answers[f.key] ?? "").trim();
    if (!a) return f.label;
    if (f.kind === "number" && !(Number(a) >= f.min && Number(a) <= f.max)) return f.label;
  }
  return null;
}

export async function calculateScore(hospitalId: string, score: Score, answers: Answers): Promise<ScoreResult> {
  const inputs = Object.fromEntries(
    score.fields.map((f) => {
      if (f.kind === "check") return [f.key, Boolean(answers[f.key]) !== Boolean(f.inverted)];
      const a = String(answers[f.key]);
      return [f.key, f.key === "sex" ? a : Number(a)];
    }),
  );
  const { data } = await api.post<{ result?: ScoreResult; error?: string }>(`/api/${hospitalId}/cds/calculate`, {
    key: score.key,
    inputs: score.group ? { [score.group]: inputs } : inputs,
  });
  if (!data.result) throw new Error("score failed");
  return data.result;
}
