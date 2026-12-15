"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const API = require("../console/trace.js");
const sample = require("../console/sample.js");

const fixture = () => sample.jsonl.trim().split("\n").map(line => JSON.parse(line));
const jsonl = events => events.map(event => JSON.stringify(event)).join("\n") + "\n";
const parse = events => API.parseTrace(jsonl(events));
const fails = (mutate, code) => {
  const events = fixture(); mutate(events);
  assert.throws(() => parse(events), error => error instanceof API.TraceError && (!code || error.code === code));
};
const id = n => "00000000-0000-4000-8000-" + n.toString(16).padStart(12, "0");

test("actual fixture is identical to canonical M0 JSONL; no manufactured sample", () => {
  const source = fs.readFileSync(path.join(__dirname, "../examples/warehouse-baseline/events.jsonl"), "utf8");
  assert.equal(sample.jsonl, source);
  assert.equal(sample.origin, "examples/warehouse-baseline/events.jsonl");
  const trace = API.parseTrace(sample.jsonl);
  assert.equal(trace.events.length, 14); assert.equal(trace.complete, true);
  assert.equal(trace.provenance, "actual"); assert.equal(trace.controllerKind, "scripted");
  assert.equal(trace.environmentId, "warehouse");
  assert.equal(trace.events.filter(event => event.type === "action.started").length, 2);
  assert.equal(trace.events.filter(event => event.type === "check.passed").length, 3);
});

test("actual Ollama plans link to the observed change, the executed command and checks", () => {
  const root = path.join(__dirname, "../examples/warehouse-ollama");
  for (const seed of [67, 68, 69]) {
    const source = fs.readFileSync(path.join(root, "llm-" + seed, "events.jsonl"), "utf8");
    const trace = API.parseTrace(source);
    assert.equal(trace.provenance, "actual");
    assert.equal(trace.controllerKind, "llm");
    const revision = trace.events.findIndex(e => e.type === "plan.revised");
    const last = trace.events.length - 1;
    const context = API.inspectionContext(trace, revision, last);
    assert.equal(context.observation.payload.observation.data.cells.A, "foreign-cargo-1");
    assert.equal(context.command.payload.action.arguments.cell_id, "B");
    assert.equal(context.result.payload.result.status, "succeeded");
    assert.equal(context.checks.length, 3);
    assert.equal(API.inspectionContext(trace, revision, revision).command, null);
    assert.equal(API.stateAt(trace, last - 1).summary, null);
    assert.equal(API.stateAt(trace, last).summary.model_calls, 2);
    assert.equal(API.stateAt(trace, last).summary.cost, null);
  }
});

test("reported plan status stays active even after successful execution", () => {
  const trace = API.parseTrace(sample.jsonl), state = API.stateAt(trace, 13);
  assert.equal(state.summary.outcome, "success");
  assert.deepEqual(state.latestPlan.payload.plan.map(step => step.status), ["succeeded", "cancelled", "active"]);
  assert.equal(state.revisions, 1); assert.equal(state.checksPassed, 3);
  assert.equal(state.summary.tokens, null); assert.equal(state.summary.cost, null);
  assert.equal(state.summary.model_calls, 0);
  assert.throws(() => { state.latestPlan.payload.plan[2].status = "succeeded"; }, TypeError);
});

test("prefix replay hides future commands, responses, checks and summary", () => {
  const trace = API.parseTrace(sample.jsonl);
  const started = API.stateAt(trace, 0);
  assert.equal(started.latestPlan, null); assert.equal(started.summary, null); assert.equal(started.checks.length, 0);
  const before = API.inspectionContext(trace, 3, 3);
  assert.equal(before.selected.type, "action.started"); assert.equal(before.result, null);
  assert.equal(before.observation.sequence, 2); assert.equal(before.plan.sequence, 3);
  const after = API.inspectionContext(trace, 3, 4);
  assert.equal(after.result.sequence, 5);
  assert.equal(API.inspectionContext(trace, 13, 3).selected.sequence, 4);
  assert.equal(API.stateAt(trace, 12).summary, null);
  assert.deepEqual(API.stateAt(trace, 2).latestPlan.payload.plan.map(step => step.status), ["active", "planned"]);
});

test("inspection relates action, result and evaluator through explicit event links", () => {
  const trace = API.parseTrace(sample.jsonl);
  const context = API.inspectionContext(trace, 7, 13);
  assert.equal(context.command.sequence, 8); assert.equal(context.result.sequence, 9);
  assert.equal(context.plan.sequence, 7); assert.equal(context.observation.sequence, 6);
  assert.deepEqual(context.checks.map(event => event.sequence), [11, 12, 13]);
  assert.equal(trace.resultFor(trace.events[7].event_id, 7), null);
  assert.equal(trace.resultFor(trace.events[7].event_id, 8).sequence, 9);
  assert.equal(trace.indexOfId(trace.events[7].event_id.toUpperCase()), 7);
});

