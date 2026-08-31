import { expect, test } from "@playwright/test";

test("project, library, refusal, general knowledge, and note flow", async ({ page }, testInfo) => {
  let projects: Array<Record<string, unknown>> = [];
  let sessions: Array<Record<string, unknown>> = [];
  let messages: Array<Record<string, unknown>> = [];
  let notes: Array<Record<string, unknown>> = [];
  const projectId = "8c64bd9a-bd84-42c5-a7d1-c84bd9ae4571";
  const documentId = "33333333-3333-4333-8333-333333333333";
  const sessionId = "22222222-2222-4222-8222-222222222222";
  const timestamp = new Date().toISOString();

  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const body = route.request().postDataJSON?.() || {};
    if (url.pathname === "/api/v1/auth/me" && method === "GET") return route.fulfill({ json: { id: "11111111-1111-4111-8111-111111111111", email: "admin@example.com", is_admin: true, is_active: true } });
    if (url.pathname === "/api/v1/projects" && method === "GET") return route.fulfill({ json: { items: projects, total: projects.length } });
    if (url.pathname === "/api/v1/projects" && method === "POST") {
      const project = { id: projectId, name: body.name, description: null, status: "active", created_at: timestamp, updated_at: timestamp };
      projects = [project];
      return route.fulfill({ status: 201, json: project });
    }
    if (url.pathname.endsWith("/documents") && method === "GET") return route.fulfill({ json: { items: [{ id: documentId, project_id: projectId, original_filename: "A-very-long-source-document-name-for-responsive-verification.pdf", mime_type: "application/pdf", document_type: "pdf", file_size_bytes: 2048, page_count: 4, processing_status: "completed", active_job: null, created_at: timestamp, updated_at: timestamp }], total: 1 } });
    if (url.pathname.endsWith("/chat/sessions") && method === "GET") return route.fulfill({ json: { items: sessions, total: sessions.length } });
    if (url.pathname.endsWith("/chat/sessions") && method === "POST") {
      const session = { id: sessionId, project_id: projectId, title: body.title || "Study", created_at: timestamp, updated_at: timestamp };
      sessions = [session];
      return route.fulfill({ status: 201, json: session });
    }
    if (url.pathname.endsWith(`/chat/sessions/${sessionId}/messages`) && method === "GET") return route.fulfill({ json: { items: messages, total: messages.length } });
    if (url.pathname.endsWith(`/chat/sessions/${sessionId}/messages`) && method === "POST") {
      const user = { id: `user-${messages.length}`, session_id: sessionId, role: "user", content: body.question, answer_mode: null, retrieval_status: null, citations: [], created_at: timestamp };
      const general = body.answer_mode === "general_knowledge";
      const assistant = { id: general ? "general-answer" : "grounded-answer", session_id: sessionId, role: "assistant", content: general ? "General knowledge answer" : "Insufficient evidence to answer from this project's documents.", answer_mode: body.answer_mode, retrieval_status: general ? "not_applicable" : "insufficient", citations: [], created_at: timestamp };
      messages = [...messages, user, assistant];
      return route.fulfill({ json: { message_id: assistant.id, session_id: sessionId, content: assistant.content, answer_mode: assistant.answer_mode, retrieval_status: assistant.retrieval_status, citations: [] } });
    }
    if (url.pathname.endsWith("/agent/run") && method === "POST") {
      const user = { id: "agent-user", session_id: sessionId, role: "user", content: body.goal, answer_mode: null, retrieval_status: null, citations: [], created_at: timestamp };
      const assistant = { id: "agent-practice", session_id: sessionId, role: "assistant", content: "1. Evidence-backed practice question [S1]", answer_mode: "knowledge_base", retrieval_status: "sufficient", citations: [{ source_token: "S1", document_id: documentId, chunk_id: "44444444-4444-4444-8444-444444444444", document_filename: "A-very-long-source-document-name-for-responsive-verification.pdf", page_number: 2, char_start: 0, char_end: 20 }], created_at: timestamp };
      messages = [...messages, user, assistant];
      return route.fulfill({ json: { status: "completed", plan: { goal: body.goal, intent: "practice", max_steps: 3, requires_user_confirmation: false, steps: [{ id: "retrieve", tool: "retrieve_knowledge", purpose: "Find evidence", requires_evidence: true, depends_on: [] }, { id: "draft", tool: "draft_practice", purpose: "Draft exercises", requires_evidence: true, depends_on: ["retrieve"] }, { id: "check", tool: "check_grounding", purpose: "Check grounding", requires_evidence: true, depends_on: ["draft"] }] }, results: [{ step_id: "retrieve", status: "succeeded", output: { count: 1 }, error: null }, { step_id: "draft", status: "succeeded", output: { session_id: sessionId, message_id: assistant.id, citations: assistant.citations }, error: null }, { step_id: "check", status: "succeeded", output: { grounded: true }, error: null }] } });
    }
    if (url.pathname.endsWith("/chat/notes") && method === "GET") return route.fulfill({ json: { items: notes, total: notes.length } });
    if (url.pathname.endsWith("/chat/notes") && method === "POST") {
      const note = { id: "note-1", project_id: projectId, source_message_id: body.source_message_id, question: "Question", answer: "General knowledge answer", addition: null, answer_mode: "general_knowledge", citations: [], created_at: timestamp, updated_at: timestamp };
      notes = [note];
      return route.fulfill({ status: 201, json: note });
    }
    return route.fulfill({ status: 404, json: { error: { code: "UNHANDLED", message: `${method} ${url.pathname}` } } });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "新建学习专题" }).click();
  await page.getByPlaceholder("例如：生成式 AI 入门").fill("408 复习");
  await page.getByRole("button", { name: "创建专题", exact: true }).click();
  await expect(page.getByText("A-very-long-source-document-name-for-responsive-verification.pdf")).toBeVisible();

  if (testInfo.project.name !== "desktop") await page.getByRole("button", { name: "打开导航" }).click();
  await page.getByRole("button", { name: "今日工作台", exact: true }).click();
  await expect(page.getByRole("heading", { name: "继续学习" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "资料状态" })).toBeVisible();

  if (testInfo.project.name !== "desktop") await page.getByRole("button", { name: "打开导航" }).click();
  await page.getByRole("button", { name: "AI 对话", exact: true }).click();
  await page.getByRole("button", { name: "全部项目资料", exact: true }).click();
  await expect(page.getByRole("heading", { name: "选择参考资料" })).toBeVisible();
  await page.getByText("A-very-long-source-document-name-for-responsive-verification.pdf").last().click();
  await page.getByRole("button", { name: "完成", exact: true }).click();
  await expect(page.getByRole("button", { name: "已选 1 份资料" })).toBeVisible();
  await page.getByPlaceholder("输入关于项目资料的问题...").fill("What is missing?");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("Insufficient evidence to answer from this project's documents.")).toBeVisible();
  await page.getByRole("button", { name: "使用通用知识回答" }).click();
  await expect(page.getByText("General knowledge answer")).toBeVisible();
  await expect(page.getByText("以下内容来自模型通用知识，未引用项目资料，请自行核验。")).toBeVisible();
  await page.getByRole("button", { name: "存为卡片" }).last().click();
  await page.getByRole("button", { name: "练习", exact: true }).click();
  await page.getByPlaceholder("输入需要练习的主题...").fill("向量归属");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("Agent 执行")).toBeVisible();
  await expect(page.getByText("校验证据")).toBeVisible();
  await expect(page.getByText("1. Evidence-backed practice question [S1]")).toBeVisible();

  if (testInfo.project.name !== "desktop") await page.getByRole("button", { name: "打开导航" }).click();
  await page.getByRole("button", { name: /^知识卡片/ }).click();
  await expect(page.getByText("Question")).toBeVisible();
  await page.getByRole("button", { name: "删除卡片" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("删除这张知识卡片？");
  await page.getByRole("button", { name: "取消", exact: true }).click();
  await page.getByRole("button", { name: "查看知识卡片：Question" }).click();
  await expect(page.getByText("这张卡片来自模型通用知识，没有项目资料引用。")).toBeVisible();
  await page.getByRole("button", { name: "关闭", exact: true }).click();
  await expect(page.locator("html")).toHaveJSProperty("scrollWidth", await page.locator("html").evaluate((node) => node.clientWidth));
});
