/* Полигон 67 — локальный просмотр. Импортированные строки попадают только в textContent. */
(function () {
  "use strict";
  const API = globalThis.P67Trace;
  const SAMPLE = globalThis.P67Sample;
  const $ = id => document.getElementById(id);
  const SVG = "http://www.w3.org/2000/svg";
  const PAGE = 48, PLAN_PAGE = 24;
  const labels = Object.freeze({
    "run.started": "Начало запуска", "observation.received": "Наблюдение",
    "plan.created": "План создан", "plan.revised": "План пересмотрен",
    "action.started": "Команда отправлена", "action.finished": "Действие выполнено",
    "action.failed": "Действие не выполнено", "memory.updated": "Память обновлена",
    "check.passed": "Проверка пройдена", "check.failed": "Проверка не пройдена",
    "run.finished": "Запуск завершён"
  });
  const statuses = Object.freeze({
    planned: "Запланировано", active: "Активно", succeeded: "Выполнено",
    failed: "Отказ", cancelled: "Отменено", rejected: "Команда отклонена"
  });
  const outcomes = Object.freeze({
    success: "Цель достигнута", invariant_violation: "Нарушено ограничение",
    incomplete: "Цель не достигнута", budget_exceeded: "Исчерпан бюджет",
    error: "Ошибка запуска", not_run: "Запуск не выполнен"
  });
  let trace = null, cursor = null, selected = 0, selectedStep = null;
  let actor = null, view = "plan", planId = null, planPage = 0, timelinePage = 0;
  let filter = "all", timer = null, importToken = 0, filename = "", isSample = false, drawTicket = 0;

  function element(tag, className, value) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (value !== undefined) el.textContent = String(value);
    return el;
  }
  function svgElement(tag, attributes) {
    const el = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attributes || {})) el.setAttribute(name, String(value));
    return el;
  }
  function button(className, text, key, handler) {
    const el = element("button", className, text);
    el.type = "button";
    if (key) el.dataset.focusKey = key;
    el.addEventListener("click", handler);
    return el;
  }
  function text(id, value) { $(id).textContent = String(value); }
  function short(value, length) {
    const str = typeof value === "string" ? value : String(value);
    return str.length > (length || 100) ? str.slice(0, (length || 100) - 1) + "…" : str;
  }
  function scalar(value) { return typeof value === "string" || typeof value === "number" ? String(value) : "—"; }
  function json(value) { return JSON.stringify(value, null, 2); }
  function time(event) { return new Date(event.timestamp).toISOString().slice(11, 23) + " UTC"; }
  function duration(seconds) {
    return seconds < 1 ? new Intl.NumberFormat("ru", { maximumFractionDigits: 2 }).format(seconds * 1000) + " мс" :
      new Intl.NumberFormat("ru", { maximumFractionDigits: 3 }).format(seconds) + " с";
  }
  function title(event) { return labels[event.type] || event.type; }
  function detail(event) {
    const p = event.payload;
    if (event.type === "run.started") return p.scenario_id;
    if (event.type === "observation.received") return "Ревизия " + p.observation.revision + " · " + event.actor_id;
    if (event.type.startsWith("plan.")) return p.reason || "Без краткого основания";
    if (event.type === "action.started") return p.action.name + " · ожидаемая ревизия " + p.action.expected_revision;
    if (event.type.startsWith("action.")) return p.result.code + " · " + (p.result.message || statuses[p.result.status]);
    if (event.type.startsWith("check.")) return p.message || p.check_id;
    if (event.type === "run.finished") return outcomes[p.outcome] + " · " + p.reason;
    return p.summary || event.type;
  }
  function kind(event) {
    if (event.type === "check.failed" || event.type === "action.failed") return "failed";
    if (event.type === "check.passed" || event.type === "action.finished" ||
      (event.type === "run.finished" && event.payload.outcome === "success")) return "success";
    if (event.type.startsWith("plan.")) return "plan";
    return "";
  }
  function announce(message) { text("announcements", message); }
  function stop() {
    if (timer !== null) clearTimeout(timer);
    timer = null;
    if (cursor) cursor.pause();
  }
  function showError(error) {
    text("error-message", error instanceof API.TraceError ? error.message :
      "Не удалось прочитать файл. Выберите текстовый events.jsonl и повторите.");
    $("error-banner").hidden = false;
    $("error-banner").scrollIntoView({ block: "nearest", behavior: "auto" });
  }
  function selectEvent(index, step) {
    stop();
    selected = Math.min(cursor.index, API.clampIndex(index, trace.events.length));
    selectedStep = step || null;
    const event = trace.events[selected];
    if (event.type.startsWith("plan.")) {
      if (actor !== event.actor_id) { actor = event.actor_id; $("actor-select").value = actor; }
      if (planId !== event.event_id) planPage = 0;
      planId = event.event_id;
    }
    render();
  }
  function linkedEvent(event, caption, namespace) {
    return button("related-event", (caption || title(event)) + " · #" + event.sequence,
      (namespace || "link") + "-" + event.event_id, () => selectEvent(trace.indexOfId(event.event_id)));
  }
  function seek(index) {
    stop(); cursor.seek(index); selected = cursor.index;
    selectedStep = null; planId = null; planPage = 0;
    centerTimeline(); render();
  }
  function filteredEvents() {
    return trace.events.slice(0, cursor.index + 1).filter(event =>
      filter === "all" || event.type.startsWith(filter + "."));
  }
  function centerTimeline() {
    const list = filteredEvents(), position = list.findIndex(event => event.sequence === selected + 1);
    timelinePage = Math.floor(Math.max(0, position < 0 ? list.length - 1 : position) / PAGE);
  }
  function renderSummary(state) {
    const start = trace.events[0].payload, summary = state.summary;
    text("provenance-badge", trace.provenance === "actual" ? "actual · фактический журнал" : "synthetic · иллюстрация");
    $("provenance-badge").className = "badge" + (trace.provenance === "synthetic" ? " synthetic" : "");
    text("controller-badge", trace.controllerKind === "scripted" ? "scripted · сценарный контроллер" : "llm · модельный контроллер");
    text("environment-badge", trace.environmentId);
    text("scenario-title", isSample ? SAMPLE.label : start.scenario_id);
    text("scenario-description", isSample ? SAMPLE.description : "Разбор сохранённого запуска: наблюдения, версии плана, команды и проверки.");
    text("source-name", isSample ? SAMPLE.origin : filename);
    text("run-date", new Date(trace.events[0].timestamp).toISOString().replace("T", " ").slice(0, 19) + " UTC");
    text("outcome-label", summary ? outcomes[summary.outcome] : "Просмотр шага " + (cursor.index + 1));
    text("outcome-detail", summary ? "Итог из run.finished" : (trace.complete ? "Итог ещё не показан" : "В журнале нет итога"));
    $("outcome-dot").className = "outcome-dot " + (summary ? summary.outcome : "");
    const warnings = trace.warnings.slice();
    if (start.controlled_perturbations.length) warnings.push("Условия испытания: " + start.controlled_perturbations.join(", ") + ".");
    text("trace-warning", warnings.join(" "));
    $("trace-warning").hidden = warnings.length === 0;
    text("metric-events", cursor.index + 1 + " / " + trace.events.length);
    text("metric-replans", state.revisions);
    text("metric-checks", state.checksPassed + " / " + state.checks.length);
    text("metric-duration", summary ? duration(summary.duration_seconds) : "—");
    text("duration-note", summary ? "По итоговому событию, не темп просмотра" : "Итог ещё не показан");
    text("meta-adapter", trace.environmentId + " · " + start.adapter_version);
    const model = start.controller && typeof start.controller.model === "string" ? " · " + start.controller.model : "";
    text("meta-controller", trace.controllerKind + model);
    text("meta-core", start.core_version + " · schema 1.0");
    text("player-source", trace.provenance + " · " + trace.controllerKind);
  }
  function renderPlan(state) {
    const plans = state.plans;
    let plan = plans.find(event => event.event_id === planId) || state.latestPlan;
    if (plan) planId = plan.event_id;
    else planId = null;
    $("plan-versions").replaceChildren();
    $("plan-hub").replaceChildren();
    $("plan-grid").replaceChildren();
    $("plan-wires").replaceChildren();
    $("plan-empty").hidden = !!(plan && plan.payload.plan.length);
    $("plan-pagination").hidden = !plan || plan.payload.plan.length <= PLAN_PAGE;
    text("plan-reason-text", plan ? plan.payload.reason || "Краткое основание в этой версии не указано." : "План ещё не опубликован.");
    if (!plan) return;
    const chosenVersion = plans.indexOf(plan);
    const first = Math.max(0, Math.min(chosenVersion - 8, plans.length - 20));
    if (first) $("plan-versions").append(element("span", "muted small", "…"));
    for (let i = first; i < Math.min(plans.length, first + 20); i += 1) {
      const current = plans[i];
      if (i > first && current.payload.previous_plan_event_id &&
        current.payload.previous_plan_event_id.toLowerCase() === plans[i - 1].event_id.toLowerCase())
        $("plan-versions").append(element("span", "version-link", "→"));
      const item = button("version-button", "v" + (i + 1), "version-" + current.event_id, () => {
        planId = current.event_id; planPage = 0; selectEvent(trace.indexOfId(current.event_id));
      });
      item.setAttribute("aria-pressed", String(current.event_id === plan.event_id));
      item.title = "Версия " + (i + 1) + ", событие " + current.sequence;
      $("plan-versions").append(item);
    }
    if (first + 20 < plans.length) $("plan-versions").append(element("span", "muted small", "…"));
    const hub = button("plan-hub-button", "Версия " + (chosenVersion + 1) + " · " + actor,
      "hub-" + plan.event_id, () => selectEvent(trace.indexOfId(plan.event_id)));
    hub.title = "Подцели относятся к этой версии плана; связи зависимостей между ними не заданы.";
    $("plan-hub").append(hub);
    const steps = plan.payload.plan;
    planPage = Math.min(planPage, Math.max(0, Math.ceil(steps.length / PLAN_PAGE) - 1));
    const page = steps.slice(planPage * PLAN_PAGE, (planPage + 1) * PLAN_PAGE);
    $("plan-grid").className = "plan-grid" + (page.length < 3 ? " few" : "");
    page.forEach((step, index) => {
      const card = button("plan-node", "", "step-" + plan.event_id + "-" + step.id,
        () => selectEvent(trace.indexOfId(plan.event_id), step.id));
      card.dataset.state = step.status;
      card.setAttribute("aria-pressed", String(selectedStep === step.id && selected === trace.indexOfId(plan.event_id)));
      card.append(element("span", "node-kicker", "Подцель " + (planPage * PLAN_PAGE + index + 1)),
        element("span", "node-label", step.label),
        element("span", "state-label", statuses[step.status]));
      $("plan-grid").append(card);
    });
    text("plan-page-label", (planPage * PLAN_PAGE + 1) + "–" + Math.min((planPage + 1) * PLAN_PAGE, steps.length) + " из " + steps.length);
    $("plan-prev").disabled = planPage === 0;
    $("plan-next").disabled = (planPage + 1) * PLAN_PAGE >= steps.length;
    requestPlanWires();
  }
  function requestPlanWires() {
    const ticket = ++drawTicket;
    requestAnimationFrame(() => { if (ticket === drawTicket) drawPlanWires(); });
  }
  function drawPlanWires() {
    const svg = $("plan-wires"), hub = $("plan-hub").firstElementChild, cards = Array.from($("plan-grid").children);
    svg.replaceChildren();
    if (view !== "plan" || !hub || !cards.length || cards.length > 3 || !svg.getBoundingClientRect().width) return;
    const stage = $("plan-stage").getBoundingClientRect(), head = hub.getBoundingClientRect();
    svg.setAttribute("width", String(stage.width)); svg.setAttribute("height", String(stage.height));
    const x = head.left + head.width / 2 - stage.left, y = head.bottom - stage.top;
    for (const card of cards) {
      const box = card.getBoundingClientRect(), endX = box.left + box.width / 2 - stage.left, endY = box.top - stage.top;
      svg.append(svgElement("path", { d: "M " + x + " " + y + " V " + (y + 13) + " H " + endX + " V " + endY,
        fill: "none", stroke: "var(--accent-border)", "stroke-width": 1.2 }));
    }
  }
  function lane(event) {
    if (event.type === "run.started" || event.type === "observation.received") return 0;
    if (event.type.startsWith("plan.") || event.type === "memory.updated") return 1;
    return event.type === "action.started" ? 2 : 3;
  }
  function renderCausal() {
    const windowed = API.graphWindow(trace, cursor.index, selected, PAGE);
    text("causal-window-label", "События " + (windowed.start + 1) + "–" + windowed.end + " из " + (cursor.index + 1) + " доступных");
    const canvas = $("causal-canvas"); canvas.replaceChildren();
    const positions = new Map(); let row = 0, previous = -1;
    for (const event of windowed.events) {
      const column = lane(event);
      if (column <= previous) row += 1;
      positions.set(event.event_id.toLowerCase(), { x: 20 + column * 205, y: 48 + row * 86 });
      previous = column;
    }
    const height = 48 + (row + 1) * 86;
    canvas.style.height = height + "px";
    const svg = svgElement("svg", { width: 846, height, class: "causal-wires", "aria-hidden": "true" });
    const defs = svgElement("defs");
    const marker = svgElement("marker", { id: "causal-arrow", markerWidth: 7, markerHeight: 7, refX: 6, refY: 3.5, orient: "auto" });
    marker.append(svgElement("path", { d: "M0 0 L7 3.5 L0 7", fill: "var(--accent-border)" })); defs.append(marker); svg.append(defs);
    for (const edge of windowed.edges) {
      const a = positions.get(edge.from.toLowerCase()), b = positions.get(edge.to.toLowerCase());
      let path;
      if (b.y === a.y) {
        const ax = a.x + 185, ay = a.y + 34, bx = b.x, by = b.y + 34;
        path = "M " + ax + " " + ay + " C " + (ax + 10) + " " + ay + ", " + (bx - 10) + " " + by + ", " + bx + " " + by;
      } else {
        const ax = a.x + 92, ay = a.y + 67, bx = b.x + 92, by = b.y, mid = ay + (by - ay) / 2;
        path = "M " + ax + " " + ay + " C " + ax + " " + mid + ", " + bx + " " + mid + ", " + bx + " " + by;
      }
      svg.append(svgElement("path", { d: path, fill: "none", stroke: "var(--accent-border)", "stroke-width": 1.3, "marker-end": "url(#causal-arrow)" }));
    }
    canvas.append(svg);
    ["Среда и наблюдения", "План и память", "Команды", "Результаты и проверки"].forEach((caption, i) => {
      const item = element("div", "causal-lane-title", caption); item.style.left = (20 + i * 205) + "px"; canvas.append(item);
    });
    for (const event of windowed.events) {
      const pos = positions.get(event.event_id.toLowerCase());
      const card = button("causal-card", "", "cause-" + event.event_id, () => selectEvent(trace.indexOfId(event.event_id)));
      card.style.left = pos.x + "px"; card.style.top = pos.y + "px"; card.dataset.kind = kind(event);
      card.setAttribute("aria-pressed", String(event.sequence === selected + 1));
      card.setAttribute("aria-label", "#" + event.sequence + " " + title(event) + ". " + short(detail(event), 140));
      card.append(element("span", "node-kicker", "#" + event.sequence + " · " + (event.actor_id || "система")),
        element("span", "node-label", title(event)), element("small", "", short(detail(event), 85)));
      card.title = detail(event); canvas.append(card);
    }
  }
  function section(titleText) {
    const el = element("section", "detail-section"); el.append(element("h3", "", titleText));
    $("inspector-content").append(el); return el;
  }
  function facts(titleText, value, event) {
    const el = section(titleText);
    const pre = element("pre", "json-box", json(value)); pre.tabIndex = 0; el.append(pre);
    if (event) el.append(linkedEvent(event, null, "facts"));
    return el;
  }
  function renderInspector() {
    const context = API.inspectionContext(trace, selected, cursor.index), event = context.selected;
    text("selected-sequence", "#" + event.sequence);
    text("selected-title", title(event)); text("selected-type", event.type);
    text("selected-time", time(event) + " · " + (event.actor_id || "система"));
    text("raw-event", json(event)); $("inspector-content").replaceChildren();
    const step = selectedStep && event.type.startsWith("plan.") ? event.payload.plan.find(item => item.id === selectedStep) : null;
    $("selected-step").hidden = !step;
    $("selected-step").replaceChildren();
    if (step) $("selected-step").append(element("strong", "", step.label),
      element("small", "", statuses[step.status] + " — статус из выбранной версии плана."));
    if (event.type === "run.started") {
      const start = section("Условия запуска");
      start.append(element("p", "", event.payload.scenario_id + " · версия " + event.payload.scenario_version),
        element("p", "muted small", "Seed: " + scalar(event.payload.seed) + ". Полные ограничения доступны в исходном событии."));
      facts("Бюджет", event.payload.budgets);
    }
    if (context.observation) facts(
      context.observation.event_id === event.event_id ? "Наблюдаемое состояние" : "Наблюдение, связанное с решением",
      context.observation.payload.observation.data, context.observation);
    if (context.plan) {
      const reason = section("Краткое основание из плана");
      reason.append(element("p", "", context.plan.payload.reason || "Не указано."));
      reason.append(linkedEvent(context.plan, "Версия плана", "reason"));
    }
    if (context.command) {
      const action = context.command.payload.action, block = section("Команда");
      block.append(element("strong", "mono", action.name), element("pre", "json-box", json(action.arguments)),
        element("p", "muted small", "Ожидаемая ревизия: " + action.expected_revision),
        linkedEvent(context.command, "Отправка команды", "command"));
      const observed = trace.getEvent(context.command.payload.observation_event_id).payload.observation.revision;
      if (observed !== action.expected_revision)
        block.append(element("p", "muted small", "Ревизия исходного наблюдения (" + observed + ") отличается от ожидаемой. Это данные журнала."));
      const answer = section("Результат команды");
      if (context.result) {
        const result = context.result.payload.result;
        answer.append(element("span", "detail-status " + result.status, statuses[result.status]),
          element("p", "", result.message || result.code),
          element("p", "muted small", result.code + " · ревизия " + result.state_revision + (result.duplicate ? " · повторный ответ" : "")),
          linkedEvent(context.result, "Ответ среды", "result"));
      } else answer.append(element("p", "muted", "Ответ на эту команду ещё не показан в доступной части журнала."));
    }
    const checks = event.type.startsWith("check.") ? [event] : context.checks;
    if (checks.length) {
      const block = section(event.type.startsWith("check.") ? "Независимая проверка" : "Проверки связанного состояния");
      for (const check of checks) {
        const row = element("div", "check-line");
        row.append(element("span", "check-sign" + (check.payload.passed ? "" : " failed"), check.payload.passed ? "✓" : "×"),
          element("p", "", check.payload.message || check.payload.check_id));
        block.append(row, linkedEvent(check, check.payload.check_id, "check"));
      }
    }
    if (event.type === "memory.updated") facts("Краткая память", event.payload);
    if (event.type === "run.finished") {
      const p = event.payload, block = section("Итог по журналу");
      block.append(element("p", "", outcomes[p.outcome] + " · " + p.reason),
        element("p", "", "Действия: " + p.actions_succeeded + " выполнено из " + p.actions_attempted + " попыток."),
        element("p", "", "Время: " + duration(p.duration_seconds) + ". Вызовы модели: " + p.model_calls + "."),
        element("p", "muted small", "Токены: " + (p.tokens === null ? "неизвестно" : p.tokens) +
          ". Стоимость: " + (p.cost === null ? "неизвестно" : p.cost + " (единица в контракте не задана)") + "."));
      if (context.checks.length === 0)
        block.append(element("p", "muted small", "Все итоговые проверки доступны в хронологии с фильтром «Проверки»."));
    }
    if (event.parent_event_id) {
      const parent = trace.getEvent(event.parent_event_id);
      section("Причинная связь").append(linkedEvent(parent, "Родитель: " + title(parent), "parent"));
    }
    const refs = new Set(event.evidence_refs);
    if (Array.isArray(event.payload.evidence_refs)) for (const ref of event.payload.evidence_refs) refs.add(ref);
    if (event.payload.result) for (const ref of event.payload.result.evidence_refs) refs.add(ref);
    $("evidence-list").replaceChildren();
    if (!refs.size) $("evidence-list").append(element("p", "muted small", "У выбранного события нет ссылок."));
    for (const ref of refs) {
      const item = element("div", "evidence-item");
      if (API.evidenceKind(ref) === "event") {
        const target = trace.getEvent(ref.slice(6));
        item.append(linkedEvent(target, "Событие #" + target.sequence, "evidence"));
      } else item.append(element("span", "mono small", ref),
        element("small", "muted", "Файл указан в журнале; не загружен и не проверен."));
      $("evidence-list").append(item);
    }
  }
  function renderTimeline() {
    const list = filteredEvents();
    timelinePage = Math.min(timelinePage, Math.max(0, Math.ceil(list.length / PAGE) - 1));
    const page = list.slice(timelinePage * PAGE, (timelinePage + 1) * PAGE);
    $("timeline-list").replaceChildren(); $("timeline-empty").hidden = list.length > 0;
    for (const event of page) {
      const item = element("li");
      const row = button("timeline-item", "", "timeline-" + event.event_id, () => selectEvent(trace.indexOfId(event.event_id)));
      row.setAttribute("aria-pressed", String(event.sequence === selected + 1));
      const copy = element("span", "timeline-copy");
      copy.append(element("strong", "", title(event)), element("small", "", short(detail(event), 130)));
      row.append(element("span", "timeline-marker " + kind(event), event.sequence), copy,
        element("span", "timeline-time mono", time(event)));
      item.append(row); $("timeline-list").append(item);
    }
    text("timeline-range", list.length ? (timelinePage * PAGE + 1) + "–" + Math.min((timelinePage + 1) * PAGE, list.length) + " из " + list.length : "0 событий");
    $("timeline-prev").disabled = timelinePage === 0;
    $("timeline-next").disabled = (timelinePage + 1) * PAGE >= list.length;
  }
  function renderPlayer() {
    $("event-range").max = String(trace.events.length - 1); $("event-range").value = String(cursor.index);
    $("event-range").setAttribute("aria-valuetext", "Событие " + (cursor.index + 1) + ": " + title(trace.events[cursor.index]));
    text("player-position", (cursor.index + 1) + "/" + trace.events.length);
    text("player-current", "#" + (cursor.index + 1) + " · " + title(trace.events[cursor.index]));
    text("play-label", cursor.playing ? "Пауза" : "Просмотреть");
    text("play-symbol", cursor.playing ? "Ⅱ" : "▶");
    $("play-pause").setAttribute("aria-pressed", String(cursor.playing));
    $("step-back").disabled = cursor.index === 0; $("step-next").disabled = cursor.index === trace.events.length - 1;
  }
  function render() {
    if (!trace) return;
    const focused = document.activeElement && document.activeElement.dataset.focusKey;
    const state = API.stateAt(trace, cursor.index, actor);
    renderSummary(state); renderPlan(state); renderCausal(); renderInspector(); renderTimeline(); renderPlayer();
    if (focused) {
      const replacement = Array.from(document.querySelectorAll("[data-focus-key]")).find(el => el.dataset.focusKey === focused);
      if (replacement) replacement.focus({ preventScroll: true });
    }
  }
  function scheduleTick() {
    if (!cursor.playing) return;
    timer = setTimeout(() => {
      timer = null; cursor.tick(); selected = cursor.index; selectedStep = null; planId = null; planPage = 0;
      centerTimeline(); render();
      if (cursor.playing) scheduleTick();
      else announce("Просмотр достиг последнего события.");
    }, Number($("play-speed").value));
  }
  function togglePlay() {
    if (!cursor) return;
    if (cursor.playing) stop();
    else {
      stop(); cursor.play(); selected = cursor.index; selectedStep = null; planId = null; planPage = 0;
      centerTimeline(); scheduleTick();
    }
    render();
  }
  function install(next, name, sample) {
    stop(); trace = next; cursor = new API.ReplayCursor(trace.events.length);
    selected = cursor.index; selectedStep = null; planId = null; planPage = 0;
    actor = trace.actorIds[0] || null; filename = name; isSample = sample;
    filter = "all"; $("event-filter").value = "all";
    $("actor-control").hidden = trace.actorIds.length < 2; $("actor-select").replaceChildren();
    for (const id of trace.actorIds) {
      const option = element("option", "", id); option.value = id; $("actor-select").append(option);
    }
    $("error-banner").hidden = true; centerTimeline(); render();
    announce("Загружен журнал: " + trace.events.length + " событий, " + trace.provenance + ", " + trace.controllerKind + ".");
  }
  function loadSample() {
    importToken += 1; stop();
    try { install(API.parseTrace(SAMPLE.jsonl), SAMPLE.filename, true); } catch (error) { showError(error); }
  }
  async function importFile(file) {
    const token = ++importToken; stop(); if (trace) renderPlayer();
    if (!file) return;
    try {
      if (file.size > API.LIMITS.maxBytes) throw new API.TraceError("limit", "Файл превышает лимит 8 MiB.");
      const source = await file.text();
      if (token !== importToken) return;
      const next = API.parseTrace(source);
      if (token !== importToken) return;
      install(next, file.name, false);
    } catch (error) { if (token === importToken) showError(error); }
  }
  function changeView(next, focus) {
    view = next;
    for (const name of ["plan", "causal"]) {
      $("tab-" + name).setAttribute("aria-selected", String(name === view));
      $("tab-" + name).tabIndex = name === view ? 0 : -1;
      $(name + "-panel").hidden = name !== view;
    }
    if (focus) $("tab-" + view).focus();
    if (view === "plan") requestPlanWires();
  }
  function theme(value) {
    const dark = value === "dark"; document.documentElement.dataset.theme = dark ? "dark" : "light";
    $("theme-toggle").setAttribute("aria-pressed", String(dark));
    $("theme-toggle").setAttribute("aria-label", dark ? "Включить светлую тему" : "Включить тёмную тему");
    text("theme-icon", dark ? "☀" : "◐");
  }
  let savedTheme = null;
  try { savedTheme = localStorage.getItem("p67-console-theme"); } catch (_) { /* file:// may disable storage */ }
  theme(savedTheme === "light" || savedTheme === "dark" ? savedTheme :
    (globalThis.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  $("theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; theme(next);
    try { localStorage.setItem("p67-console-theme", next); } catch (_) { /* theme still works */ }
  });
  $("load-sample").addEventListener("click", loadSample);
  $("open-file").addEventListener("click", () => $("trace-file").click());
  $("trace-file").addEventListener("change", () => {
    const file = $("trace-file").files[0]; $("trace-file").value = ""; importFile(file);
  });
  $("dismiss-error").addEventListener("click", () => { $("error-banner").hidden = true; });
  $("play-pause").addEventListener("click", togglePlay);
  $("step-back").addEventListener("click", () => seek(cursor.index - 1));
  $("step-next").addEventListener("click", () => seek(cursor.index + 1));
  $("event-range").addEventListener("input", () => seek(Number($("event-range").value)));
  $("play-speed").addEventListener("change", () => {
    if (!cursor || !cursor.playing) return;
    if (timer !== null) clearTimeout(timer); timer = null; scheduleTick();
  });
  $("event-filter").addEventListener("change", () => { filter = $("event-filter").value; timelinePage = 0; renderTimeline(); });
  $("timeline-prev").addEventListener("click", () => { timelinePage = Math.max(0, timelinePage - 1); renderTimeline(); });
  $("timeline-next").addEventListener("click", () => { timelinePage += 1; renderTimeline(); });
  $("plan-prev").addEventListener("click", () => { planPage = Math.max(0, planPage - 1); renderPlan(API.stateAt(trace, cursor.index, actor)); });
  $("plan-next").addEventListener("click", () => { planPage += 1; renderPlan(API.stateAt(trace, cursor.index, actor)); });
  $("actor-select").addEventListener("change", () => { actor = $("actor-select").value; planId = null; planPage = 0; render(); });
  for (const name of ["plan", "causal"]) {
    $("tab-" + name).addEventListener("click", () => changeView(name, false));
    $("tab-" + name).addEventListener("keydown", event => {
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
        event.preventDefault(); changeView(event.key === "Home" ? "plan" : event.key === "End" ? "causal" : name === "plan" ? "causal" : "plan", true);
      }
    });
  }
  document.addEventListener("keydown", event => {
    if (!cursor || event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
    if (event.target.closest("button,input,select,textarea,a,summary,[contenteditable=true],[role=tab],.causal-viewport")) return;
    if (event.key === "ArrowLeft") { event.preventDefault(); seek(cursor.index - 1); }
    else if (event.key === "ArrowRight") { event.preventDefault(); seek(cursor.index + 1); }
    else if (event.key === "Home") { event.preventDefault(); seek(0); }
    else if (event.key === "End") { event.preventDefault(); seek(trace.events.length - 1); }
    else if (event.code === "Space") { event.preventDefault(); togglePlay(); }
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden && cursor) { stop(); renderPlayer(); } });
  let dragDepth = 0;
  const hasFiles = event => Array.from(event.dataTransfer ? event.dataTransfer.types : []).includes("Files");
  document.addEventListener("dragenter", event => {
    if (!hasFiles(event)) return; event.preventDefault(); dragDepth += 1; $("drop-overlay").hidden = false;
  });
  document.addEventListener("dragover", event => { if (hasFiles(event)) { event.preventDefault(); event.dataTransfer.dropEffect = "copy"; } });
  document.addEventListener("dragleave", event => {
    if (!hasFiles(event)) return; dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) $("drop-overlay").hidden = true;
  });
  document.addEventListener("drop", event => {
    if (!hasFiles(event)) return; event.preventDefault(); dragDepth = 0; $("drop-overlay").hidden = true;
    const files = event.dataTransfer.files;
    if (files.length !== 1) { importToken += 1; stop(); if (trace) renderPlayer(); showError(new API.TraceError("input", "Выберите один JSONL-файл.")); }
    else importFile(files[0]);
  });
  window.addEventListener("blur", () => { dragDepth = 0; $("drop-overlay").hidden = true; });
  window.addEventListener("resize", requestPlanWires);
  if (typeof ResizeObserver === "function") new ResizeObserver(requestPlanWires).observe($("plan-stage"));
  loadSample();
})();