test("replay is finite, clamped, pausable and stops at the last event", () => {
  const player = new API.ReplayCursor(3);
  assert.equal(player.index, 2); assert.equal(player.playing, false);
  assert.equal(player.play(), 0); assert.equal(player.playing, true);
  assert.equal(player.tick(), true); assert.equal(player.index, 1);
  assert.equal(player.tick(), false); assert.equal(player.index, 2); assert.equal(player.playing, false);
  player.tick(); assert.equal(player.index, 2);
  player.seek(-8); assert.equal(player.index, 0);
  player.step(99); assert.equal(player.index, 2);
  player.play(); player.pause(); player.tick(); assert.equal(player.index, 0);
  player.seek(NaN); assert.equal(player.index, 0);
  const only = new API.ReplayCursor(1); only.play(); only.tick();
  assert.equal(only.index, 0); assert.equal(only.playing, false);
  assert.throws(() => new API.ReplayCursor(0), API.TraceError);
});

test("bad JSON, duplicate decoded keys, unsupported schema and types are rejected", () => {
  assert.throws(() => API.parseTrace("{"), error => error.code === "json");
  const duplicate = jsonl(fixture()).replace('"schema_version":"1.0"', '"schema_version":"1.0","schema\\u005fversion":"1.0"');
  assert.throws(() => API.parseTrace(duplicate), error => error.code === "duplicate_key");
  fails(events => { events[1].schema_version = "2.0"; }, "version");
  fails(events => { events[1].type = "agent.secret_thought"; }, "event_type");
  fails(events => { events[1].payload = []; }, "shape");
  fails(events => { events[1].unexpected_envelope = true; }, "shape");
  fails(events => { events[1].payload.observation.revision = true; }, "shape");
});

test("sequence, UUID, run, provenance and source inconsistencies are rejected", () => {
  fails(events => { events[2].sequence = 7; }, "sequence");
  fails(events => { events[1].event_id = events[0].event_id.toUpperCase(); }, "duplicate_event");
  fails(events => { events[1].event_id = "bad-id"; }, "uuid");
  fails(events => { events[1].run_id = id(111); }, "run");
  fails(events => { events[1].source.environment_id = "unimplemented-adapter"; }, "source");
  fails(events => { events[1].provenance = "synthetic"; }, "source");
  fails(events => { events[1].source.controller_kind = "llm"; }, "source");
});

test("parents, actor ownership, result identity and terminal multiplicity are validated", () => {
  fails(events => { events[1].parent_event_id = events[2].event_id; }, "parent");
  fails(events => { events[1].parent_event_id = id(99); }, "parent");
  fails(events => { events[2].actor_id = "other-actor"; }, "actor");
  fails(events => { events[4].payload.result.action_id = id(90); }, "action_id");
  fails(events => { events[6].payload.previous_plan_event_id = events[0].event_id; }, "reference");
  const events = fixture().slice(0, 5), repeated = JSON.parse(JSON.stringify(events[4]));
  repeated.event_id = id(88); repeated.sequence = 6; events.push(repeated);
  assert.throws(() => parse(events), error => error.code === "result");
});

test("a recorded stale-revision rejection remains a valid viewable trace", () => {
  const events = fixture().slice(0, 5);
  events[3].payload.action.expected_revision = 99;
  events[4].type = "action.failed";
  Object.assign(events[4].payload.result, { admission: "rejected", status: "rejected", code: "stale_revision" });
  const trace = parse(events);
  assert.equal(trace.complete, false);
  assert.equal(API.inspectionContext(trace, 3, 4).result.payload.result.status, "rejected");
  assert.equal(trace.events[3].payload.action.expected_revision, 99);
});

test("result and evaluator contradictions cannot masquerade as success", () => {
  fails(events => { events[4].payload.result.status = "failed"; }, "result");
  fails(events => { events[4].payload.result.admission = "rejected"; }, "result");
  fails(events => { events[10].payload.passed = false; }, "check");
  fails(events => { events[11].payload.check_id = events[10].payload.check_id; }, "check");
  fails(events => { events[10].type = "check.failed"; events[10].payload.passed = false; }, "outcome");
  fails(events => { events[13].payload.actions_succeeded = 3; }, "outcome");
});

