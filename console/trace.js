/* Полигон 67 — чистый JSONL parser и модель просмотра. Без DOM и сети. */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else Object.defineProperty(root, "P67Trace", { value: api, configurable: false });
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const LIMITS = Object.freeze({
    maxBytes: 8 * 1024 * 1024, maxLineBytes: 256 * 1024,
    maxEvents: 5000, maxDepth: 24, maxNodes: 500000, maxPlanSteps: 128
  });
  const TYPES = Object.freeze([
    "run.started", "observation.received", "plan.created", "plan.revised",
    "action.started", "action.finished", "action.failed", "memory.updated",
    "check.passed", "check.failed", "run.finished"
  ]);
  const PLAN_STATES = Object.freeze(["planned", "active", "succeeded", "failed", "cancelled"]);
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  const NAME = /^[a-z][a-z0-9_]*$/;
  const ENVELOPE = [
    "schema_version", "run_id", "actor_id", "event_id", "parent_event_id",
    "sequence", "timestamp", "type", "provenance", "source", "payload", "evidence_refs"
  ];

  class TraceError extends Error {
    constructor(code, message, line) {
      super((line ? "Строка " + line + ": " : "") + message);
      this.name = "TraceError"; this.code = code; this.line = line || null;
    }
  }
  function fail(code, message, line) { throw new TraceError(code, message, line); }
  function ensure(value, code, message, line) { if (!value) fail(code, message, line); }
  function object(value) { return value !== null && typeof value === "object" && !Array.isArray(value); }
  function record(value, label, line) { ensure(object(value), "shape", label + ": ожидается объект.", line); }
  function string(value, label, line, max) {
    ensure(typeof value === "string" && value.length > 0 && value.length <= (max || 4096),
      "shape", label + ": ожидается непустая строка допустимой длины.", line);
  }
  function integer(value, label, line, minimum) {
    ensure(Number.isSafeInteger(value) && value >= (minimum || 0), "shape",
      label + ": ожидается целое неотрицательное число.", line);
  }
  function number(value, label, line, minimum, positive) {
    ensure(typeof value === "number" && Number.isFinite(value) &&
      (positive ? value > minimum : value >= minimum), "shape",
      label + ": ожидается конечное число допустимого диапазона.", line);
  }
  function uuid(value, label, line) {
    ensure(typeof value === "string" && UUID.test(value), "uuid", label + ": неверный UUID.", line);
    return value.toLowerCase();
  }
  function key(value) { return typeof value === "string" ? value.toLowerCase() : value; }
  function fields(value, required, label, line, exact) {
    record(value, label, line);
    for (const field of required) ensure(Object.hasOwn(value, field), "shape", label + ": отсутствует " + field + ".", line);
    if (exact) for (const field of Object.keys(value)) ensure(required.includes(field), "shape",
      label + ": неизвестное поле.", line);
  }
  function strings(value, label, line, max) {
    ensure(Array.isArray(value) && value.length <= (max || 256), "shape", label + ": неверный список.", line);
    const seen = new Set();
    for (const item of value) {
      string(item, label, line, 2048);
      ensure(!seen.has(item), "shape", label + ": повтор элемента.", line);
      seen.add(item);
    }
  }
  function utf8Bytes(text) {
    if (typeof TextEncoder === "function") return new TextEncoder().encode(text).length;
    let length = 0;
    for (const character of text) {
      const code = character.codePointAt(0);
      length += code <= 0x7f ? 1 : code <= 0x7ff ? 2 : code <= 0xffff ? 3 : 4;
    }
    return length;
  }
  function limitsFor(overrides) {
    const limits = {};
    for (const name of Object.keys(LIMITS)) {
      const value = overrides && Object.hasOwn(overrides, name) ? overrides[name] : LIMITS[name];
      ensure(Number.isSafeInteger(value) && value > 0 && value <= LIMITS[name],
        "limit", "Некорректное ограничение parser.");
      limits[name] = value;
    }
    return limits;
  }

  /* Ограниченный разбор перед JSON.parse: глубина, повтор ключей и конечные числа.
     Не строит объекты и не исполняет импортированный текст. */
  function guardedJSON(text, line, limits, stats) {
    let pos = 0;
    const space = () => { while (pos < text.length && " \t\r\n".includes(text[pos])) pos += 1; };
    const syntax = () => fail("json", "Некорректный JSON.", line);
    function tokenString() {
      if (text[pos] !== '"') syntax();
      const start = pos++;
      let closed = false;
      while (pos < text.length) {
        const c = text[pos++];
        if (c === "\\") pos += 1;
        else if (c === '"') { closed = true; break; }
      }
      if (!closed) syntax();
      try { return JSON.parse(text.slice(start, pos)); } catch (_) { syntax(); }
    }
    function walk(depth) {
      if (depth > limits.maxDepth) fail("limit", "Превышена допустимая глубина JSON.", line);
      if (++stats.nodes > limits.maxNodes) fail("limit", "Слишком много значений в журнале.", line);
      space();
      const c = text[pos];
      if (c === "{") {
        pos += 1; space();
        const keys = new Set();
        if (text[pos] === "}") { pos += 1; return; }
        while (pos < text.length) {
          space(); const name = tokenString();
          if (keys.has(name)) fail("duplicate_key", "Повторяющееся поле JSON.", line);
          keys.add(name); space();
          if (text[pos++] !== ":") syntax();
          walk(depth + 1); space();
          const delimiter = text[pos++];
          if (delimiter === "}") return;
          if (delimiter !== ",") syntax();
        }
        syntax();
      } else if (c === "[") {
        pos += 1; space();
        if (text[pos] === "]") { pos += 1; return; }
        while (pos < text.length) {
          walk(depth + 1); space();
          const delimiter = text[pos++];
          if (delimiter === "]") return;
          if (delimiter !== ",") syntax();
        }
        syntax();
      } else if (c === '"') tokenString();
      else {
        const start = pos;
        while (pos < text.length && !",]} \t\r\n".includes(text[pos])) pos += 1;
        if (pos === start) syntax();
        let value;
        try { value = JSON.parse(text.slice(start, pos)); } catch (_) { syntax(); }
        if (typeof value === "number" && !Number.isFinite(value)) fail("finite", "Числа должны быть конечными.", line);
        if (value !== null && typeof value !== "number" && typeof value !== "boolean") syntax();
      }
    }
    walk(1); space();
    if (pos !== text.length) syntax();
    try { return JSON.parse(text); } catch (_) { syntax(); }
  }

  function timestamp(value, line) {
    ensure(typeof value === "string", "timestamp", "Отсутствует временная метка.", line);
    const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/.exec(value);
    ensure(m, "timestamp", "Временная метка должна содержать дату, время и часовой пояс.", line);
    const year = +m[1], month = +m[2], day = +m[3];
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    ensure(month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1] &&
      +m[4] < 24 && +m[5] < 60 && +m[6] < 60 && Number.isFinite(Date.parse(value)),
      "timestamp", "Неверная календарная дата или время.", line);
    if (m[7] !== "Z") ensure(+m[7].slice(1, 3) < 24 && +m[7].slice(4) < 60,
      "timestamp", "Неверное смещение часового пояса.", line);
  }

  function evidenceKind(ref) {
    if (typeof ref !== "string" || ref.length === 0 || ref.length > 2048) return null;
    if (ref.startsWith("event:")) return UUID.test(ref.slice(6)) ? "event" : null;
    if (/[\u0000-\u001f\u007f\\]/.test(ref) || /^[a-z][a-z0-9+.-]*:/i.test(ref) || ref.startsWith("/")) return null;
    const parts = ref.split("/");
    if (parts.some(part => part === "" || part === "." || part === "..")) return null;
    return "file";
  }
  function evidence(refs, line, byId) {
    strings(refs, "evidence_refs", line);
    for (const ref of refs) {
      const kind = evidenceKind(ref);
      ensure(kind, "evidence", "Недопустимый путь или тип ссылки на доказательство.", line);
      if (kind === "event") ensure(byId.has(key(ref.slice(6))), "evidence",
        "Свидетельство ссылается на отсутствующее или будущее событие.", line);
    }
  }
  function prior(id, allowed, actor, line, byId, label) {
    uuid(id, label, line);
    const event = byId.get(key(id));
    ensure(event && allowed.includes(event.type), "reference", label + ": нет подходящего предшествующего события.", line);
    if (actor !== undefined) ensure(event.actor_id === actor, "actor", label + ": участник не совпадает.", line);
    return event;
  }
  function observation(value, actor, line) {
    fields(value, ["schema_version", "actor_id", "revision", "data"], "observation", line, true);
    ensure(value.schema_version === "1.0", "version", "Неизвестная версия observation.", line);
    string(value.actor_id, "observation.actor_id", line, 128);
    ensure(value.actor_id === actor, "actor", "Участник observation не совпадает с событием.", line);
    integer(value.revision, "observation.revision", line); record(value.data, "observation.data", line);
  }
  function action(value, line) {
    fields(value, ["schema_version", "action_id", "idempotency_key", "name", "arguments", "expected_revision"], "action", line, true);
    ensure(value.schema_version === "1.0", "version", "Неизвестная версия action.", line);
    uuid(value.action_id, "action_id", line); string(value.idempotency_key, "idempotency_key", line, 128);
    ensure(typeof value.name === "string" && NAME.test(value.name), "shape", "Некорректное имя действия.", line);
    record(value.arguments, "action.arguments", line); integer(value.expected_revision, "expected_revision", line);
  }
  function result(value, line, byId) {
    const required = ["schema_version", "action_id", "admission", "status", "code", "message", "state_revision", "duplicate", "evidence_refs"];
    fields(value, required, "result", line, false);
    for (const name of Object.keys(value)) ensure(required.includes(name) || name === "data", "shape", "result: неизвестное поле.", line);
    ensure(value.schema_version === "1.0", "version", "Неизвестная версия result.", line);
    uuid(value.action_id, "result.action_id", line);
    ensure(["succeeded", "failed", "rejected"].includes(value.status), "shape", "Неизвестный статус действия.", line);
    ensure(value.admission === (value.status === "rejected" ? "rejected" : "accepted"),
      "result", "Принятие команды противоречит её результату.", line);
    ensure(typeof value.code === "string" && NAME.test(value.code), "shape", "Некорректный код результата.", line);
    ensure(typeof value.message === "string", "shape", "result.message: ожидается строка.", line);
    integer(value.state_revision, "state_revision", line);
    ensure(typeof value.duplicate === "boolean", "shape", "result.duplicate: ожидается boolean.", line);
    if (Object.hasOwn(value, "data")) record(value.data, "result.data", line);
    evidence(value.evidence_refs, line, byId);
  }
  function validatePayload(event, line, context, limits) {
    const p = event.payload, byId = context.byId;
    switch (event.type) {
      case "run.started":
        fields(p, ["scenario_id", "scenario_version", "scenario_sha256", "core_version", "adapter_version", "seed", "budgets", "controlled_perturbations"], "run.started.payload", line);
        for (const name of ["scenario_id", "scenario_version", "core_version", "adapter_version"]) string(p[name], name, line, 128);
        ensure(typeof p.scenario_sha256 === "string" && /^[0-9a-f]{64}$/.test(p.scenario_sha256), "shape", "Некорректный SHA256 сценария.", line);
        if (p.seed !== null) ensure(Number.isSafeInteger(p.seed), "shape", "seed: ожидается целое число или null.", line);
        fields(p.budgets, ["max_actions", "max_seconds", "max_model_calls"], "budgets", line);
        integer(p.budgets.max_actions, "max_actions", line, 1);
        number(p.budgets.max_seconds, "max_seconds", line, 0, true);
        integer(p.budgets.max_model_calls, "max_model_calls", line);
        strings(p.controlled_perturbations, "controlled_perturbations", line);
        if (Object.hasOwn(p, "controller")) record(p.controller, "controller metadata", line);
        break;
      case "observation.received":
        fields(p, ["observation"], "observation.payload", line);
        observation(p.observation, event.actor_id, line);
        break;
      case "plan.created":
      case "plan.revised": {
        fields(p, ["plan", "reason", "observation_event_id"], "plan.payload", line);
        ensure(Array.isArray(p.plan) && p.plan.length <= limits.maxPlanSteps, "limit", "Слишком много подцелей либо неверный план.", line);
        ensure(typeof p.reason === "string" && p.reason.length <= 16384, "shape", "plan.reason: неверная строка.", line);
        const ids = new Set();
        for (const step of p.plan) {
          fields(step, ["id", "label", "status"], "plan step", line);
          string(step.id, "plan.id", line, 128); string(step.label, "plan.label", line, 1024);
          ensure(!ids.has(step.id), "plan", "Идентификаторы подцелей повторяются.", line); ids.add(step.id);
          ensure(PLAN_STATES.includes(step.status), "plan", "Неизвестный статус подцели.", line);
        }
        prior(p.observation_event_id, ["observation.received"], event.actor_id, line, byId, "observation_event_id");
        ensure(key(event.parent_event_id) === key(p.observation_event_id), "reference", "План не связан с указанным наблюдением.", line);
        if (event.type === "plan.revised") {
          fields(p, ["previous_plan_event_id"], "plan.revised.payload", line);
          prior(p.previous_plan_event_id, ["plan.created", "plan.revised"], event.actor_id, line, byId, "previous_plan_event_id");
        }
        break;
      }
      case "action.started": {
        fields(p, ["action", "observation_event_id"], "action.started.payload", line);
        action(p.action, line);
        prior(p.observation_event_id, ["observation.received"], event.actor_id, line, byId, "observation_event_id");
        prior(event.parent_event_id, ["plan.created", "plan.revised", "observation.received"], event.actor_id, line, byId, "parent_event_id");
        break;
      }
      case "action.finished":
      case "action.failed": {
        fields(p, ["result"], "action result payload", line);
        result(p.result, line, byId);
        const command = prior(event.parent_event_id, ["action.started"], event.actor_id, line, byId, "parent_event_id");
        ensure(key(command.payload.action.action_id) === key(p.result.action_id), "action_id", "Результат относится к другой команде.", line);
        ensure(!context.results.has(key(command.event_id)), "result", "У одной отправки команды несколько терминальных ответов.", line);
        ensure((event.type === "action.finished") === (p.result.status === "succeeded"), "result", "Тип события противоречит статусу действия.", line);
        context.results.set(key(command.event_id), event);
        break;
      }
      case "memory.updated":
        fields(p, ["summary", "source_event_ids"], "memory.payload", line);
        ensure(typeof p.summary === "string", "shape", "memory.summary: ожидается строка.", line);
        strings(p.source_event_ids, "source_event_ids", line);
        for (const id of p.source_event_ids) {
          uuid(id, "source_event_ids", line);
          ensure(byId.has(key(id)), "reference", "Память ссылается на неизвестное событие.", line);
        }
        break;
      case "check.passed":
      case "check.failed":
        fields(p, ["check_id", "passed", "message", "evidence_refs"], "check.payload", line);
        string(p.check_id, "check_id", line, 128);
        ensure(typeof p.passed === "boolean" && (event.type === "check.passed") === p.passed,
          "check", "Тип проверки противоречит её результату.", line);
        ensure(typeof p.message === "string", "shape", "check.message: ожидается строка.", line);
        ensure(!context.checks.has(p.check_id), "check", "Финальная проверка записана повторно.", line);
        context.checks.add(p.check_id);
        evidence(p.evidence_refs, line, byId);
        break;
      case "run.finished":
        fields(p, ["outcome", "reason", "actions_attempted", "actions_succeeded", "duration_seconds", "model_calls", "tokens", "cost"], "run.finished.payload", line);
        ensure(["success", "invariant_violation", "incomplete", "budget_exceeded", "error", "not_run"].includes(p.outcome),
          "outcome", "Неизвестный исход запуска.", line);
        string(p.reason, "reason", line, 128);
        for (const name of ["actions_attempted", "actions_succeeded", "model_calls"]) integer(p[name], name, line);
        ensure(p.actions_succeeded <= p.actions_attempted, "outcome", "Число успешных действий превышает число попыток.", line);
        number(p.duration_seconds, "duration_seconds", line, 0);
        if (p.tokens !== null) integer(p.tokens, "tokens", line);
        if (p.cost !== null) number(p.cost, "cost", line, 0);
        if (p.outcome === "success") ensure(context.checks.size > 0 && !context.events.some(e => e.type === "check.failed"),
          "outcome", "Успех не подтверждён финальными проверками журнала.", line);
        break;
    }
  }

  function freezeData(value) {
    const todo = [value];
    while (todo.length) {
      const item = todo.pop();
      if (item && typeof item === "object" && !Object.isFrozen(item)) {
        for (const child of Object.values(item)) if (child && typeof child === "object") todo.push(child);
        Object.freeze(item);
      }
    }
    return value;
  }

  function parseTrace(text, overrides) {
    ensure(typeof text === "string", "input", "Ожидается текст JSONL.");
    const limits = limitsFor(overrides);
    ensure(utf8Bytes(text) <= limits.maxBytes, "limit", "Файл превышает лимит 8 MiB.");
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    let lines = 1;
    for (const char of text) if (char === "\n" && ++lines > limits.maxEvents + 1)
      fail("limit", "Слишком много строк в журнале.");
    const events = [], byId = new Map(), index = new Map(), children = new Map();
    const context = { events, byId, results: new Map(), checks: new Set() };
    const actors = new Set(), stats = { nodes: 0 };
    let first = null, finished = null;
    const rows = text.split("\n");
    for (let row = 0; row < rows.length; row += 1) {
      const line = row + 1, raw = rows[row];
      if (raw.trim() === "") continue;
      ensure(events.length < limits.maxEvents, "limit", "Превышен лимит событий.", line);
      ensure(utf8Bytes(raw) <= limits.maxLineBytes, "limit", "Строка превышает лимит 256 KiB.", line);
      const event = guardedJSON(raw, line, limits, stats);
      fields(event, ENVELOPE, "event", line, true);
      ensure(event.schema_version === "1.0", "version", "Консоль поддерживает журнал версии 1.0.", line);
      uuid(event.run_id, "run_id", line); const id = uuid(event.event_id, "event_id", line);
      ensure(!byId.has(id), "duplicate_event", "event_id повторяется.", line);
      integer(event.sequence, "sequence", line, 1);
      ensure(event.sequence === events.length + 1, "sequence", "Последовательность событий имеет пропуск или повтор.", line);
      timestamp(event.timestamp, line);
      ensure(TYPES.includes(event.type), "event_type", "Неизвестный тип события; нужна совместимая версия консоли.", line);
      ensure(["actual", "synthetic"].includes(event.provenance), "provenance", "Неизвестное происхождение данных.", line);
      fields(event.source, ["environment_id", "controller_kind"], "source", line, true);
      string(event.source.environment_id, "environment_id", line, 128);
      ensure(["scripted", "llm"].includes(event.source.controller_kind), "controller", "Неизвестный тип контроллера.", line);
      const system = event.type.startsWith("run.") || event.type.startsWith("check.");
      if (system) ensure(event.actor_id === null, "actor", "Системное событие должно иметь actor_id=null.", line);
      else { string(event.actor_id, "actor_id", line, 128); actors.add(event.actor_id); }
      if (!first) {
        ensure(event.type === "run.started" && event.parent_event_id === null, "start", "Первым событием должен быть run.started без parent.", line);
        first = event;
      } else {
        ensure(!finished, "finish", "После run.finished обнаружены события.", line);
        ensure(event.type !== "run.started", "start", "В файле несколько начал запуска.", line);
        ensure(key(event.run_id) === key(first.run_id), "run", "В одном файле смешаны разные run_id.", line);
        ensure(event.provenance === first.provenance &&
          event.source.environment_id === first.source.environment_id &&
          event.source.controller_kind === first.source.controller_kind, "source", "Источник или происхождение меняется внутри запуска.", line);
        uuid(event.parent_event_id, "parent_event_id", line);
        ensure(byId.has(key(event.parent_event_id)), "parent", "Родитель отсутствует либо находится позже события.", line);
      }
      record(event.payload, "payload", line);
      evidence(event.evidence_refs, line, byId);
      validatePayload(event, line, context, limits);
      if (event.type === "run.finished") finished = event;
      freezeData(event); index.set(id, events.length); events.push(event); byId.set(id, event);
      if (event.parent_event_id !== null) {
        const parent = key(event.parent_event_id);
        if (!children.has(parent)) children.set(parent, []);
        children.get(parent).push(event);
      }
    }
    ensure(events.length > 0, "empty", "Файл не содержит событий.");
    for (const list of children.values()) Object.freeze(list);
    const warnings = [];
    if (!finished) warnings.push("Журнал незавершён: итог запуска не подтверждён.");
    if (first.provenance === "synthetic") warnings.push("Синтетическая трасса: это иллюстрация, а не свидетельство испытания.");
    return Object.freeze({
      events: Object.freeze(events), runId: first.run_id,
      environmentId: first.source.environment_id, controllerKind: first.source.controller_kind,
      provenance: first.provenance, actorIds: Object.freeze(Array.from(actors)),
      complete: !!finished, warnings: Object.freeze(warnings),
      getEvent: id => byId.get(key(id)) || null,
      indexOfId: id => index.has(key(id)) ? index.get(key(id)) : -1,
      childrenOf: id => children.get(key(id)) || Object.freeze([]),
      resultFor: (id, cursor) => {
        const event = context.results.get(key(id));
        return event && index.get(key(event.event_id)) <= cursor ? event : null;
      }
    });
  }

  function clampIndex(index, count) {
    if (!Number.isFinite(index)) return 0;
    return Math.max(0, Math.min(Math.max(0, count - 1), Math.trunc(index)));
  }
  function stateAt(trace, index, actorId) {
    const cursor = clampIndex(index, trace.events.length);
    const plans = [], checks = [];
    let lastObservation = null, finish = null, revisions = 0;
    for (let i = 0; i <= cursor; i += 1) {
      const event = trace.events[i];
      if (event.type === "plan.revised") revisions += 1;
      if ((!actorId || event.actor_id === actorId) && ["plan.created", "plan.revised"].includes(event.type)) plans.push(event);
      if ((!actorId || event.actor_id === actorId) && event.type === "observation.received") lastObservation = event;
      if (event.type.startsWith("check.")) checks.push(event);
      if (event.type === "run.finished") finish = event;
    }
    return Object.freeze({
      cursor, current: trace.events[cursor], latestPlan: plans.length ? plans[plans.length - 1] : null,
      plans: Object.freeze(plans), checks: Object.freeze(checks), lastObservation,
      revisions, finish, summary: finish ? finish.payload : null,
      checksPassed: checks.filter(e => e.payload.passed).length
    });
  }
  function ancestor(trace, event, types) {
    let current = event, remaining = trace.events.length + 1;
    while (current && remaining-- > 0) {
      if (types.includes(current.type)) return current;
      current = current.parent_event_id ? trace.getEvent(current.parent_event_id) : null;
    }
    return null;
  }
  function inspectionContext(trace, selectedIndex, cursorIndex) {
    const cursor = clampIndex(cursorIndex, trace.events.length);
    const selected = trace.events[Math.min(cursor, clampIndex(selectedIndex, trace.events.length))];
    let command = ancestor(trace, selected, ["action.started"]);
    if (["plan.created", "plan.revised"].includes(selected.type)) {
      command = trace.childrenOf(selected.event_id).find(e => e.type === "action.started" && trace.indexOfId(e.event_id) <= cursor) || null;
    }
    const resultEvent = command ? trace.resultFor(command.event_id, cursor) : null;
    const plan = ancestor(trace, command || selected, ["plan.created", "plan.revised"]);
    let seen = null;
    const observationId = selected.payload.observation_event_id || (command && command.payload.observation_event_id);
    if (selected.type === "observation.received") seen = selected;
    else if (observationId) seen = trace.getEvent(observationId);
    else seen = ancestor(trace, selected, ["observation.received"]);
    const linkedChecks = [];
    if (resultEvent) {
      for (const next of trace.childrenOf(resultEvent.event_id)) {
        if (next.type !== "observation.received" || trace.indexOfId(next.event_id) > cursor) continue;
        for (const check of trace.childrenOf(next.event_id)) {
          if (check.type.startsWith("check.") && trace.indexOfId(check.event_id) <= cursor) linkedChecks.push(check);
        }
      }
    }
    return Object.freeze({ selected, observation: seen, plan, command, result: resultEvent, checks: Object.freeze(linkedChecks) });
  }
  function graphWindow(trace, cursorIndex, selectedIndex, size) {
    const cursor = clampIndex(cursorIndex, trace.events.length);
    const selected = Math.min(cursor, clampIndex(selectedIndex, trace.events.length));
    const count = Math.max(8, Math.min(64, Number.isSafeInteger(size) ? size : 48));
    const start = Math.max(0, Math.min(selected - Math.floor(count / 2), cursor + 1 - count));
    const end = Math.min(cursor + 1, start + count);
    const events = trace.events.slice(start, end);
    const present = new Set(events.map(e => key(e.event_id)));
    const edges = events.filter(e => e.parent_event_id && present.has(key(e.parent_event_id)))
      .map(e => Object.freeze({ from: e.parent_event_id, to: e.event_id }));
    return Object.freeze({ start, end, events: Object.freeze(events), edges: Object.freeze(edges) });
  }

  class ReplayCursor {
    constructor(count) {
      ensure(Number.isSafeInteger(count) && count > 0 && count <= LIMITS.maxEvents, "replay", "Некорректная длина трассы.");
      this.count = count; this.index = count - 1; this.playing = false;
    }
    seek(index) { this.playing = false; this.index = clampIndex(index, this.count); return this.index; }
    step(delta) { return this.seek(this.index + delta); }
    play() {
      if (this.index === this.count - 1) this.index = 0;
      this.playing = this.count > 1; return this.index;
    }
    pause() { this.playing = false; }
    tick() {
      if (!this.playing) return false;
      this.index = Math.min(this.count - 1, this.index + 1);
      if (this.index === this.count - 1) this.playing = false;
      return this.playing;
    }
  }

  return Object.freeze({ LIMITS, TYPES, PLAN_STATES, TraceError, parseTrace, stateAt,
    inspectionContext, graphWindow, ReplayCursor, clampIndex, evidenceKind, utf8Bytes });
});
