import { lazy, type ComponentType } from "react";

type Loader = () => Promise<{ default: ComponentType }>;

/** A lazy page that can also be fetched ahead of time, so opening it is instant. */
function page(load: Loader) {
  return { Component: lazy(load), preload: () => void load().catch(() => {}) };
}

export const PatientIntake = page(() => import("../pages/PatientIntake"));
export const PatientResult = page(() => import("../pages/PatientResult"));
export const PatientSchedule = page(() => import("../pages/PatientSchedule"));
export const PatientPrintView = page(() => import("../pages/PatientPrintView"));
export const PatientDetailPage = page(() => import("../pages/PatientDetailPage"));
export const ClinicianDashboard = page(() => import("../pages/ClinicianDashboard"));
export const ClinicianScribe = page(() => import("../pages/ClinicianScribe"));
export const ClinicianLetters = page(() => import("../pages/ClinicianLetters"));
export const ClinicianInbox = page(() => import("../pages/ClinicianInbox"));
export const ClinicianTools = page(() => import("../pages/ClinicianTools"));
export const ClinicianOps = page(() => import("../pages/ClinicianOps"));
export const ClinicianLanding = page(() => import("../pages/ClinicianLanding"));
export const WorkflowsAdmin = page(() => import("../pages/WorkflowsAdmin"));
export const QRCard = page(() => import("../pages/QRCard"));
export const VoiceAgent = page(() => import("../pages/VoiceAgent"));
export const ConnectHospital = page(() => import("../pages/ConnectHospital"));
export const EHROpen = page(() => import("../pages/EHROpen"));
export const EHRCallback = page(() => import("../pages/EHRCallback"));
export const AuthVerify = page(() => import("../pages/AuthVerify"));
export const ShowcaseDemo = page(() => import("../pages/ShowcaseDemo"));
