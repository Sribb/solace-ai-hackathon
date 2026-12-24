import { useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { Logo } from "../components/ui/Logo";
import { getRuntimeConfig } from "../lib/runtime-config";

/**
 * Standalone QR-code page for the demo. Shows a large, high-contrast code
 * pointing at the patient-intake URL for the given hospital. Intended to be
 * displayed on a laptop / kiosk so judges can scan from their phones.
 *
 * Uses the public address from config.json, so a staff-only copy of the site
 * still hands patients the public one.
 */

export default function QRCard() {
  const { hospitalId = "demo" } = useParams();
  const intakeUrl = `${getRuntimeConfig().publicUrl || window.location.origin}/${hospitalId}`;

  return (
    <div
      className="aurora flex min-h-[100dvh] flex-col px-6 sm:px-12"
      style={{
        paddingTop: "calc(2rem + env(safe-area-inset-top, 0px))",
        paddingBottom: "calc(2rem + env(safe-area-inset-bottom, 0px))",
      }}
    >
      <Logo size={24} />
      <main className="mx-auto grid w-full max-w-6xl flex-1 items-center gap-10 py-8 lg:grid-cols-2 lg:gap-20">
        <div>
          <h1 className="text-[52px] font-normal leading-none sm:text-[72px] lg:text-[88px]">Scan to check in</h1>
          <p className="mt-6 max-w-md text-xl leading-relaxed text-white/85 sm:text-2xl">
            Point your phone's camera at the code. There's nothing to install and no account to make.
          </p>
        </div>
        <div
          className="mx-auto w-full max-w-[480px] rounded-[32px] bg-white p-8 shadow-lifted sm:p-10"
          role="img"
          aria-label={`QR code linking to the patient check-in page at ${intakeUrl}`}
        >
          <QRCodeSVG value={intakeUrl} size={420} level="H" bgColor="#FFFFFF" fgColor="#0D211B" className="h-auto w-full" />
        </div>
      </main>
      <p className="break-all text-[15px] text-white/80">Or type this in: {intakeUrl}</p>
    </div>
  );
}
