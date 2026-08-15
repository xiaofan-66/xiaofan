import { api } from "./api.js";

const ACTIVE_KNOWLEDGE_BASE_KEY = "rag-learning-assistant.active-knowledge-base";
const NEW_CONVERSATION_MARKER = "__new_conversation__";

const state = {
  knowledgeBases: [],
  documents: [],
  conversations: [],
  selectedKnowledgeBaseId: "default",
  selectedDocumentIds: new Set(),
  conversationId: null,
  busy: false,
  settings: null,
};

const elements = {
  knowledgeBaseSelect: document.getElementById("knowledge-base-select"),
  createKbButton: document.getElementById("create-kb-button"),
  conversationCount: document.getElementById("conversation-count"),
  conversationList: document.getElementById("conversation-list"),
  sidebarNewChatButton: document.getElementById("sidebar-new-chat-button"),
  documentCount: document.getElementById("document-count"),
  fileInput: document.getElementById("file-input"),
  uploadZone: document.getElementById("upload-zone"),
  uploadProgress: document.getElementById("upload-progress"),
  documentList: document.getElementById("document-list"),
  clearScopeButton: document.getElementById("clear-scope-button"),
  settingsButton: document.getElementById("settings-button"),
  runtimeDot: document.getElementById("runtime-dot"),
  runtimeText: document.getElementById("runtime-text"),
  scopeLabel: document.getElementById("scope-label"),
  chatTitle: document.getElementById("chat-title"),
  modelBadge: document.getElementById("model-badge"),
  newChatButton: document.getElementById("new-chat-button"),
  messages: document.getElementById("messages"),
  chatForm: document.getElementById("chat-form"),
  questionInput: document.getElementById("question-input"),
  sendButton: document.getElementById("send-button"),
  settingsDialog: document.getElementById("settings-dialog"),
  settingsForm: document.getElementById("settings-form"),
  llmBaseUrl: document.getElementById("llm-base-url"),
  llmModel: document.getElementById("llm-model"),
  llmApiKey: document.getElementById("llm-api-key"),
  apiKeyHint: document.getElementById("api-key-hint"),
  ocrBaseUrl: document.getElementById("ocr-base-url"),
  ocrModel: document.getElementById("ocr-model"),
  ocrApiKey: document.getElementById("ocr-api-key"),
  ocrApiKeyHint: document.getElementById("ocr-api-key-hint"),
  embeddingProvider: document.getElementById("embedding-provider"),
  embeddingModel: document.getElementById("embedding-model"),
  embeddingDimension: document.getElementById("embedding-dimension"),
  topK: document.getElementById("top-k"),
  scoreThreshold: document.getElementById("score-threshold"),
  thresholdValue: document.getElementById("threshold-value"),
  knowledgeBaseDialog: document.getElementById("knowledge-base-dialog"),
  knowledgeBaseForm: document.getElementById("knowledge-base-form"),
  knowledgeBaseName: document.getElementById("knowledge-base-name"),
  knowledgeBaseDescription: document.getElementById("knowledge-base-description"),
  toast: document.getElementById("toast"),
};

let toastTimer;

function toast(message, error = false) {
  clearTimeout(toastTimer);
  elements.toast.textContent = message;
  elements.toast.classList.toggle("error", error);
  elements.toast.classList.remove("hidden");
  toastTimer = setTimeout(() => elements.toast.classList.add("hidden"), 4200);
}

function setBusy(value) {
  state.busy = value;
  elements.sendButton.disabled = value;
  elements.questionInput.disabled = value;
}

function conversationStorageKey(knowledgeBaseId = state.selectedKnowledgeBaseId) {
  return `rag-learning-assistant.active-conversation.${knowledgeBaseId}`;
}

function readStoredValue(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStoredValue(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // The app still works when browser storage is unavailable.
  }
}

function rememberKnowledgeBase() {
  writeStoredValue(ACTIVE_KNOWLEDGE_BASE_KEY, state.selectedKnowledgeBaseId);
}

function rememberConversation(conversationId) {
  writeStoredValue(conversationStorageKey(), conversationId || NEW_CONVERSATION_MARKER);
}

