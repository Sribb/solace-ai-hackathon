import { Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import ClinicianShell from "./components/shell/ClinicianShell";
import * as pages from "./lib/pages";

// Per-hospital routes. Rendered once under the bare `/:hospitalId` prefix
// (legacy, keeps `/demo` working) and once under `/h/:hospitalId` (provisioned
// hospital workspaces). Both bind the same `:hospitalId` param, so every page
// reads its workspace identically via useParams().
function hospitalRoutes(prefix: string) {
  const root = `${prefix}/:hospitalId`;
  return (
    <Route key={root}>
      <Route path={root} element={<pages.PatientIntake.Component />} />
      <Route path={`${root}/auth/verify`} element={<pages.AuthVerify.Component />} />
      <Route path={`${root}/ehr`} element={<pages.ConnectHospital.Component />} />
      <Route path={`${root}/ehr/open`} element={<pages.EHROpen.Component />} />
      <Route path={`${root}/qr`} element={<pages.QRCard.Component />} />
      <Route path={`${root}/schedule`} element={<pages.PatientSchedule.Component />} />
      <Route path={`${root}/result/:patientId`} element={<pages.PatientResult.Component />} />
      {/* Paper, so it stays outside the shell. */}
      <Route path={`${root}/clinician/print/:patientId`} element={<pages.PatientPrintView.Component />} />
      <Route path={`${root}/clinician`} element={<ClinicianShell />}>
        <Route index element={<pages.ClinicianDashboard.Component />} />
        <Route path="workflows" element={<pages.WorkflowsAdmin.Component />} />
        <Route path="scribe" element={<pages.ClinicianScribe.Component />} />
        <Route path="patient/:patientId" element={<pages.PatientDetailPage.Component />} />
        <Route path="patient/:patientId/scribe" element={<pages.ClinicianScribe.Component />} />
        <Route path="letters" element={<pages.ClinicianLetters.Component />} />
        <Route path="inbox" element={<pages.ClinicianInbox.Component />} />
        <Route path="tools" element={<pages.ClinicianTools.Component />} />
        <Route path="ops" element={<pages.ClinicianOps.Component />} />
      </Route>
    </Route>
  );
}

export default function App() {
  return (
    <Suspense fallback={<div className="min-h-[100dvh] bg-bed" />}>
      <Routes>
        <Route path="/" element={<Navigate to="/demo" replace />} />
        <Route path="/clinicians" element={<pages.ClinicianLanding.Component />} />
        {/* Standalone split-screen showcase: patient intake + live clinician dashboard. */}
        <Route path="/showcase" element={<pages.ShowcaseDemo.Component />} />
        <Route path="/voice" element={<pages.VoiceAgent.Component />} />
        <Route path="/ehr/callback" element={<pages.EHRCallback.Component />} />
        {hospitalRoutes("")}
        {hospitalRoutes("/h")}
        <Route path="*" element={<Navigate to="/demo" replace />} />
      </Routes>
    </Suspense>
  );
}
