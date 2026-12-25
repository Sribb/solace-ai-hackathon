"""How Solace gets approved by each record system, and the answers their forms ask for.

Every vendor approves an app once. After that, each hospital or clinic turns it on for itself.
Read from each vendor's own developer pages in December 2026. Where a page doesn't give a cost
or a wait, this says so rather than guessing.

Nothing here applies on anyone's behalf: accounts, terms and signatures are the owner's to do.
"""
from __future__ import annotations

from dataclasses import dataclass

from lib.ehr_connectors import DIAGNOSIS, NOTE, for_vendor
from lib.ehr_vendors import VENDORS

SITE = "https://mysolaceclinic.com"
APP = "https://solace-ai-demo.vercel.app"
UNSAID = "Not published"


@dataclass(frozen=True)
class Approval:
    door: str  # online | email | ask
    link: str
    steps: tuple[str, ...]
    then: str  # what each hospital or clinic does afterwards
    cost: str = UNSAID
    wait: str = UNSAID
    watch: str = ""  # what could stop it
    mail_to: str = ""
    stays: str = "offline_access"  # the renewal permission to register
    no_profile: bool = False


APPROVALS: dict[str, Approval] = {
    "epic": Approval(
        "online", "https://fhir.epic.com/Developer/Apps",
        ("Sign in, or make a free account, and choose Create.",
         "Pick Clinicians or Administrative Users, SMART on FHIR R4, scope version 2 and 64-character IDs.",
         "Add read and search for Patient, AllergyIntolerance, MedicationRequest, Condition and Encounter, read for Practitioner, "
         "and create for DocumentReference (clinical notes) and Condition.",
         "Paste the addresses and answers below. Save it, then mark it ready for production."),
        "Its Epic team adds Solace's client ID and turns it on.",
        cost="Free", wait="The test ID comes right away",
        watch="Epic asks every app for a public policy on how it uses patient data.", stays="",
    ),
    "oracle": Approval(
        "online", "https://code-console.cerner.com",
        ("Make a CernerCare account, sign in to the code Console and register a new app.",
         "Choose Provider, Confidential, and SMART version 1. The version can't be changed later.",
         "Paste the addresses, answers and permissions below."),
        "It sends Oracle Health a service request to add Solace's client ID.",
        cost="Free to connect. Oracle's paid review and marketplace listing are optional.", wait="The test system works right away",
        stays="online_access",
    ),
    "altera": Approval(
        "online", "https://developer.adp.ahcentral.com/",
        ("Sign up and accept the user agreement.",
         "On My FHIR Applications, choose +. Pick Provider, Web App and Confidential Client.",
         "Paste the addresses, answers and permissions below. Leave the permissions on version 1.",
         "Test it on their test system, then choose Request Production Access."),
        "It licenses Solace in Altera's License Management Portal.",
        wait="The test ID and secret come right away",
    ),
    "veradigm": Approval(
        "online", "https://developer.veradigm.com/",
        ("Sign up. Veradigm checks the account, then emails test details.",
         "In My Apps, choose Create App. Pick Provider. For Purpose of Use, read their list and pick the one for treating patients. It can't be changed after approval.",
         "Paste the addresses, answers and permissions below. Use version 2 for all of them.",
         "Test it, then choose Request Production Access."),
        "It licenses Solace in Veradigm's License Management Portal.",
        watch="Its agreement asks for proof of cyber insurance within 30 days, a written security program and yearly "
        "evidence. Certifying an app costs $3,000, but apps that only use the certified patient-data API don't need it.",
    ),
    "practicefusion": Approval(
        "online", "https://pfpds.practicefusion.com/s/Registration",
        ("Register and accept the terms.", "Add an app and pick Provider.", "Paste the addresses, answers and permissions below."),
        "Its clinicians sign in and allow Solace.",
        watch="Its test system has no clinician apps, so the first real sign-in is at a real practice.",
    ),
    "greenway": Approval(
        "online", "https://devplatform.greenwayhealth.com/developer/registration",
        ("Register and accept the terms. A PIN comes by email.", "Choose Add App. Pick Provider, Intergy and Prime Suite.",
         "In Technical Details pick Standalone Web, Confidential, Secret, Online and Patient Population. Tick the records listed below.",
         "Fill in General Information and choose Register.", "Turn on Production, paste both addresses, and choose Submit for Review."),
        "Its clinicians sign in and allow Solace.",
        cost="No fees right now", stays="online_access",
        watch="There is no test system. Once approved, Greenway lists Solace in its public App Gallery.",
    ),
    "modmed": Approval(
        "online", "https://portal.api.modmed.com/docs/register-to-become-a-modmed-certified-fhir-api-vendor",
        ("Ask ModMed for a vendor login. Register Now opens a sign-in page with no way to join.",
         "Pick Provider app and Confidential.", "Paste the addresses, answers and permissions below."),
        "A clinician signs in once from Solace. ModMed then adds a Solace link inside the chart.",
        watch="There is no test system.", stays="online_access",
    ),
    "ecw": Approval(
        "online", "https://fhir.eclinicalworks.com/ecwopendev/global/signup",
        ("Sign up and register a new app.", "Pick Provider, Standalone Launch, Confidential and Symmetric.",
         "Paste the addresses, answers and permissions below.",
         "Test it on their test practice, then choose Publish to Production."),
        "It turns Solace on for its practice.", wait="The test ID and secret come right away",
        watch="Adding notes needs a separate contract, so Solace asks only to read.",
    ),
    "athena": Approval(
        "online", "https://developer.api.athena.io/ams-portal/",
        ("Make a developer account and add a new app.", "Pick the kind where a person signs in (authorization code).",
         "Paste the addresses, answers and permissions below. Start with the Preview system."),
        "It allows Solace for its practice.",
        watch="athenahealth's guide asks for a Platform Services contract before an app goes live. Check what the portal says for read-only apps.",
        stays="",
    ),
    "trubridge": Approval(
        "email", "https://fhir-developer.plt.trubridge.com/",
        ("Read its terms. Whoever sends the email must be 18 or older and allowed to sign for the business.", "Send the email below."),
        "The hospital approves Solace in writing. TruBridge then turns it on there.",
        cost="Free to test. TruBridge may charge the hospital.", mail_to="interoperability@trubridge.com", stays="online_access",
    ),
    "canvas": Approval(
        "email", "https://docs.canvasmedical.com/api/developer-access/",
        ("Send the email below from an address at your own website.", "Canvas checks the business, then agrees terms with you."),
        "A clinic can also add Solace itself without waiting, under Auth Applications in its own Canvas.",
        cost="Free", wait="Up to 10 business days to review, then up to 5 to turn on",
        watch="Canvas checks for a registered business name and number, an email at your own domain, and published privacy and terms pages.",
        mail_to="developer-access@canvasmedical.com",
    ),
    "curemd": Approval(
        "email", "https://www.curemd.com/developer/fhir-apis.pdf",
        ("Send the email below. It answers everything on CureMD's list.",), "Its clinicians sign in and allow Solace.",
        mail_to="support@curemd.com", no_profile=True,
    ),
    "nextgen": Approval(
        "email", "https://www.nextgen.com/api",
        ("Send the email below. It answers everything in NextGen Office's guide.",), "Its clinicians open Solace from inside a chart.",
        mail_to="nextgen-office-api@nextgen.com", stays="",
    ),
    "drchrono": Approval(
        "email", "https://drchrono-fhirpresentation.everhealthsoftware.com/drchrono/basepractice/r4/Home/ApiDocumentation",
        ("Send the email below. Only DrChrono's own staff can add an app.",), "Its clinicians sign in and allow Solace.",
        mail_to="support@drchrono.com",
    ),
    "qualifacts": Approval(
        "email", "https://documentation.qualifacts.com/_downloads/Qualifacts_FHIR_API_Registration.pdf",
        ("Fill in and sign its one-page form. The answers are below.", "Email it. Use the CareLogic address instead for a CareLogic clinic: "
         "CarelogicFHIRAppReg@qualifacts.com."),
        "Its clinicians sign in and allow Solace.",
        watch="Credible clinics also need a signed privacy agreement (a BAA).", mail_to="CredibleFHIRAppReg@qualifacts.com",
    ),
    "meditech": Approval(
        "ask", "https://info.meditech.com/welcome-to-meditech-greenfield-rfi",
        ("Fill in the request form and accept the agreement they email.", "Send them a Google account and the redirect address below.",
         "They set up a short call and give you the test ID and secret."),
        "It registers Solace itself. MEDITECH has no shared ID across hospitals.",
        watch="In December 2026 its test system was down for maintenance.", stays="online_access",
    ),
    "pointclickcare": Approval(
        "ask", "https://marketplace.pointclickcare.com/s/data-access-and-partnership-inquiries",
        ("Fill in the form and choose USCDI Connector.", "Once they approve the account, add a Development app with the answers below.",
         "Test it, then ask for production."),
        "It allows Solace for each building.",
        cost="$65 a month for each building, paid by the care home", wait="Two weeks or more", stays="",
    ),
    "medhost": Approval(
        "ask", "https://www.medhost.com/contact/",
        ("Don't use its public developer sign-up. Those terms only allow apps that patients use.",
         "Send the message below, or have a MEDHOST hospital send it for you."),
        "It asks MEDHOST to allow Solace.",
        watch="MEDHOST hasn't published a route for clinician apps, so this one could be refused.", no_profile=True,
    ),
}