function rememberedConversation() {
  const raw = readStoredValue(conversationStorageKey());
  if (raw === null) return { found: false, id: null };
  return { found: true, id: raw === NEW_CONVERSATION_MARKER ? null : raw };
}

function formatConversationTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  if (date.toDateString() === now.toDateString()) {
    return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" });
}

function renderConversations() {
  elements.conversationList.replaceChildren();
  elements.conversationCount.textContent = `${state.conversations.length} 个`;
  if (!state.conversations.length) {
    const empty = document.createElement("div");
    empty.className = "empty-list";
    empty.textContent = "还没有会话，发送问题后会自动保存。";
    elements.conversationList.append(empty);
    return;
  }
  for (const item of state.conversations) {
    const card = document.createElement("div");
    card.className = "conversation-card";
    card.classList.toggle("active", item.id === state.conversationId);

    const select = document.createElement("button");
    select.type = "button";
    select.className = "conversation-select";
    select.title = item.title;
    const title = document.createElement("span");
    title.className = "conversation-title";
    title.textContent = item.title || "未命名会话";
    const meta = document.createElement("span");
    meta.className = "conversation-meta";
    const time = formatConversationTime(item.updated_at);
    const rounds = Math.ceil((item.message_count || 0) / 2);
    meta.textContent = [`${rounds} 轮`, time].filter(Boolean).join(" · ");
    select.append(title, meta);
    select.addEventListener("click", () => openConversation(item));

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "mini-button danger conversation-delete";
    remove.textContent = "×";
    remove.title = "删除会话";
    remove.setAttribute("aria-label", `删除会话：${item.title}`);
    remove.addEventListener("click", () => deleteConversation(item));
    card.append(select, remove);
    elements.conversationList.append(card);
  }
}

function statusLabel(documentItem) {
  if (documentItem.needs_reindex) return ["需要重新索引", "status-processing"];
  if (documentItem.status === "ready") return ["已索引", "status-ready"];
  if (documentItem.status === "error") return ["处理失败", "status-error"];
  return ["处理中", "status-processing"];
}

function formatBytes(value) {
  if (!Number.isFinite(value)) return "";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}

function renderKnowledgeBases() {
  elements.knowledgeBaseSelect.replaceChildren();
  for (const item of state.knowledgeBases) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = `${item.name} (${item.document_count || 0})`;
    option.selected = item.id === state.selectedKnowledgeBaseId;
    elements.knowledgeBaseSelect.append(option);
  }
}

function renderDocuments() {
  elements.documentList.replaceChildren();
  elements.documentCount.textContent = `${state.documents.length} 个`;
  if (!state.documents.length) {
    const empty = document.createElement("div");
    empty.className = "empty-list";
    empty.textContent = "还没有资料。上传 PDF、Markdown 或 TXT 后即可开始提问。";
    elements.documentList.append(empty);
    updateScopeLabel();
    return;
  }

  for (const item of state.documents) {
    const card = document.createElement("div");
    card.className = "document-card";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.disabled = item.status !== "ready" || item.needs_reindex;
    checkbox.checked = state.selectedDocumentIds.has(item.id);
    checkbox.title = "限定问答范围";
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) state.selectedDocumentIds.add(item.id);
      else state.selectedDocumentIds.delete(item.id);
      updateScopeLabel();
    });

    const info = document.createElement("div");
    const title = document.createElement("div");
    title.className = "document-title";
    title.textContent = item.filename;
    title.title = item.filename;
    const [label, className] = statusLabel(item);
    const meta = document.createElement("div");
    meta.className = "document-meta";
    const parts = [item.file_type?.toUpperCase(), label, formatBytes(item.size_bytes)];
    if (item.page_count) parts.push(`${item.page_count} 页`);
    if (item.chunk_count) parts.push(`${item.chunk_count} 段`);
    meta.textContent = parts.filter(Boolean).join(" · ");
    meta.classList.add(className);
    if (item.error_message) meta.title = item.error_message;
    info.append(title, meta);

    const actions = document.createElement("div");
    actions.className = "document-actions";
    const open = document.createElement("button");
    open.className = "mini-button";
    open.textContent = "↗";
    open.title = "打开原文件";
    open.addEventListener("click", () => window.open(`/api/documents/${encodeURIComponent(item.id)}/file`, "_blank", "noopener"));
    actions.append(open);
    if (item.status === "error" || item.needs_reindex) {
      const reindex = document.createElement("button");
      reindex.className = "mini-button";
      reindex.textContent = "↻";
      reindex.title = "重新索引";
      reindex.addEventListener("click", () => reindexDocument(item.id));
      actions.append(reindex);
    }
    const remove = document.createElement("button");
    remove.className = "mini-button danger";
    remove.textContent = "×";
    remove.title = "删除资料";
    remove.addEventListener("click", () => deleteDocument(item));
    actions.append(remove);

    card.append(checkbox, info, actions);
    elements.documentList.append(card);
  }
  updateScopeLabel();
}

