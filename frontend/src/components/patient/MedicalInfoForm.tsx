import { Chip } from "../ui/Chip";
import { t } from "../../lib/i18n";
import { choice, usePatientWords } from "../../lib/patient-words";
import type { MedicalInfo, Sex } from "../../types";

type Props = {
  value: MedicalInfo;
  onChange: (next: MedicalInfo) => void;
  language?: string;
};

const ALLERGY_OPTIONS = ["None", "Penicillin", "Sulfa", "Aspirin", "NSAIDs", "Latex", "Peanuts", "Shellfish"];
const MEDICATION_OPTIONS = [
  "None",
  "Blood thinners",
  "Insulin",
  "BP meds",
  "Heart meds",
  "Birth control",
  "SSRIs",
  "Pain meds",
  "Steroids",
];
const CONDITION_OPTIONS = [
  "None",
  "Diabetes",
  "Hypertension",
  "Heart disease",
  "Heart failure",
  "Asthma",
  "COPD",
  "Kidney disease",
  "Cancer",
  "Stroke (prior)",
  "Epilepsy",
  "Depression/Anxiety",
];

const BLOOD_THINNERS = ["Warfarin", "Apixaban (Eliquis)", "Rivaroxaban (Xarelto)", "Dabigatran (Pradaxa)", "Aspirin", "Other"];

const SEVERITY_ORDER: Array<"mild" | "moderate" | "anaphylaxis"> = ["mild", "moderate", "anaphylaxis"];

