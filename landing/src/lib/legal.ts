export type Block =
  | { kind: 'p'; html: string }
  | { kind: 'list'; items: string[] }
  | { kind: 'note'; html: string };

export interface Clause {
  id: string;
  title: string;
  blocks: Block[];
}

export const COMPANY = 'Srideepya LLC, doing business as Solace';

/* mysolaceclinic.com can't receive mail yet, so both documents point at the one inbox we
   control. Never use solace.health: it belongs to another healthcare company, and it would
   receive people's privacy questions. */
const EMAIL = 'contacthelp.solace@gmail.com';
export const EMAIL_LINK = `<a href="mailto:${EMAIL}"><strong>${EMAIL}</strong></a>`;