function updateScopeLabel() {
  const selected = state.selectedDocumentIds.size;
  elements.scopeLabel.textContent = selected ? `当前仅检索选中的 ${selected} 份资料` : "当前检索整个资料库";
}

async function loadKnowledgeBases() {
  const result = await api.knowledgeBases();
  state.knowledgeBases = result.items;
  if (!state.knowledgeBases.some((item) => item.id === state.selectedKnowledgeBaseId)) {
    state.selectedKnowledgeBaseId = state.knowledgeBases[0]?.id || "default";
  }
  rememberKnowledgeBase();
  renderKnowledgeBases();
}

async function loadDocuments() {
  const result = await api.documents(state.selectedKnowledgeBaseId);
  state.documents = result.items;
  const available = new Set(state.documents.map((item) => item.id));
  state.selectedDocumentIds = new Set([...state.selectedDocumentIds].filter((id) => available.has(id)));
  renderDocuments();
}

async function loadConversations({ restore = false } = {}) {
  const result = await api.conversations(state.selectedKnowledgeBaseId);
  state.conversations = result.items;
  const available = new Set(state.conversations.map((item) => item.id));
  if (state.conversationId && !available.has(state.conversationId)) state.conversationId = null;
  renderConversations();
  if (!restore) return;

  const remembered = rememberedConversation();
  if (remembered.found && remembered.id === null) {
    showNewConversation({ persist: false });
    return;
  }
  const target = remembered.id
    ? state.conversations.find((item) => item.id === remembered.id)
    : state.conversations[0];
  if (target) {
    await openConversation(target, { quiet: true });
  } else {
    showNewConversation({ persist: false });
  }
}

async function loadSettings() {
  state.settings = await api.settings();
  elements.llmBaseUrl.value = state.settings.llm_base_url || "";
  elements.llmModel.value = state.settings.llm_model || "";
  elements.llmApiKey.value = "";
  elements.apiKeyHint.textContent = state.settings.has_api_key ? `已配置：${state.settings.masked_api_key}` : "尚未配置";
  elements.ocrBaseUrl.value = state.settings.ocr_base_url || "";
  elements.ocrModel.value = state.settings.ocr_model || "";
  elements.ocrApiKey.value = "";
  elements.ocrApiKeyHint.textContent = state.settings.has_ocr_api_key ? `已配置：${state.settings.masked_ocr_api_key}` : "尚未配置";
  elements.embeddingProvider.value = state.settings.embedding_provider;
  elements.embeddingModel.value = state.settings.embedding_model;
  elements.embeddingDimension.value = state.settings.embedding_dimension;
  elements.topK.value = state.settings.top_k;
  elements.scoreThreshold.value = state.settings.score_threshold;
  elements.thresholdValue.textContent = Number(state.settings.score_threshold).toFixed(2);
  elements.modelBadge.textContent = state.settings.llm_ready ? state.settings.llm_model : "检索摘录模式";
}

