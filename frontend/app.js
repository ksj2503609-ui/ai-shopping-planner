"use strict";

const byId = (id) => document.getElementById(id);
const won = new Intl.NumberFormat("ko-KR", { style: "currency", currency: "KRW" });
const timestamp = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "short" });
const state = { sessionId: null, latest: null, planId: null, listVersion: 0, detailVersion: 0 };
const stageLabels = {
  analyze: "요청 분석", plan: "작업 계획", execute: "도구 실행",
  evaluate: "조건 판단", replan: "재계획", respond: "응답 생성",
};
const toolLabels = {
  search_places: "장소 검색", get_weather: "날씨 조회",
  search_products: "상품 검색", get_product_details: "상품 상세 조회",
};
const toolKeys = {
  search_places: "KAKAO_REST_API_KEY", get_weather: "KMA_API_KEY",
  search_products: "SERPAPI_KEY", get_product_details: "SERPAPI_KEY",
};

async function request(path, method = "GET", body) {
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("서버에 연결할 수 없습니다. 서버 실행 상태를 확인해주세요.");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "요청을 처리하지 못했습니다.");
  return data;
}

function status(id, text = "", isError = false) {
  const element = byId(id);
  element.textContent = text;
  element.classList.toggle("error", isError);
}

function executionRow(title, kind) {
  const row = document.createElement("li");
  row.className = `execution-step ${kind}`;
  const label = document.createElement("strong");
  label.textContent = title;
  const result = document.createElement("span");
  result.textContent = "완료 기록 없음";
  row.append(label, result);
  byId("execution-list").append(row);
  return { row, result };
}

function finishExecutionRow(entry, event, failureMessage) {
  if (!entry) return;
  const duration = Number.isFinite(event.duration_ms) ? ` · ${Math.round(event.duration_ms)} ms` : "";
  entry.result.textContent = `${event.ok ? "완료" : failureMessage}${duration}`;
  entry.row.classList.toggle("failure", event.ok === false);
}

function toolFailure(event) {
  const key = toolKeys[event.tool];
  if (event.error_code === "MISSING_API_KEY" && key) return `API 키 누락 · .env에 ${key}를 설정하세요.`;
  if (["AUTH_ERROR", "API_AUTH_ERROR", "UNAUTHORIZED", "INVALID_API_KEY"].includes(event.error_code)) {
    return "인증 실패 · API 키와 권한을 확인하세요.";
  }
  if (["RATE_LIMIT", "QUOTA_EXCEEDED"].includes(event.error_code)) return "호출 한도 초과";
  if (event.error_code === "API_TIMEOUT") return "응답 시간 초과";
  if (["NO_PRODUCT_DETAIL", "NO_RESULT", "FORECAST_UNAVAILABLE"].includes(event.error_code)) return "조회 결과 없음";
  return "도구 호출 실패";
}

function renderExecution(events) {
  byId("execution-list").replaceChildren();
  const calls = new Map();
  let activeStage;
  let replans = 0;
  for (const event of events) {
    if (event.type === "stage.started") {
      const label = stageLabels[event.stage] || event.stage;
      const isReplan = event.stage === "replan";
      activeStage = executionRow(isReplan ? `${label} ${++replans}회차` : label, isReplan ? "replan" : "stage");
    } else if (event.type === "stage.finished") {
      finishExecutionRow(activeStage, event, "단계 실행 실패");
    } else if (event.type === "tool.requested") {
      const label = toolLabels[event.tool] || event.tool;
      const input = event.inputs?.query ?? event.inputs?.product_id;
      calls.set(event.call_id, executionRow(input ? `${label} · ${input}` : label, "tool"));
    } else if (event.type === "tool.responded") {
      finishExecutionRow(calls.get(event.call_id), event, toolFailure(event));
    }
  }
}

async function loadExecution(result) {
  status("execution-status", "실행 기록을 불러오는 중…");
  try {
    const path = `/api/logs/${encodeURIComponent(result.session_id)}?run_id=${encodeURIComponent(result.run_id)}`;
    const log = await request(path);
    renderExecution(log.events);
    status("execution-status", "최근 코디 요청");
  } catch {
    status("execution-status", "이번 요청의 실행 기록을 불러오지 못했습니다.", true);
  }
}

function schedule(plan) {
  const time = [plan.start_time, plan.end_time].filter(Boolean).join("–");
  return [plan.date, time, plan.place].filter(Boolean).join(" · ");
}

