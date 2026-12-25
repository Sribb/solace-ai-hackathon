import { CONSENT_VERSION } from "../../../lib/intake-form";
import { t, type LangCode } from "../../../lib/i18n";
import { PublicDemoNotice } from "../PublicDemoNotice";

// Who receives what a patient gives us. A clinic's server refuses to start with any other
// AI service. The demo has no AI, only the browser maker's speech tool.
const CLINIC_SERVICES = "Amazon Web Services";
const DEMO_SERVICES = "Google, Apple, Microsoft";

type Props = {
  language: LangCode;
  publicDemo: boolean;
  name: string;
  onName: (name: string) => void;
  consent: boolean;
  onConsent: (consent: boolean) => void;
  onChangeLanguage: () => void;
};

export function WelcomeStep({ language, publicDemo, name, onName, consent, onConsent, onChangeLanguage }: Props) {
  return (
    <>
      <div>
        <h1 className="text-[34px] font-medium leading-[1.08] sm:text-[42px]">{t("welcome_title", language)}</h1>
        <p className="mt-2.5 text-[17px] leading-relaxed text-text-muted">{t("welcome_subtitle", language)}</p>
      </div>
      {publicDemo && <PublicDemoNotice language={language} />}
      <div>
        <label className="label mb-1.5 block" htmlFor="name">
          {t("first_name_label", language)}
        </label>
        <input
          id="name"
          type="text"
          autoComplete="given-name"
          autoFocus
          value={name}
          onChange={(e) => onName(e.target.value)}
          placeholder={t("first_name_placeholder", language)}
          className="field field-lg w-full"
        />
      </div>

      <button type="button" onClick={onChangeLanguage} className="self-start text-[15px] font-medium text-primary underline underline-offset-4">
        {t("language_gate_title", language)}
      </button>

      <div className="panel p-4">
        <label className="flex cursor-pointer items-start gap-3">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => onConsent(e.target.checked)}
            className="mt-0.5 h-5 w-5 shrink-0 accent-primary"
          />
          <div className="flex-1 text-[15px] leading-relaxed">
            <span className="font-semibold">{t("consent_lead", language)}</span> {t("consent_body", language).replace("{services}", publicDemo ? DEMO_SERVICES : CLINIC_SERVICES)}
            <div className="mt-1.5 text-[13px] text-text-muted">
              {t("consent_decline", language)} (v{CONSENT_VERSION})
            </div>
          </div>
        </label>
      </div>
    </>
  );
}