function showNewConversation({ persist = true } = {}) {
  state.conversationId = null;
  if (persist) rememberConversation(null);
  elements.chatTitle.textContent = "与资料对话";
  elements.messages.replaceChildren();
  const card = document.createElement("section");
  card.className = "welcome-card";
  card.id = "welcome";
  const mark = document.createElement("div");
  mark.className = "welcome-mark";
  mark.textContent = "◎";
  const title = document.createElement("h2");
  title.textContent = "新对话已准备好";
  const text = document.createElement("p");
  text.textContent = "发送第一条问题后，会话会自动保存到左侧列表。";
  card.append(mark, title, text);
  elements.messages.append(card);
  renderConversations();
  elements.questionInput.focus();
}

async function openConversation(item, { quiet = false } = {}) {
  if (state.busy) {
    if (!quiet) toast("请等待当前操作完成");
    return;
  }
  state.conversationId = item.id;
  rememberConversation(item.id);
  elements.chatTitle.textContent = item.title || "历史会话";
  renderConversations();
  elements.messages.replaceChildren();
  const loading = document.createElement("div");
  loading.className = "empty-list";
  loading.textContent = "正在加载会话…";
  elements.messages.append(loading);
  setBusy(true);
  try {
    const result = await api.conversationMessages(item.id);
    elements.messages.replaceChildren();
    for (const message of result.items) {
      if (message.role === "user" || message.role === "assistant") {
        appendMessage(message.role, message.content, message.citations || []);
      }
    }
    if (!result.items.length) {
      const empty = document.createElement("div");
      empty.className = "empty-list";
      empty.textContent = "这个会话还没有消息。";
      elements.messages.append(empty);
    }
    elements.messages.scrollTop = elements.messages.scrollHeight;
  } catch (error) {
    showNewConversation();
    await loadConversations().catch(() => {});
    if (!quiet) toast(error.message, true);
  } finally {
    setBusy(false);
  }
}

function removeWelcome() {
  document.getElementById("welcome")?.remove();
}