function overlaps(id, plans) {
  const list = byId(id);
  list.replaceChildren();
  list.hidden = !plans.length;
  for (const plan of plans) {
    const item = document.createElement("li");
    item.textContent = schedule(plan) + " · " + Object.values(plan.product_titles).join(", ");
    list.append(item);
  }
}

function addMessage(label, text, kind) {
  byId("chat-empty").hidden = true;
  const article = document.createElement("article");
  article.className = `message ${kind}`;
  const heading = document.createElement("h2");
  heading.textContent = label;
  const content = document.createElement("div");
  content.className = "answer";
  appendAnswer(content, text);
  article.append(heading, content);
  byId("messages").append(article);
  byId("messages").scrollTop = byId("messages").scrollHeight;
}

function appendAnswer(container, text) {
  container.replaceChildren();
  for (const part of (text || "").split(/(https?:\/\/[^\s]+)/g)) {
    if (/^https?:\/\//.test(part)) {
      const link = document.createElement("a");
      link.href = part;
      link.textContent = part;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      container.append(link);
    } else {
      container.append(document.createTextNode(part));
    }
  }
}

function renderConditions(result) {
  const list = byId("conditions-list");
  list.replaceChildren();
  const conditions = result?.conditions || {};
  const entries = [
    ["방문 날짜", conditions.date], ["시각", conditions.time], ["장소", conditions.place],
    ["방문 목적", conditions.purpose], ["스타일", conditions.style],
    ["예산", conditions.budget == null ? null : won.format(conditions.budget)],
    ["제외 조건", conditions.exclusions?.join(", ")],
  ].filter(([, value]) => value);
  for (const [label, value] of entries) {
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    list.append(term, description);
  }
  byId("conditions-empty").hidden = Boolean(entries.length);
  list.hidden = !entries.length;
  byId("save-form").hidden = !result?.can_save;
  byId("save-end").value = "";
  byId("save-end").disabled = !conditions.time;
  status("save-status");
  overlaps("save-overlaps", []);
}

function chatBusy(busy) {
  byId("send").disabled = busy;
  byId("new-chat").disabled = busy;
  byId("save-form").querySelector("button").disabled = busy;
}

byId("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const field = byId("message");
  const message = field.value.trim();
  if (!message || byId("send").disabled) return;
  chatBusy(true);
  state.latest = null;
  byId("save-form").hidden = true;
  status("save-status");
  overlaps("save-overlaps", []);
  field.value = "";
  addMessage("나", message, "user");
  status("chat-status", "코디를 확인하고 있어요…");
  byId("execution-list").replaceChildren();
  status("execution-status", "코디 요청을 처리 중입니다…");
  try {
    const result = await request("/api/chat", "POST", { session_id: state.sessionId, message });
    state.sessionId = result.session_id;
    state.latest = result;
    addMessage("AI 코디 플래너", result.answer, "assistant");
    renderConditions(result);
    status("chat-status");
    await loadExecution(result);
  } catch (error) {
    status("chat-status", error.message, true);
    status("execution-status", error.message, true);
    if (!field.value) field.value = message;
  } finally {
    chatBusy(false);
    if (location.hash !== "#plans") field.focus();
  }
});

document.querySelectorAll(".example").forEach((button) => {
  button.addEventListener("click", () => {
    byId("message").value = button.textContent.trim();
    byId("message").focus();
  });
});

byId("new-chat").addEventListener("click", () => {
  state.sessionId = null;
  state.latest = null;
  byId("messages").querySelectorAll(".message").forEach((message) => message.remove());
  byId("chat-empty").hidden = false;
  byId("message").value = "";
  renderConditions(null);
  status("chat-status");
  byId("execution-list").replaceChildren();
  status("execution-status", "코디 요청을 보내면 실행 과정이 표시됩니다.");
  byId("message").focus();
});

byId("save-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.latest?.can_save || byId("send").disabled) return;
  const { session_id, run_id } = state.latest;
  chatBusy(true);
  status("save-status", "저장 중…");
  overlaps("save-overlaps", []);
  try {
    const result = await request("/api/plans", "POST", { session_id, run_id, end_time: byId("save-end").value || null });
    status("save-status", result.overlaps.length ? "계획을 저장했습니다. 겹치는 일정이 있어요." : "계획을 저장했습니다.");
    overlaps("save-overlaps", result.overlaps);
    if (location.hash === "#plans") await loadPlans();
  } catch (error) {
    status("save-status", error.message, true);
  } finally {
    chatBusy(false);
  }
});