test("byte, line, count, depth, node and plan limits bound import work", () => {
  for (const override of [{ maxBytes: 100 }, { maxLineBytes: 100 }, { maxEvents: 2 }, { maxDepth: 3 }, { maxNodes: 1 }, { maxPlanSteps: 1 }])
    assert.throws(() => API.parseTrace(sample.jsonl, override), error => error.code === "limit");
  assert.throws(() => API.parseTrace(sample.jsonl, { maxBytes: API.LIMITS.maxBytes + 1 }), API.TraceError);
  const events = fixture(); let nested = {}; const root = nested;
  for (let i = 0; i < 30; i += 1) { nested.next = {}; nested = nested.next; }
  events[0].payload.extra = root;
  assert.throws(() => parse(events), error => error.code === "limit");
  assert.equal(API.utf8Bytes("я😀"), 6);
});

test("nonfinite numeric literals and invalid numeric metrics are rejected", () => {
  const raw = jsonl(fixture()).replace('"duration_seconds":0.0016941519997999421', '"duration_seconds":1e309');
  assert.notEqual(raw, jsonl(fixture()));
  assert.throws(() => API.parseTrace(raw), error => error.code === "finite");
  for (const [field, value] of [["tokens", -1], ["cost", -0.5], ["model_calls", 1.2], ["actions_attempted", true], ["duration_seconds", null]])
    fails(events => { events[13].payload[field] = value; }, "shape");
});

test("partial logs and synthetic examples stay explicit; null usage is not zero", () => {
  const events = fixture().slice(0, 8);
  events.forEach(event => { event.provenance = "synthetic"; });
  const trace = parse(events), state = API.stateAt(trace, 7);
  assert.equal(trace.complete, false); assert.equal(trace.provenance, "synthetic");
  assert.equal(trace.warnings.length, 2); assert.equal(state.summary, null);
  assert.equal(API.parseTrace("\ufeff" + sample.jsonl).events.length, 14);
  assert.throws(() => API.parseTrace(" \n"), error => error.code === "empty");
  fails(events => { events.push({ ...events[1], event_id: id(80), sequence: 15 }); }, "finish");
});

test("sequence is authoritative when wall clock goes backwards; invalid dates fail", () => {
  const events = fixture(); events[5].timestamp = "2026-12-15T10:00:00Z";
  assert.equal(parse(events).events[5].sequence, 6);
  fails(events => { events[2].timestamp = "2026-02-30T12:00:00Z"; }, "timestamp");
  fails(events => { events[2].timestamp = "2026-12-15T12:00:00"; }, "timestamp");
});

test("evidence permits backward event links and passive relative names only", () => {
  const events = fixture();
  events[10].payload.evidence_refs = ["event:" + events[9].event_id, "artifacts/state.json"];
  const trace = parse(events);
  assert.equal(API.evidenceKind(trace.events[10].payload.evidence_refs[0]), "event");
  assert.equal(API.evidenceKind("artifacts/state.json"), "file");
  for (const ref of ["https://example.test/a", "javascript:alert(1)", "file:///x", "/tmp/x", "../x", "a/../x", "C:\\x", "a//b", "event:" + events[13].event_id])
    fails(data => { data[10].payload.evidence_refs = [ref]; }, "evidence");
});

test("untrusted text is data; optional LLM metadata and unavailable usage survive import", () => {
  const events = fixture();
  for (const event of events) event.source.controller_kind = "llm";
  events[0].payload.controller = { provider: "openai_compatible", model: "test-model", response_format: "json_object" };
  events[0].payload.future_metadata = { note: "<img src=x onerror=alert(1)>" };
  events[2].payload.reason = "<script>alert(1)</script>";
  events[13].payload.model_calls = 2; events[13].payload.tokens = null; events[13].payload.cost = null;
  const trace = parse(events);
  assert.equal(trace.events[2].payload.reason, "<script>alert(1)</script>");
  assert.equal(trace.events[0].payload.controller.model, "test-model");
  assert.equal(API.stateAt(trace, 13).summary.tokens, null);
  assert.equal(API.stateAt(trace, 13).summary.model_calls, 2);
});

test("causal windows stay bounded and include only recorded parent edges in the visible prefix", () => {
  const first = fixture()[0]; first.provenance = "synthetic"; const events = [first];
  for (let i = 1; i < 150; i += 1) events.push({
    ...first, event_id: id(i), parent_event_id: events[i - 1].event_id, sequence: i + 1,
    type: "memory.updated", actor_id: "agent-1",
    payload: { summary: "Fixture " + i, source_event_ids: [events[i - 1].event_id] }, evidence_refs: []
  });
  const trace = parse(events), windowed = API.graphWindow(trace, 99, 75, 48);
  assert.ok(windowed.events.length <= 48);
  assert.ok(windowed.events.every(event => event.sequence <= 100));
  const present = new Set(windowed.events.map(event => event.event_id));
  for (const edge of windowed.edges) {
    assert.ok(present.has(edge.from)); assert.ok(present.has(edge.to));
    assert.equal(trace.getEvent(edge.to).parent_event_id, edge.from);
  }
  assert.ok(API.graphWindow(trace, 149, 149, 999).events.length <= 64);
});

