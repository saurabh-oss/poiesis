import { palette, role } from "./spectrum-tokens";
/**
 * The cast. Each agent has a colour of its own so that, across the rail, the
 * activity feed and the stage panels, you can tell who is speaking at a glance.
 * Colours are Spectrum 2 palette hues at the step (900) that holds white
 * initials; the semantic colours (positive, notice, negative) stay reserved for
 * status and are not reused as identities.
 */
export type AgentInfo = {
  key: string;
  name: string;
  role: string;
  initials: string;
  color: string;
};

export const AGENTS: Record<string, AgentInfo> = {
  intake: { key: "intake", name: "Intake", role: "Splits everything you gave it into cited fragments", initials: "In", color: palette.cyan[900] },
  analyst: { key: "analyst", name: "Analyst", role: "Argues with the brief and asks what it leaves open", initials: "An", color: palette.indigo[900] },
  product_owner: { key: "product_owner", name: "Product Owner", role: "Writes the vision and the backlog, every claim cited", initials: "PO", color: palette.purple[900] },
  architect: { key: "architect", name: "Architect", role: "Designs against what your portfolio already has", initials: "Ar", color: palette.fuchsia[900] },
  planner: { key: "planner", name: "Planner", role: "Cuts the slice that gets built now", initials: "Pl", color: palette.seafoam[900] },
  scaffold: { key: "scaffold", name: "Scaffold", role: "Lays down a working app before any feature code", initials: "Sc", color: palette.celery[900] },
  developer: { key: "developer", name: "Developer", role: "Implements each story inside the scaffold", initials: "De", color: role.accent },
  tester: { key: "tester", name: "Tester", role: "Writes its own tests and assumes the code is wrong", initials: "Te", color: palette.magenta[900] },
  reviewer: { key: "reviewer", name: "Reviewer", role: "Scores the increment; the verdict is arithmetic", initials: "Re", color: palette.turquoise[1000] },
  release: { key: "release", name: "Release Manager", role: "Starts the app and writes notes you can read", initials: "RM", color: role.positive },
  governance: { key: "governance", name: "Governance", role: "Holds the points where you decide", initials: "Go", color: palette.yellow[900] },
  system: { key: "system", name: "Poiesis", role: "The platform itself", initials: "Po", color: role["text-muted"] },
};

export function agent(key: string): AgentInfo {
  return (
    AGENTS[key] ?? {
      key,
      name: key.replace(/_/g, " "),
      role: "",
      initials: key.slice(0, 2),
      color: role["text-muted"],
    }
  );
}

/** The eight agents a stakeholder meets, in the order they appear. */
export const CAST = [
  "analyst", "product_owner", "architect", "planner",
  "developer", "tester", "reviewer", "release",
];

/** Agents that narrate rather than work; they never count as "who is working". */
export const QUIET_AGENTS = new Set(["governance", "system"]);