def _adds(vendor_id: str) -> str:
    saves = for_vendor(vendor_id).saves
    return " and ".join(word for kind, word in ((NOTE, "notes"), (DIAGNOSIS, "diagnoses")) if kind in saves)


def permissions(vendor_id: str) -> str:
    """Everything Solace may ask this system for, from its own page or from inside a chart."""
    a, how = APPROVALS[vendor_id], for_vendor(vendor_id)
    read, add = ("read", "write") if how.spelling == "v1" else ("rs", "c")
    kinds = ("Patient", "AllergyIntolerance", "MedicationRequest", "Condition", "Encounter", "Practitioner")
    basics = ["openid", "fhirUser", *([] if a.no_profile or how.no_profile else ["profile"]), "launch", *how.also, *how.also_in_chart, *([a.stays] if a.stays else [])]
    return " ".join(basics + [f"user/{k}.{read}" for k in kinds] + [f"user/{k}.{add}" for k in how.saves])


def answers(vendor_id: str) -> list[dict[str, str]]:
    adds = _adds(vendor_id)
    back = (f" When the clinician presses Save, the {adds} they approved go into the chart." if adds
            else " It doesn't change anything in the record.")
    rows = [
        ("App name", "Solace"),
        ("One line", "Solace shows clinicians a patient's record beside what the patient said at check-in."),
        ("What it does", "Patients answer check-in questions on a phone. A nurse or doctor signs in to Solace with their own record system "
                         "login, finds the patient, and sees their allergies, medicines, conditions and past visits next to today's answers. "
                         f"Solace helps them write the visit note.{back}"),
        ("Who uses it", "Clinicians: nurses, doctors and other care staff. Patients never sign in to the record system through Solace."),
        ("How patient data is used", "Solace reads only what the signed-in clinician can already see, and only while they are signed in. "
                                     "Records are shown on screen and are not copied into Solace's database. It keeps the link between the two charts, "
                                     "and anything the clinician chooses to add to the visit. If they ask the chart assistant a question, the relevant "
                                     "medical facts go to an AI service without the patient's name or birth date. Data is never sold, used for ads, "
                                     "or used to train AI."),
        ("Kind of app", "Web app. Confidential client. Authorization code with PKCE. Opens on its own or from inside a chart."),
        ("Permissions", permissions(vendor_id)),
        ("Website", SITE), ("Privacy policy", f"{SITE}/privacy"), ("Terms", f"{SITE}/terms"), ("Icon", f"{APP}/favicon-512.png"),
    ]
    return [{"name": name, "value": value} for name, value in rows]