test("classic browser bundle is local, uses matching DOM IDs and avoids executable text sinks", () => {
  const root = path.join(__dirname, "../console");
  const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
  const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
  const css = fs.readFileSync(path.join(root, "console.css"), "utf8");
  const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
  assert.equal(new Set(ids).size, ids.length, "DOM ids are unique");
  const htmlIds = new Set(ids);
  for (const match of app.matchAll(/\$\("([^"]+)"\)/g)) assert.ok(htmlIds.has(match[1]), "Missing DOM id: " + match[1]);
  for (const name of ["trace.js", "sample.js", "app.js"]) {
    assert.ok(html.includes('src="' + name + '"')); assert.ok(fs.existsSync(path.join(root, name)));
  }
  assert.doesNotMatch(html, /type=["']module|(?:src|href)=["']https?:/i);
  assert.doesNotMatch(app, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|(?:^|[^\w])eval\s*\(|new\s+Function|(?:^|[^\w])fetch\s*\(|XMLHttpRequest|window\.open|location\.href\s*=/m);
  assert.doesNotMatch(css, /@import|url\(\s*["']?https?:/i);
  assert.match(app, /textContent/);
  assert.match(html, /role="tablist"/);
  assert.match(html, /id="announcements"[^>]+aria-live="polite"/);
  assert.match(css, /prefers-reduced-motion/);
  // Static checks are not a browser interaction or accessibility conformance test.
});

test("mvp-01: every recorded trace preserves the observation, command and independent checks", () => {
  const root = path.join(__dirname, "../examples/portability");
  const {attempts} = JSON.parse(fs.readFileSync(path.join(root, "manifest.json"), "utf8"));
  for (const row of attempts.filter(r => r.run_id)) {
    const trace = API.parseTrace(fs.readFileSync(path.join(root, row.slot, "events.jsonl"), "utf8"));
    assert.equal(trace.controllerKind, row.controller_kind);
    assert.equal(trace.environmentId, row.environment_id);
    assert.equal(trace.provenance, "actual");
    const last = trace.events.length - 1;
    const context = API.inspectionContext(trace, 6, last);
    assert.equal(context.observation.payload.observation.data.cells.A, "foreign-cargo-1");
    assert.equal(context.command.payload.action.arguments.cell_id, "B");
    assert.equal(context.result.payload.result.status, "succeeded");
    assert.equal(context.checks.length, 3);
    const {summary} = API.stateAt(trace, last);
    for (const field of ["outcome", "tokens", "model_calls", "cost"]) {
      assert.equal(summary[field], row[field]);
    }
  }
});

test("mvp-02: actual traces of both environments preserve terminal checks and rejected actions", () => {
  const root = path.join(__dirname, "../examples/portability/mvp-02");
  const rows = JSON.parse(fs.readFileSync(path.join(root, "manifest.json"), "utf8")).attempts;
  assert.equal(rows.length, 12);
  for (const row of rows) {
    const trace = API.parseTrace(fs.readFileSync(path.join(root, row.attempt, "events.jsonl"), "utf8"));
    assert.equal(trace.controllerKind, row.controller_kind);
    assert.equal(trace.environmentId, row.environment_id);
    assert.equal(trace.provenance, "actual");
    const last = trace.events.length - 1;
    const final = API.stateAt(trace, last);
    assert.equal(final.summary.outcome, row.outcome);
    assert.equal(final.summary.model_calls, row.model_calls);
    assert.equal(final.summary.tokens, row.tokens);
    assert.equal(final.summary.cost, row.cost);
    assert.equal(final.checksPassed, Object.values(row.checks).filter(Boolean).length);
  }
  const rejected = fs.readFileSync(path.join(root, "../../gsa67/bcc9ae2/tune06/events.jsonl"), "utf8");
  const trace = API.parseTrace(rejected);
  const context = API.inspectionContext(trace, 16, 21);
  assert.equal(context.result.payload.result.code, "stale_observation");
  assert.equal(context.result.payload.result.admission, "rejected");
  assert.equal(API.stateAt(trace, 21).summary.outcome, "success");
});
