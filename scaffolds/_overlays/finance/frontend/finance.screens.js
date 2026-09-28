/*
 * The screens the finance library brings to every application that has it. Written by Poiesis,
 * and read-only.
 *
 * The shell loads this when the application's profile names it, and lists what it returns with
 * the platform's own screens. A story can still build a screen of its own from the same
 * description; where one already shows the live board, the library does not add a second.
 *
 *   Finance live    what is happening right now, for the people who answer for it: the figures of
 *                   this moment, the work in flight, what needs attention, what waits for their
 *                   decision, and what people are doing as they do it. It keeps itself up to date.
 */
import fin from "./finance.js";

const LIVE = /blueprints\.live\s*\(|fin\.liveboard\s*\(/;

async function already(pattern) {
  try {
    const registry = (await import("./screens/index.js")).default || [];
    return registry.some((r) => r && r.module && !r.example && pattern.test(String(r.module.render || "")));
  } catch {
    return false;
  }
}

// The people who oversee the function: by the role the library gives them, by what their role or
// their title is called where a brief named its own, or because the board was given to them by
// name (the permission "finance:live"). Reading records ("*:read", which most roles hold) is not
// overseeing them.
const OVERSEE = ["admin", "cfo", "finance_director", "finance_controller", "head_of_department", "procurement_manager", "auditor"];
const SENIOR = /\b(?:(?:cfo|ceo|coo|vp)\b|chief|director|controller|head of|vice president|president|audit)/i;

function oversees(me, can) {
  const person = me || {};
  const granted = (person.permissions || []).some((g) => g === "finance:live" || g === "finance:*");
  return granted || (person.roles || []).some((r) => OVERSEE.includes(r))
    || (person.role_labels || []).some((l) => SENIOR.test(l)) || SENIOR.test(person.title || "") || (person.kind && person.kind !== "user" && can("*"));
}

/** ({ can, me, profile }) -> [{ id, group, module }] for this person. */
export async function screens({ can, me }) {
  const out = [];
  if (oversees(me, can) && can("invoice:read") && !(await already(LIVE))) {
    out.push({
      id: "finance_live",
      group: "Insight",
      module: {
        title: "Finance live",
        subtitle: "What is happening right now: it keeps itself up to date",
        icon: "activity",
        async render(root, ctx) {
          await fin.dashboard(root, ctx, fin.blueprints.live());
        },
      },
    });
  }
  return out;
}