export function MedicalInfoForm({ value, onChange, language = "en" }: Props) {
  const lang = language;
  const words = usePatientWords(language);
  const toggle = (key: "allergies" | "medications" | "conditions", item: string) => {
    const list = value[key];
    let next: string[];
    if (item === "None") {
      next = list.includes("None") ? [] : ["None"];
    } else {
      const without = list.filter((x) => x !== "None" && x !== item);
      next = list.includes(item) ? without : [...without, item];
    }
    const patch: Partial<MedicalInfo> = { [key]: next };

    // Cascade: clearing a condition clears its follow-up data
    if (key === "conditions") {
      if (!next.includes("Diabetes")) patch.diabetes_type = null;
      if (!next.includes("Heart failure")) patch.heart_failure_class = null;
    }
    if (key === "medications" && !next.includes("Blood thinners")) {
      patch.blood_thinner_name = null;
    }
    if (key === "allergies") {
      // Drop severity entries for deselected allergies
      const sev: MedicalInfo["allergy_severity"] = {};
      for (const a of next) {
        if (a !== "None" && value.allergy_severity[a]) sev[a] = value.allergy_severity[a];
      }
      patch.allergy_severity = sev;
    }
    onChange({ ...value, ...patch });
  };

  const setSeverity = (allergy: string, sev: "mild" | "moderate" | "anaphylaxis") => {
    onChange({
      ...value,
      allergy_severity: { ...value.allergy_severity, [allergy]: sev },
    });
  };

  const age = value.age ?? 0;
  const showPregnancy = value.sex === "female" && age >= 12 && age <= 55;
  const showGestational = value.pregnant === true;
  const hasDiabetes = value.conditions.includes("Diabetes");
  const hasHeartFailure = value.conditions.includes("Heart failure");
  const onBloodThinner = value.medications.includes("Blood thinners");
  const nonNoneAllergies = value.allergies.filter((a) => a !== "None");

  return (
    <div className="flex flex-col gap-8">
      <div>
        <label className="mb-2.5 block text-[19px] font-medium tracking-editorial" htmlFor="age">
          {t("form_age", lang)}
        </label>
        <input
          id="age"
          type="number"
          inputMode="numeric"
          min={0}
          max={120}
          value={value.age ?? ""}
          onChange={(e) => onChange({ ...value, age: e.target.value ? Number(e.target.value) : null })}
          placeholder={t("form_age_placeholder", lang)}
          className="field field-lg w-full"
        />
      </div>

      <div>
        <div className="mb-2.5 text-[19px] font-medium tracking-editorial">{t("form_sex", lang)}</div>
        <div className="flex flex-wrap gap-2">
          {(["male", "female", "other"] as Sex[]).map((s) => (
            <Chip
              key={s}
              label={t(s === "male" ? "form_male" : s === "female" ? "form_female" : "form_other", lang)}
              selected={value.sex === s}
              onToggle={() =>
                onChange({
                  ...value,
                  sex: s,
                  pregnant: s === "female" ? value.pregnant : null,
                  gestational_weeks: s === "female" ? value.gestational_weeks : null,
                })
              }
            />
          ))}
        </div>
      </div>

      {showPregnancy && (
        <div>
          <div className="mb-2.5 text-[19px] font-medium tracking-editorial">{t("form_pregnant", lang)}</div>
          <div className="flex flex-wrap gap-2">
            <Chip label={t("form_yes", lang)} selected={value.pregnant === true} onToggle={() => onChange({ ...value, pregnant: true })} />
            <Chip
              label={t("form_no", lang)}
              selected={value.pregnant === false}
              onToggle={() => onChange({ ...value, pregnant: false, gestational_weeks: null })}
            />
          </div>
        </div>
      )}

      {showGestational && (
        <div className="well -mt-3 p-4">
          <label className="mb-2.5 block text-[19px] font-medium tracking-editorial" htmlFor="gest">
            {t("form_gestational_label", lang)}
          </label>
          <input
            id="gest"
            type="number"
            inputMode="numeric"
            min={1}
            max={42}
            value={value.gestational_weeks ?? ""}
            onChange={(e) =>
              onChange({ ...value, gestational_weeks: e.target.value ? Number(e.target.value) : null })
            }
            placeholder="24"
            className="field field-lg w-32"
          />
        </div>
      )}

      {/* Allergies, and how bad each one gets */}
      <div>
        <div className="mb-2.5 text-[19px] font-medium tracking-editorial">{t("form_allergies", lang)}</div>
        <div className="flex flex-wrap gap-2">
          {ALLERGY_OPTIONS.map((opt) => (
            <Chip key={opt} label={choice(words, opt)} selected={value.allergies.includes(opt)} onToggle={() => toggle("allergies", opt)} />
          ))}
        </div>
        {nonNoneAllergies.length > 0 && (
          <div className="mt-3 flex flex-col gap-2 well p-4">
            <div className="text-[15px] text-text-muted">{t("form_severity_per_allergy", lang)}</div>
            {nonNoneAllergies.map((a) => (
              <div key={a} className="flex items-center justify-between gap-2 flex-wrap">
                <span className="text-[17px] font-medium">{choice(words, a)}</span>
                <div className="flex flex-wrap gap-1.5">
                  {SEVERITY_ORDER.map((sev) => (
                    <Chip
                      key={sev}
                      label={t(
                        sev === "mild" ? "form_severity_mild"
                          : sev === "moderate" ? "form_severity_moderate"
                          : "form_severity_anaphylaxis",
                        lang,
                      )}
                      selected={value.allergy_severity[a] === sev}
                      onToggle={() => setSeverity(a, sev)}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Medications + blood thinner follow-up */}
      <div>
        <div className="mb-2.5 text-[19px] font-medium tracking-editorial">{t("form_medications", lang)}</div>
        <div className="flex flex-wrap gap-2">
          {MEDICATION_OPTIONS.map((opt) => (
            <Chip
              key={opt}
              label={choice(words, opt)}
              selected={value.medications.includes(opt)}
              onToggle={() => toggle("medications", opt)}
            />
          ))}
        </div>
        {onBloodThinner && (
          <div className="mt-3 well p-4">
            <div className="text-[15px] text-text-muted mb-2">{t("form_blood_thinner_which", lang)}</div>
            <div className="flex flex-wrap gap-2">
              {BLOOD_THINNERS.map((bt) => (
                <Chip
                  key={bt}
                  label={bt === "Other" ? t("form_other", lang) : choice(words, bt)}
                  selected={value.blood_thinner_name === bt}
                  onToggle={() =>
                    onChange({ ...value, blood_thinner_name: value.blood_thinner_name === bt ? null : bt })
                  }
                />
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Conditions + condition-specific follow-ups */}
      <div>
        <div className="mb-2.5 text-[19px] font-medium tracking-editorial">{t("form_conditions", lang)}</div>
        <div className="flex flex-wrap gap-2">
          {CONDITION_OPTIONS.map((opt) => (
            <Chip
              key={opt}
              label={choice(words, opt)}
              selected={value.conditions.includes(opt)}
              onToggle={() => toggle("conditions", opt)}
            />
          ))}
        </div>

        {hasDiabetes && (
          <div className="mt-3 well p-4">
            <div className="text-[15px] text-text-muted mb-2">{t("form_diabetes_type", lang)}</div>
            <div className="flex flex-wrap gap-2">
              {(["type1", "type2", "gestational"] as const).map((dt) => (
                <Chip
                  key={dt}
                  label={t(
                    dt === "type1" ? "form_diabetes_type1"
                      : dt === "type2" ? "form_diabetes_type2"
                      : "form_diabetes_gestational",
                    lang,
                  )}
                  selected={value.diabetes_type === dt}
                  onToggle={() => onChange({ ...value, diabetes_type: value.diabetes_type === dt ? null : dt })}
                />
              ))}
            </div>
          </div>
        )}

        {hasHeartFailure && (
          <div className="mt-3 well p-4">
            <div className="text-[15px] text-text-muted mb-2">{t("form_nyha_class", lang)}</div>
            <div className="flex flex-wrap gap-2">
              {(["I", "II", "III", "IV"] as const).map((c) => (
                <Chip
                  key={c}
                  label={c}
                  selected={value.heart_failure_class === c}
                  onToggle={() =>
                    onChange({ ...value, heart_failure_class: value.heart_failure_class === c ? null : c })
                  }
                />
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Smoking — simple boolean, high clinical signal */}
      <div>
        <div className="mb-2.5 text-[19px] font-medium tracking-editorial">{t("form_smoke", lang)}</div>
        <div className="flex flex-wrap gap-2">
          <Chip label={t("form_yes", lang)} selected={value.smoker === true} onToggle={() => onChange({ ...value, smoker: true })} />
          <Chip
            label={t("form_no", lang)}
            selected={value.smoker === false}
            onToggle={() => onChange({ ...value, smoker: false })}
          />
        </div>
      </div>
    </div>
  );
}
