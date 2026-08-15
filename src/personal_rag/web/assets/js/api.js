async function parseResponse(response) {
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : { message: await response.text() };
  if (!response.ok) {
    const detail = payload.detail || payload.message || payload.errors?.map((item) => item.message).join("；") || `请求失败 (${response.status})`;
    throw new Error(detail);
  }
  return payload;
}

async function request(path, options = {}) {
  const response = await fetch(path, options);
  return parseResponse(response);
}

export const api = {
  health: () => request("/health/ready"),
  settings: () => request("/api/settings/status"),
  saveSettings: (payload) => request("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }),
  knowledgeBases: () => request("/api/knowledge-bases"),
  createKnowledgeBase: (payload) => request("/api/knowledge-bases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }),
  documents: (knowledgeBaseId) => request(`/api/documents?knowledge_base_id=${encodeURIComponent(knowledgeBaseId)}`),
  upload: (files, knowledgeBaseId) => {
    const form = new FormData();
    for (const file of files) form.append("files", file);
    form.append("knowledge_base_id", knowledgeBaseId);
    return request("/api/documents/upload", { method: "POST", body: form });
  },
  deleteDocument: (documentId) => request(`/api/documents/${encodeURIComponent(documentId)}`, { method: "DELETE" }),
  reindexDocument: (documentId) => request(`/api/documents/${encodeURIComponent(documentId)}/reindex`, { method: "POST" }),
  conversations: (knowledgeBaseId) => request(`/api/conversations?knowledge_base_id=${encodeURIComponent(knowledgeBaseId)}`),
  conversationMessages: (conversationId) => request(`/api/conversations/${encodeURIComponent(conversationId)}/messages`),
  deleteConversation: (conversationId) => request(`/api/conversations/${encodeURIComponent(conversationId)}`, { method: "DELETE" }),
  chat: (payload) => request("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }),
};