function displayPlan(plan) {
  const content = byId("plan-content");
  byId("detail-empty").hidden = Boolean(plan);
  content.hidden = !plan;
  if (!plan) return;
  const form = byId("edit-form");
  for (const name of ["date", "place", "start_time", "end_time"]) {
    form.elements.namedItem(name).value = plan[name] || "";
  }
  const products = byId("plan-products");
  products.replaceChildren();
  for (const [category, product] of Object.entries(plan.products)) {
    const item = document.createElement("li");
    const type = { top: "상의", bottom: "하의" }[category] || category;
    const amount = product.comparison_basis === "총액" ? product.total : product.price;
    const basis = product.comparison_basis === "총액" ? "배송비 포함" : "배송비 미확인";
    item.textContent = [type, product.title, product.seller, amount == null ? null : `${won.format(amount)} (${basis})`]
      .filter(Boolean).join(" · ");
    products.append(item);
  }
  byId("plan-created").textContent = `저장 시각 · ${timestamp.format(new Date(plan.created_at))}`;
  byId("original").hidden = !plan.answer;
  byId("original").open = false;
  appendAnswer(byId("plan-answer"), plan.answer);
}

function markSelection() {
  byId("plan-list").querySelectorAll("button").forEach((button) => {
    button.setAttribute("aria-pressed", String(Number(button.dataset.planId) === state.planId));
  });
}

async function loadPlans() {
  const version = ++state.listVersion;
  try {
    const plans = await request("/api/plans");
    if (version !== state.listVersion) return;
    const list = byId("plan-list");
    list.replaceChildren();
    byId("plans-empty").hidden = Boolean(plans.length);
    for (const plan of plans) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.planId = String(plan.id);
      const title = document.createElement("strong");
      title.textContent = Object.values(plan.product_titles).join(" + ");
      const when = document.createElement("span");
      when.textContent = schedule(plan);
      button.append(title, when);
      button.addEventListener("click", () => loadPlan(plan.id));
      item.append(button);
      list.append(item);
    }
    if (!plans.some((plan) => plan.id === state.planId)) {
      state.planId = null;
      ++state.detailVersion;
      displayPlan(null);
    }
    markSelection();
  } catch (error) {
    if (version === state.listVersion) status("plans-status", error.message, true);
  }
}

async function loadPlan(id) {
  const version = ++state.detailVersion;
  state.planId = id;
  markSelection();
  displayPlan(null);
  overlaps("edit-overlaps", []);
  status("plans-status", "계획을 불러오는 중…");
  try {
    const plan = await request(`/api/plans/${id}`);
    if (version !== state.detailVersion) return;
    displayPlan(plan);
    status("plans-status");
  } catch (error) {
    if (version !== state.detailVersion) return;
    state.planId = null;
    markSelection();
    status("plans-status", error.message, true);
  }
}

function planBusy(busy) {
  byId("edit-form").querySelectorAll("button").forEach((button) => { button.disabled = busy; });
}

byId("edit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const planId = state.planId;
  if (planId == null || byId("delete-plan").disabled) return;
  const data = Object.fromEntries(new FormData(event.currentTarget));
  for (const key of Object.keys(data)) data[key] = data[key].trim() || null;
  planBusy(true);
  status("plans-status", "변경을 저장하는 중…");
  try {
    const result = await request(`/api/plans/${planId}`, "PATCH", data);
    if (state.planId === planId) {
      displayPlan(result.plan);
      status("plans-status", result.overlaps.length ? "계획을 수정했습니다. 겹치는 일정이 있어요." : "계획을 수정했습니다.");
      overlaps("edit-overlaps", result.overlaps);
    }
    await loadPlans();
  } catch (error) {
    if (state.planId === planId) status("plans-status", error.message, true);
  } finally {
    planBusy(false);
  }
});

byId("delete-plan").addEventListener("click", async () => {
  const planId = state.planId;
  if (planId == null || !window.confirm("선택한 계획을 삭제할까요?")) return;
  planBusy(true);
  try {
    await request(`/api/plans/${planId}`, "DELETE");
    if (state.planId === planId) {
      state.planId = null;
      ++state.detailVersion;
      displayPlan(null);
      status("plans-status", "계획을 삭제했습니다.");
    }
    await loadPlans();
  } catch (error) {
    if (state.planId === planId) status("plans-status", error.message, true);
  } finally {
    planBusy(false);
  }
});

function showPage() {
  const plans = location.hash === "#plans";
  byId("chat").hidden = plans;
  byId("plans").hidden = !plans;
  byId(plans ? "chat-link" : "plans-link").removeAttribute("aria-current");
  byId(plans ? "plans-link" : "chat-link").setAttribute("aria-current", "page");
  if (plans) loadPlans();
}

window.addEventListener("hashchange", showPage);
showPage();
