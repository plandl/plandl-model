// A long-running PlanDL judge. Reads one JSON request per line on stdin and writes one JSON reply per line on stdout.
// It calls the published @plandl/core package, the same code `plandl check` runs, without starting Node for each plan.
//
//   {"op":"check","source":"..."}                          errors and warnings, by code, with their lines
//   {"op":"model","source":"..."}                          the same, and the plan's resolved geometry
//   {"op":"pick","base":"...","options":["...",...]}       the first option that can be added without new problems
//   {"op":"svg","source":"...","options":{}}               PlanDL's own drawing
import { createInterface } from "node:readline";
import { resolveSource, summarizePlan } from "@plandl/core";
import { doorLeafGeometry } from "@plandl/core/internal"; // not a stable API: the version is pinned exactly
import { renderSvg } from "@plandl/svg";

// What an unfinished plan is expected to lack. `pick` ignores these; a finished plan is held to every warning.
const UNFINISHED = new Set(["MISSING_FIXTURE", "NO_WINDOW", "NO_ENTRANCE", "UNREACHABLE_ROOM", "ACCESS_THROUGH_ROOM"]);

function resolve(source) {
  const { plan } = resolveSource(source);
  const list = plan.diagnostics.map((d) => ({
    code: d.code, severity: d.severity, line: d.location?.line ?? null, message: d.message
  }));
  return { plan, errors: list.filter((d) => d.severity === "error"), warnings: list.filter((d) => d.severity === "warning") };
}

function problems(source) {
  const { errors, warnings } = resolve(source);
  return { errors: errors.length, warnings: warnings.filter((w) => !UNFINISHED.has(w.code)).length };
}

// A hinged door's leaf as points: its hinge on the wall face it opens from, and where its edge is when closed and open.
function leaf(opening) {
  if (opening.type !== "DOOR" || !opening.hinge || opening.slide || opening.overhead) return null;
  const { hinge, closed, open } = doorLeafGeometry(opening); // closed and open are unit vectors
  const face = opening.swing === "OUTWARD" ? opening.faces.outside : opening.faces.inside;
  const at = { x: hinge.x + open.x * face, y: hinge.y + open.y * face };
  const reach = (way) => ({ x: at.x + way.x * opening.width, y: at.y + way.y * opening.width });
  return { hinge: at, closed: reach(closed), open: reach(open) };
}

const spaces = (list) => list.map((r) => ({
  name: r.name, label: r.label ?? null, type: r.roomType ?? null, kind: r.type, storey: r.storey ?? null,
  compound: r.compound, bounds: r.bounds, area: r.area, inner: r.innerDimensions ?? null, half: r.half ?? null
}));

function model(plan) {
  return {
    grid: plan.grid && { x: plan.grid.x, y: plan.grid.y, outer: plan.grid.outerDimensions, bounds: plan.grid.outerBounds ?? null },
    rooms: spaces(plan.rooms),
    terraces: spaces(plan.terraces),
    stairs: spaces(plan.stairs),
    walls: plan.walls.map((w) => ({
      start: w.start, end: w.end, type: w.type, thickness: w.thickness, inside: w.inside, outside: w.outside,
      interiorSide: w.interiorSide ?? null, storey: w.storey ?? null
    })),
    // An inner door is listed again from its other room, marked inferred: keep the one that was written.
    openings: plan.openings.filter((o) => !o.inferred).map((o) => ({
      type: o.type, room: o.room, side: o.side, width: o.width, start: o.start, end: o.end, storey: o.storey ?? null,
      hinge: o.hinge ?? null, swing: o.swing ?? null, leaves: o.leaves ?? 1, slide: o.slide ?? null,
      leaf: leaf(o), thickness: o.wallThickness, faces: o.faces
    })),
    connections: plan.connections.map((c) => ({ type: c.type, rooms: c.rooms, into: c.swingsInto ?? null })),
    furniture: plan.furniture.map((f) => ({
      type: f.type, room: f.room, side: f.side, offset: f.offset, width: f.width, depth: f.depth,
      footprint: f.footprint, nightstands: f.nightstands ?? [], chairs: f.chairs ?? [], storey: f.storey ?? null
    })),
    netArea: summarizePlan(plan).netArea
  };
}

const operations = {
  check({ source }) {
    const { errors, warnings } = resolve(source);
    return { errors, warnings };
  },
  model({ source }) {
    const { plan, errors, warnings } = resolve(source);
    return { errors, warnings, model: errors.length ? null : model(plan) };
  },
  pick({ base, options }) {
    const before = problems(base);
    for (let index = 0; index < options.length; index++) {
      const after = problems(`${base}\n${options[index]}`);
      if (after.errors <= before.errors && after.warnings <= before.warnings) return { index };
    }
    return { index: -1 };
  },
  svg({ source, options }) {
    const { plan, errors } = resolve(source);
    return errors.length ? { errors, svg: null } : { svg: renderSvg(plan, options ?? {}) };
  }
};

for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  if (!line.trim()) continue;
  let reply;
  try {
    const request = JSON.parse(line);
    const run = Object.hasOwn(operations, request.op) ? operations[request.op] : null;
    reply = run ? run(request) : { failure: `unknown op ${request.op}` };
  } catch (error) {
    // Text a model wrote can break the resolver in ways a person's plan does not: that plan fails, the judge goes on.
    reply = { failure: String(error?.message ?? error) };
  }
  process.stdout.write(`${JSON.stringify(reply)}\n`);
}