# What only the owner knows. Left in brackets, so an unfinished email looks unfinished.
_WHO = "[your full name]\n[your role]\n[registered business name]\n[your email]\n[your phone]"
_ASKS_ALSO = {
    "canvas": "Registered business name: [business name]\nBusiness registration number: [number]\nTechnical contact: [name and email]\n",
    "curemd": "Application type: Provider facing\nOperating system: Web\nAudience: Provider\nUse: Provider Care Coordination\nClient type: Confidential\n"
              "HIPAA: Solace would work as the clinic's business associate. It has not handled real patient records yet, and its written risk "
              "analysis is still being finished.\nAttestation: Solace keeps its client secret on its server. It is never sent to a browser.\n",
    "drchrono": f"Logout address: {APP}/clinicians\n",
}


def letter(vendor_id: str, redirect: str) -> str:
    """The whole application as one message. {launch} is filled in by the screen."""
    label = VENDORS[vendor_id].label
    facts = "\n".join(f"{row['name']}: {row['value']}" for row in answers(vendor_id))
    return (f"Subject: Register Solace as a clinician app\n\nHello,\n\nI'd like to register an app called Solace so that clinicians can sign in to it "
            f"with their {label} login. The details are below. Please tell me if you need anything else, and what the next step is.\n\n"
            f"{facts}\nRedirect address: {redirect}\nLaunch address: {{launch}}\n{_ASKS_ALSO.get(vendor_id, '')}\nThank you,\n{_WHO}\n")


def to_public_dict(vendor_id: str, redirect: str) -> dict:
    a = APPROVALS[vendor_id]
    return {
        "door": a.door, "link": a.link, "steps": list(a.steps), "then": a.then, "cost": a.cost, "wait": a.wait, "watch": a.watch,
        "answers": answers(vendor_id), "mail_to": a.mail_to,
        "letter": letter(vendor_id, redirect) if a.mail_to or vendor_id == "medhost" else "",
    }