function appendMessage(role, text, citations = []) {
  removeWelcome();
  const message = document.createElement("article");
  message.className = `message ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  if (role === "assistant") {
    const label = document.createElement("div");
    label.className = "assistant-label";
    label.textContent = "资料助手";
    const answer = document.createElement("div");
    answer.className = "answer-text";
    answer.textContent = text;
    bubble.append(label, answer);
    if (citations.length) bubble.append(renderCitations(citations));
  } else {
    bubble.textContent = text;
  }
  message.append(bubble);
  elements.messages.append(message);
  elements.messages.scrollTop = elements.messages.scrollHeight;
  return message;
}

function renderCitations(citations) {
  const container = document.createElement("div");
  container.className = "citations";
  for (const item of citations) {
    const detail = document.createElement("details");
    detail.className = "citation";
    const summary = document.createElement("summary");
    const index = document.createElement("span");
    index.className = "citation-index";
    index.textContent = item.citation_id;
    const name = document.createElement("span");
    name.className = "citation-name";
    name.textContent = item.filename;
    const location = document.createElement("span");
    location.className = "citation-location";
    location.textContent = item.page_number ? `第 ${item.page_number} 页` : (item.section_title || "资料片段");
    const score = document.createElement("span");
    score.className = "citation-score";
    score.textContent = Number(item.score).toFixed(3);
    summary.append(index, name, location, score);

    const body = document.createElement("div");
    body.className = "citation-body";
    const snippet = document.createElement("div");
    snippet.textContent = item.snippet;
    const link = document.createElement("a");
    link.className = "citation-link";
    link.href = `/api/documents/${encodeURIComponent(item.document_id)}/file`;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "打开原文件 ↗";
    body.append(snippet, link);
    detail.append(summary, body);
    container.append(detail);
  }
  return container;
}

function appendTyping() {
  removeWelcome();
  const message = document.createElement("article");
  message.className = "message assistant";
  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  const label = document.createElement("div");
  label.className = "assistant-label";
  label.textContent = "正在检索资料";
  const typing = document.createElement("div");
  typing.className = "typing";
  typing.append(document.createElement("span"), document.createElement("span"), document.createElement("span"));
  bubble.append(label, typing);
  message.append(bubble);
  elements.messages.append(message);
  elements.messages.scrollTop = elements.messages.scrollHeight;
  return message;
}

async function sendQuestion(question) {
  const normalized = question.trim();
  if (!normalized || state.busy) return;
  const creatingConversation = !state.conversationId;
  appendMessage("user", normalized);
  elements.questionInput.value = "";
  resizeComposer();
  const typing = appendTyping();
  setBusy(true);
  try {
    const result = await api.chat({
      question: normalized,
      knowledge_base_id: state.selectedKnowledgeBaseId,
      document_ids: state.selectedDocumentIds.size ? [...state.selectedDocumentIds] : null,
      conversation_id: state.conversationId,
    });
    state.conversationId = result.conversation_id;
    rememberConversation(result.conversation_id);
    if (creatingConversation) elements.chatTitle.textContent = normalized.slice(0, 60);
    typing.remove();
    appendMessage("assistant", result.answer, result.citations || []);
    loadConversations().catch(() => {});
  } catch (error) {
    typing.remove();
    appendMessage("assistant", `请求失败：${error.message}`);
    toast(error.message, true);
    loadConversations().catch(() => {});
  } finally {
    setBusy(false);
    elements.questionInput.focus();
  }
}

async function uploadFiles(files) {
  if (!files?.length) return;
  elements.uploadProgress.classList.remove("hidden");
  try {
    const result = await api.upload(files, state.selectedKnowledgeBaseId);
    const successCount = result.items?.length || 0;
    const errors = result.errors || [];
    if (successCount) toast(`已完成 ${successCount} 份资料的索引`);
    if (errors.length) toast(errors.map((item) => `${item.filename}: ${item.message}`).join("；"), true);
    await Promise.all([loadDocuments(), loadKnowledgeBases()]);
  } catch (error) {
    toast(error.message, true);
    await loadDocuments().catch(() => {});
  } finally {
    elements.uploadProgress.classList.add("hidden");
    elements.fileInput.value = "";
  }
}

async function deleteDocument(item) {
  if (!window.confirm(`确定删除“${item.filename}”吗？对应索引也会被删除。`)) return;
  try {
    await api.deleteDocument(item.id);
    state.selectedDocumentIds.delete(item.id);
    await Promise.all([loadDocuments(), loadKnowledgeBases()]);
    toast("资料已删除");
  } catch (error) {
    toast(error.message, true);
  }
}

async function deleteConversation(item) {
  if (!window.confirm(`确定删除会话“${item.title}”吗？其中的消息和引用会一起删除。`)) return;
  try {
    await api.deleteConversation(item.id);
    if (state.conversationId === item.id) showNewConversation();
    await loadConversations();
    toast("会话已删除");
  } catch (error) {
    toast(error.message, true);
  }
}

async function reindexDocument(documentId) {
  toast("正在重新索引，请稍候…");
  try {
    await api.reindexDocument(documentId);
    await loadDocuments();
    toast("重新索引完成");
  } catch (error) {
    await loadDocuments();
    toast(error.message, true);
  }
}

function resizeComposer() {
  elements.questionInput.style.height = "auto";
  elements.questionInput.style.height = `${Math.min(elements.questionInput.scrollHeight, 160)}px`;
}

function wireEvents() {
  elements.knowledgeBaseSelect.addEventListener("change", async () => {
    state.selectedKnowledgeBaseId = elements.knowledgeBaseSelect.value;
    rememberKnowledgeBase();
    state.selectedDocumentIds.clear();
    showNewConversation({ persist: false });
    await Promise.all([loadDocuments(), loadConversations({ restore: true })]);
  });
  elements.createKbButton.addEventListener("click", () => elements.knowledgeBaseDialog.showModal());
  elements.settingsButton.addEventListener("click", () => elements.settingsDialog.showModal());
  document.querySelectorAll(".close-dialog").forEach((button) => button.addEventListener("click", () => button.closest("dialog").close()));

  elements.fileInput.addEventListener("change", () => uploadFiles(elements.fileInput.files));
  for (const eventName of ["dragenter", "dragover"]) {
    elements.uploadZone.addEventListener(eventName, (event) => {
      event.preventDefault();
      elements.uploadZone.classList.add("dragging");
    });
  }
  for (const eventName of ["dragleave", "drop"]) {
    elements.uploadZone.addEventListener(eventName, (event) => {
      event.preventDefault();
      elements.uploadZone.classList.remove("dragging");
    });
  }
  elements.uploadZone.addEventListener("drop", (event) => uploadFiles(event.dataTransfer.files));
  elements.clearScopeButton.addEventListener("click", () => {
    state.selectedDocumentIds.clear();
    renderDocuments();
  });

  elements.chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    sendQuestion(elements.questionInput.value);
  });
  elements.questionInput.addEventListener("input", resizeComposer);
  elements.questionInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      elements.chatForm.requestSubmit();
    }
  });
  document.querySelectorAll(".suggestion").forEach((button) => button.addEventListener("click", () => sendQuestion(button.dataset.question)));
  const startNewConversation = () => {
    if (state.busy) {
      toast("请等待当前操作完成");
      return;
    }
    showNewConversation();
  };
  elements.newChatButton.addEventListener("click", startNewConversation);
  elements.sidebarNewChatButton.addEventListener("click", startNewConversation);

  elements.scoreThreshold.addEventListener("input", () => {
    elements.thresholdValue.textContent = Number(elements.scoreThreshold.value).toFixed(2);
  });
  elements.settingsForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      llm_base_url: elements.llmBaseUrl.value.trim(),
      llm_model: elements.llmModel.value.trim(),
      ocr_base_url: elements.ocrBaseUrl.value.trim(),
      ocr_model: elements.ocrModel.value.trim(),
      embedding_provider: elements.embeddingProvider.value,
      embedding_model: elements.embeddingModel.value.trim(),
      embedding_dimension: Number(elements.embeddingDimension.value),
      top_k: Number(elements.topK.value),
      score_threshold: Number(elements.scoreThreshold.value),
    };
    if (elements.llmApiKey.value.trim()) payload.llm_api_key = elements.llmApiKey.value.trim();
    if (elements.ocrApiKey.value.trim()) payload.ocr_api_key = elements.ocrApiKey.value.trim();
    try {
      const result = await api.saveSettings(payload);
      state.settings = result.settings;
      elements.settingsDialog.close();
      await Promise.all([loadSettings(), loadDocuments()]);
      if (result.reindex_required) {
        toast("设置已保存；Embedding 设置已变化，请重新索引资料");
      } else if (result.ocr_settings_changed) {
        toast("OCR 设置已保存；之前处理失败的扫描资料可以点击重新索引");
      } else {
        toast("设置已保存");
      }
    } catch (error) {
      toast(error.message, true);
    }
  });

  elements.knowledgeBaseForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await api.createKnowledgeBase({
        name: elements.knowledgeBaseName.value.trim(),
        description: elements.knowledgeBaseDescription.value.trim(),
      });
      state.selectedKnowledgeBaseId = result.item.id;
      rememberKnowledgeBase();
      state.selectedDocumentIds.clear();
      showNewConversation();
      elements.knowledgeBaseDialog.close();
      elements.knowledgeBaseForm.reset();
      await Promise.all([loadKnowledgeBases(), loadDocuments(), loadConversations()]);
      toast("资料库已创建");
    } catch (error) {
      toast(error.message, true);
    }
  });
}

async function initialize() {
  wireEvents();
  try {
    const health = await api.health();
    elements.runtimeDot.classList.add("ok");
    elements.runtimeText.textContent = `${health.database.ready_documents} 份资料 · ${health.database.chunks} 个片段`;
    state.selectedKnowledgeBaseId = readStoredValue(ACTIVE_KNOWLEDGE_BASE_KEY) || "default";
    await Promise.all([loadSettings(), loadKnowledgeBases()]);
    await Promise.all([loadDocuments(), loadConversations({ restore: true })]);
  } catch (error) {
    elements.runtimeText.textContent = "服务未就绪";
    toast(error.message, true);
  }
}

initialize();
